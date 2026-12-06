# SPDX-License-Identifier: Apache-2.0
"""Canonical fail-closed workspace-root resolution for local MCP paths."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import secrets
import shutil
import stat
import sys
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path, PurePath, PureWindowsPath
from typing import Any, Iterable, Iterator
from urllib.parse import unquote, urlsplit

from .configuration import canonical_env_name, legacy_env_name


WORKSPACE_ROOTS_ENV = canonical_env_name("WORKSPACE_ROOTS")
LEGACY_WORKSPACE_ROOTS_ENV = legacy_env_name("WORKSPACE_ROOTS")
LEGACY_SANDBOX_ROOT_ENV = legacy_env_name("SANDBOX_ROOT")


class WorkspaceConfigurationError(RuntimeError):
    """The host did not provide a usable, bounded workspace root."""

    code = "WORKSPACE_ROOT_INVALID"


class WorkspacePathError(PermissionError):
    """A requested path escaped or violated the configured workspace policy."""

    def __init__(self, message: str, *, code: str, reason: str) -> None:
        super().__init__(message)
        self.code = code
        self.reason = reason

    def safe_details(self) -> dict[str, str]:
        return {"reason": self.reason}


@dataclass(frozen=True, slots=True)
class WorkspaceOutputGuard:
    """Identity-bound capability for one authorized output parent."""

    path: Path
    root: Path
    root_device: int
    root_inode: int
    parent_device: int
    parent_inode: int
    target_existed: bool
    target_device: int | None
    target_inode: int | None
    target_digest: str | None
    target_mode: int | None
    owned_parent_directories: tuple[tuple[Path, int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class WorkspaceMissingParentGuard:
    """Identity-bound precondition for an output whose parent is absent."""

    path: Path
    root: Path
    root_device: int
    root_inode: int
    anchor: Path
    anchor_device: int
    anchor_inode: int
    missing_parts: tuple[str, ...]


def _digest_descriptor(descriptor: int, *, copy_to: int | None = None) -> str:
    """Hash one descriptor, optionally copying it to another descriptor."""

    digest = hashlib.sha256()
    os.lseek(descriptor, 0, os.SEEK_SET)
    if copy_to is not None:
        os.lseek(copy_to, 0, os.SEEK_SET)
        os.ftruncate(copy_to, 0)
    while True:
        chunk = os.read(descriptor, 1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
        if copy_to is not None:
            view = memoryview(chunk)
            while view:
                written = os.write(copy_to, view)
                view = view[written:]
    if copy_to is not None:
        os.fsync(copy_to)
    return digest.hexdigest()


def _snapshot_target(
    path: Path,
) -> tuple[bool, int | None, int | None, str | None, int | None]:
    """Capture the exact regular file currently occupying an output name."""

    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        # Windows os.open defaults to CRT text mode, which rewrites CRLF and
        # stops reading at 0x1A; digests must hash the exact on-disk bytes.
        | getattr(os, "O_BINARY", 0)
    )
    try:
        descriptor = os.open(path, flags)
    except FileNotFoundError:
        return False, None, None, None, None
    except OSError as exc:
        raise WorkspacePathError(
            "output target could not be captured safely",
            code="WORKSPACE_PATH_INVALID",
            reason="output_target_unavailable",
        ) from exc
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise WorkspacePathError(
                "output target is not a regular file",
                code="WORKSPACE_PATH_INVALID",
                reason="output_target_not_regular",
            )
        digest = _digest_descriptor(descriptor)
        after = os.fstat(descriptor)
        if (
            before.st_dev,
            before.st_ino,
            before.st_size,
            before.st_mtime_ns,
        ) != (
            after.st_dev,
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
        ):
            raise WorkspacePathError(
                "output target changed while it was captured",
                code="WORKSPACE_PATH_CHANGED",
                reason="output_target_changed",
            )
        return (
            True,
            after.st_dev,
            after.st_ino,
            digest,
            stat.S_IMODE(after.st_mode),
        )
    finally:
        os.close(descriptor)


def _exchange_entries(parent_fd: int, first: str, second: str) -> None:
    """Atomically exchange two descriptor-relative names on macOS/Linux."""

    libc = ctypes.CDLL(None, use_errno=True)
    first_raw = os.fsencode(first)
    second_raw = os.fsencode(second)
    if sys.platform == "darwin":
        function = getattr(libc, "renameatx_np", None)
        if function is None:  # pragma: no cover - supported macOS invariant
            raise WorkspaceConfigurationError(
                "macOS renameatx_np is required for atomic output CAS"
            )
        function.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        function.restype = ctypes.c_int
        # RENAME_SWAP | RENAME_NOFOLLOW_ANY
        result = function(parent_fd, first_raw, parent_fd, second_raw, 0x12)
    elif sys.platform.startswith("linux"):
        function = getattr(libc, "renameat2", None)
        if function is None:  # pragma: no cover - old libc/runtime
            raise WorkspaceConfigurationError(
                "Linux renameat2 is required for atomic output CAS"
            )
        function.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        function.restype = ctypes.c_int
        # RENAME_EXCHANGE
        result = function(parent_fd, first_raw, parent_fd, second_raw, 0x2)
    else:
        raise WorkspaceConfigurationError(
            "atomic output replacement requires macOS renameatx_np or Linux renameat2"
        )
    if result != 0:
        error_number = ctypes.get_errno()
        raise OSError(error_number, os.strerror(error_number))


@lru_cache(maxsize=1)
def _descriptor_cas_supported() -> bool:
    """Return whether this host exposes the atomic exchange primitive we use."""

    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        return False
    libc = ctypes.CDLL(None)
    if sys.platform == "darwin":
        return getattr(libc, "renameatx_np", None) is not None
    if sys.platform.startswith("linux"):
        return getattr(libc, "renameat2", None) is not None
    return False


def _relative_file_snapshot(
    parent_fd: int,
    name: str,
) -> tuple[int, int, str, int]:
    """Return identity, digest, and mode for a no-follow regular file."""

    flags = (
        os.O_RDONLY
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_BINARY", 0)
    )
    descriptor = os.open(name, flags, dir_fd=parent_fd)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise WorkspacePathError(
                "authorized output target is no longer a regular file",
                code="WORKSPACE_PATH_CHANGED",
                reason="output_target_changed",
            )
        digest = _digest_descriptor(descriptor)
        after = os.fstat(descriptor)
        if (
            before.st_dev,
            before.st_ino,
            before.st_size,
            before.st_mtime_ns,
        ) != (
            after.st_dev,
            after.st_ino,
            after.st_size,
            after.st_mtime_ns,
        ):
            raise WorkspacePathError(
                "authorized output target changed while it was read",
                code="WORKSPACE_PATH_CHANGED",
                reason="output_target_changed",
            )
        return (
            after.st_dev,
            after.st_ino,
            digest,
            stat.S_IMODE(after.st_mode),
        )
    finally:
        os.close(descriptor)


def _split_roots(raw: str) -> list[str]:
    value = raw.strip()
    if not value:
        raise WorkspaceConfigurationError(
            f"{WORKSPACE_ROOTS_ENV} is set but contains no workspace roots"
        )
    if value.startswith("["):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError as exc:
            raise WorkspaceConfigurationError(
                f"{WORKSPACE_ROOTS_ENV} must be a JSON string array or {os.pathsep!r}-separated paths"
            ) from exc
        if not isinstance(decoded, list) or not all(
            isinstance(item, str) and item.strip() for item in decoded
        ):
            raise WorkspaceConfigurationError(
                f"{WORKSPACE_ROOTS_ENV} JSON value must be a non-empty string array"
            )
        return [item.strip() for item in decoded]
    return [item.strip() for item in value.split(os.pathsep) if item.strip()]


def _normalize_roots(values: Iterable[str | os.PathLike[str]]) -> tuple[Path, ...]:
    roots: list[Path] = []
    for value in values:
        raw = Path(value).expanduser()
        try:
            root = raw.resolve(strict=True)
        except (FileNotFoundError, OSError) as exc:
            raise WorkspaceConfigurationError(
                "an authorized workspace root does not exist or cannot be resolved"
            ) from exc
        if not root.is_dir():
            raise WorkspaceConfigurationError("an authorized workspace root is not a directory")
        if root == Path(root.anchor):
            raise WorkspaceConfigurationError(
                "a filesystem root cannot be authorized as an HWPX workspace"
            )
        if root not in roots:
            roots.append(root)
    if not roots:
        raise WorkspaceConfigurationError("at least one authorized workspace root is required")
    return tuple(roots)


def _normalize_path_input(
    value: str | os.PathLike[str], *, windows: bool | None = None
) -> str:
    """Normalize common local-path forms before workspace authorization.

    Ordinary filesystem path names are preserved byte-for-byte: only explicit
    transport decoration (surrounding quotes and ``file:`` URIs) is unwrapped.
    A path such as ``" report.hwpx "`` with meaningful surrounding whitespace is
    therefore never silently redirected to a different, unspaced file.
    """

    text = os.fspath(value)

    # Unwrap surrounding quotes only. Whitespace outside the quote wrapper is
    # transport decoration, while the quoted payload itself is preserved.
    stripped = text.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in {"'", '"'}:
        text = stripped[1:-1]

    # Only treat the input as a URI when it actually carries the ``file`` scheme.
    # Running URI parsing over ordinary paths is what previously mangled valid
    # names, so unscheme'd input flows through untouched.
    if text[:5].lower() == "file:":
        try:
            parsed = urlsplit(text)
        except ValueError as exc:
            # A malformed authority (e.g. ``file://[invalid]/x``) makes urlsplit
            # raise; map it onto the typed workspace error contract instead of
            # leaking an untyped parser exception, without echoing the input.
            raise WorkspacePathError(
                "workspace path is not a valid file URI",
                code="WORKSPACE_PATH_INVALID",
                reason="malformed_file_uri",
            ) from exc
        path = unquote(parsed.path)
        authority = parsed.netloc
        # An empty or ``localhost`` authority denotes the local host: resolve to
        # the plain path. A non-local authority names a remote host, which is
        # not an addressable local workspace path, so reject it explicitly
        # rather than silently localizing or mangling it into a UNC reference.
        if authority and authority.lower() != "localhost":
            raise WorkspacePathError(
                "workspace path names a non-local file URI authority",
                code="WORKSPACE_PATH_INVALID",
                reason="non_local_file_uri_authority",
            )
        text = path

    use_windows = os.name == "nt" if windows is None else windows
    if use_windows:
        if len(text) >= 3 and text[0] == "/" and text[1].isalpha() and text[2] == ":":
            text = text[1:]
        text = text.replace("/", "\\")
    return text


def _windows_system_root() -> PureWindowsPath | None:
    """Return the Windows system directory to fence off, or ``None`` elsewhere."""

    if os.name != "nt":
        return None
    return PureWindowsPath(os.environ.get("SystemRoot", r"C:\Windows"))


def _is_degenerate_cwd(
    workspace: PurePath,
    *,
    system_root: PureWindowsPath | None,
) -> bool:
    """Return whether a cwd fallback root is an unusable degenerate location.

    A degenerate root is the filesystem root itself (a path that is its own
    parent), or — when *system_root* is provided — the Windows system directory
    or a descendant of it. GUI MCP clients launch servers from such directories
    (``/`` on macOS, ``C:\\Windows\\System32`` on Windows), which must never
    become an implicit workspace root. Passing *system_root* explicitly keeps
    the Windows rule testable on POSIX via ``PureWindowsPath``.
    """

    if workspace == workspace.parent:
        return True
    if system_root is not None:
        candidate_parts = tuple(part.lower() for part in PureWindowsPath(workspace).parts)
        system_parts = tuple(part.lower() for part in system_root.parts)
        if system_parts and candidate_parts[: len(system_parts)] == system_parts:
            return True
    return False


@dataclass(frozen=True, slots=True)
class WorkspaceResolver:
    """Resolve relative and absolute paths inside one or more authorized roots."""

    roots: tuple[Path, ...]
    source: str

    @classmethod
    def from_environment(cls, *, cwd: Path | None = None) -> "WorkspaceResolver":
        explicit = os.environ.get(WORKSPACE_ROOTS_ENV)
        if explicit is not None:
            return cls(_normalize_roots(_split_roots(explicit)), WORKSPACE_ROOTS_ENV)

        legacy_roots = os.environ.get(LEGACY_WORKSPACE_ROOTS_ENV)
        if legacy_roots is not None:
            return cls(
                _normalize_roots(_split_roots(legacy_roots)),
                LEGACY_WORKSPACE_ROOTS_ENV,
            )

        legacy = os.environ.get(LEGACY_SANDBOX_ROOT_ENV)
        if legacy is not None:
            if not legacy.strip():
                raise WorkspaceConfigurationError(
                    f"{LEGACY_SANDBOX_ROOT_ENV} is set but empty"
                )
            return cls(_normalize_roots([legacy]), LEGACY_SANDBOX_ROOT_ENV)

        process_workspace = cwd or Path.cwd()
        if _is_degenerate_cwd(process_workspace, system_root=_windows_system_root()):
            raise WorkspaceConfigurationError(
                f"the process working directory {os.fspath(process_workspace)!r} is not a "
                f"usable HWPX workspace root; set {WORKSPACE_ROOTS_ENV} to one or more "
                "existing document directories "
                f'(for example {WORKSPACE_ROOTS_ENV}="~/Documents" on macOS/Linux '
                f'or {WORKSPACE_ROOTS_ENV}="C:\\hwpx" on Windows)'
            )
        return cls(_normalize_roots([process_workspace]), "process-cwd")

    @classmethod
    def from_roots(
        cls,
        roots: Iterable[str | os.PathLike[str]],
        *,
        source: str = "explicit",
    ) -> "WorkspaceResolver":
        return cls(_normalize_roots(roots), source)

    @property
    def primary_root(self) -> Path:
        return self.roots[0]

    def _candidate(self, value: str | os.PathLike[str]) -> Path:
        text = _normalize_path_input(value)
        if not text or not text.strip() or "\0" in text:
            raise WorkspacePathError(
                "workspace path must be a non-empty filesystem path",
                code="WORKSPACE_PATH_INVALID",
                reason="empty_or_invalid_path",
            )
        portable_path = text.replace("\\", "/").casefold().rstrip("/")
        if portable_path == "/mnt/user-data" or portable_path.startswith(
            "/mnt/user-data/"
        ):
            raise WorkspacePathError(
                "client-uploaded files are not accessible to the local MCP server",
                code="CLIENT_UPLOAD_PATH_UNAVAILABLE",
                reason="client_upload_path",
            )
        candidate = Path(text).expanduser()
        return candidate if candidate.is_absolute() else self.primary_root / candidate

    def _authorized_root(self, resolved: Path) -> Path | None:
        for root in self.roots:
            if resolved == root or root in resolved.parents:
                return root
        return None

    def resolve(
        self,
        value: str | os.PathLike[str],
        *,
        must_exist: bool = True,
    ) -> Path:
        candidate = self._candidate(value)
        # Inside a root or not is judged before whether the file exists: a path outside the roots is
        # refused the same way whether or not something is there, so no caller learns which.
        self._inside_roots(self._resolved(candidate, strict=False))
        if not must_exist:
            return self._resolved(candidate, strict=False)
        return self._inside_roots(self._resolved(candidate, strict=True))

    @staticmethod
    def _resolved(candidate: Path, *, strict: bool) -> Path:
        try:
            return candidate.resolve(strict=strict)
        except FileNotFoundError:
            raise
        except OSError as exc:
            raise WorkspacePathError(
                "workspace path could not be resolved safely",
                code="WORKSPACE_PATH_INVALID",
                reason="resolution_failed",
            ) from exc

    def _inside_roots(self, resolved: Path) -> Path:
        if self._authorized_root(resolved) is None:
            raise WorkspacePathError(
                "path is outside the authorized HWPX workspace roots",
                code="WORKSPACE_OUTSIDE_ROOT",
                reason="outside_authorized_roots",
            )
        return resolved

    def resolve_output(
        self,
        value: str | os.PathLike[str],
        *,
        create_parents: bool = True,
    ) -> Path:
        resolved = self.resolve(value, must_exist=False)
        if resolved.exists() and resolved.is_dir():
            raise WorkspacePathError(
                "output path identifies a directory, not a document",
                code="WORKSPACE_PATH_INVALID",
                reason="output_is_directory",
            )
        if create_parents:
            resolved.parent.mkdir(parents=True, exist_ok=True)
            parent = resolved.parent.resolve(strict=True)
            if self._authorized_root(parent) is None:
                raise WorkspacePathError(
                    "output parent escaped the authorized HWPX workspace roots",
                    code="WORKSPACE_SYMLINK_ESCAPE",
                    reason="output_parent_escape",
                )
            resolved = parent / resolved.name
        return resolved

    def capture_output(
        self,
        value: str | os.PathLike[str],
        *,
        create_parents: bool = True,
    ) -> WorkspaceOutputGuard:
        """Bind an output to its current root and parent directory identities."""

        resolved = self.resolve_output(value, create_parents=create_parents)
        try:
            parent = resolved.parent.resolve(strict=True)
            root = self._authorized_root(parent)
            if root is None:
                raise WorkspacePathError(
                    "output parent escaped the authorized HWPX workspace roots",
                    code="WORKSPACE_SYMLINK_ESCAPE",
                    reason="output_parent_escape",
                )
            parent_stat = os.stat(parent, follow_symlinks=False)
            root_stat = os.stat(root, follow_symlinks=False)
            if _descriptor_cas_supported():
                relative_parent = parent.relative_to(root)
                directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                root_fd = os.open(root, directory_flags)
                opened: list[int] = [root_fd]
                parent_fd = root_fd
                try:
                    observed_root = os.fstat(root_fd)
                    if (observed_root.st_dev, observed_root.st_ino) != (
                        root_stat.st_dev,
                        root_stat.st_ino,
                    ):
                        raise WorkspacePathError(
                            "workspace root changed while binding output",
                            code="WORKSPACE_PATH_CHANGED",
                            reason="workspace_root_changed",
                        )
                    for component in relative_parent.parts:
                        next_fd = os.open(
                            component,
                            directory_flags,
                            dir_fd=parent_fd,
                        )
                        opened.append(next_fd)
                        parent_fd = next_fd
                    observed_parent = os.fstat(parent_fd)
                    if (observed_parent.st_dev, observed_parent.st_ino) != (
                        parent_stat.st_dev,
                        parent_stat.st_ino,
                    ):
                        raise WorkspacePathError(
                            "output parent changed while binding output",
                            code="WORKSPACE_PATH_CHANGED",
                            reason="output_parent_changed",
                        )
                    try:
                        (
                            target_device,
                            target_inode,
                            target_digest,
                            target_mode,
                        ) = _relative_file_snapshot(parent_fd, resolved.name)
                        target_existed = True
                    except FileNotFoundError:
                        target_existed = False
                        target_device = None
                        target_inode = None
                        target_digest = None
                        target_mode = None
                finally:
                    for descriptor in reversed(opened):
                        os.close(descriptor)
            else:
                (
                    target_existed,
                    target_device,
                    target_inode,
                    target_digest,
                    target_mode,
                ) = _snapshot_target(parent / resolved.name)
        except WorkspacePathError:
            raise
        except OSError as exc:
            raise WorkspacePathError(
                "output parent could not be bound safely",
                code="WORKSPACE_PATH_INVALID",
                reason="output_parent_unavailable",
            ) from exc
        if not stat.S_ISDIR(parent_stat.st_mode) or not stat.S_ISDIR(root_stat.st_mode):
            raise WorkspacePathError(
                "output parent is not a stable directory",
                code="WORKSPACE_PATH_INVALID",
                reason="output_parent_not_directory",
            )
        return WorkspaceOutputGuard(
            path=parent / resolved.name,
            root=root,
            root_device=root_stat.st_dev,
            root_inode=root_stat.st_ino,
            parent_device=parent_stat.st_dev,
            parent_inode=parent_stat.st_ino,
            target_existed=target_existed,
            target_device=target_device,
            target_inode=target_inode,
            target_digest=target_digest,
            target_mode=target_mode,
        )

    def capture_output_precondition(
        self,
        value: str | os.PathLike[str],
    ) -> WorkspaceOutputGuard | WorkspaceMissingParentGuard:
        """Bind an output without creating any missing parent directories."""

        try:
            return self.capture_output(value, create_parents=False)
        except WorkspacePathError as exc:
            if exc.reason != "output_parent_unavailable":
                raise

        path = self.resolve(value, must_exist=False)
        ancestor = path.parent
        missing_reversed: list[str] = []
        while True:
            try:
                anchor_stat = os.stat(ancestor, follow_symlinks=False)
            except FileNotFoundError:
                if ancestor == ancestor.parent:  # pragma: no cover - bounded root
                    raise WorkspacePathError(
                        "output parent could not be bound safely",
                        code="WORKSPACE_PATH_INVALID",
                        reason="output_parent_unavailable",
                    ) from None
                missing_reversed.append(ancestor.name)
                ancestor = ancestor.parent
                continue
            break
        if not stat.S_ISDIR(anchor_stat.st_mode):
            raise WorkspacePathError(
                "output parent anchor is not a directory",
                code="WORKSPACE_PATH_INVALID",
                reason="output_parent_not_directory",
            )
        root = self._authorized_root(ancestor)
        if root is None:
            raise WorkspacePathError(
                "output parent escaped the authorized HWPX workspace roots",
                code="WORKSPACE_SYMLINK_ESCAPE",
                reason="output_parent_escape",
            )
        root_stat = os.stat(root, follow_symlinks=False)
        missing_parts = tuple(reversed(missing_reversed))
        if not missing_parts:
            raise WorkspacePathError(
                "output parent could not be bound safely",
                code="WORKSPACE_PATH_INVALID",
                reason="output_parent_unavailable",
            )
        return WorkspaceMissingParentGuard(
            path=path,
            root=root,
            root_device=root_stat.st_dev,
            root_inode=root_stat.st_ino,
            anchor=ancestor,
            anchor_device=anchor_stat.st_dev,
            anchor_inode=anchor_stat.st_ino,
            missing_parts=missing_parts,
        )

    def materialize_output_guard(
        self,
        precondition: WorkspaceOutputGuard | WorkspaceMissingParentGuard,
    ) -> WorkspaceOutputGuard:
        """Create only a previously bound missing parent chain and return its guard."""

        if isinstance(precondition, WorkspaceOutputGuard):
            return precondition

        created: list[tuple[Path, int, int]] = []
        try:
            current = self.resolve(precondition.path, must_exist=False)
            root_stat = os.stat(precondition.root, follow_symlinks=False)
            anchor_stat = os.stat(precondition.anchor, follow_symlinks=False)
            if (
                current != precondition.path
                or self._authorized_root(precondition.anchor) != precondition.root
                or (root_stat.st_dev, root_stat.st_ino)
                != (precondition.root_device, precondition.root_inode)
                or (anchor_stat.st_dev, anchor_stat.st_ino)
                != (precondition.anchor_device, precondition.anchor_inode)
                or not stat.S_ISDIR(root_stat.st_mode)
                or not stat.S_ISDIR(anchor_stat.st_mode)
            ):
                raise WorkspacePathError(
                    "authorized output parent changed before creation",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_parent_changed",
                )
            parent = precondition.anchor
            for component in precondition.missing_parts:
                child = parent / component
                try:
                    os.mkdir(child, 0o700)
                except FileExistsError as exc:
                    raise WorkspacePathError(
                        "authorized output parent appeared before creation",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_parent_changed",
                    ) from exc
                child_stat = os.stat(child, follow_symlinks=False)
                if not stat.S_ISDIR(child_stat.st_mode):
                    raise WorkspacePathError(
                        "created output parent is not a directory",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_parent_changed",
                    )
                created.append((child, child_stat.st_dev, child_stat.st_ino))
                parent = child
            guard = self.capture_output(precondition.path, create_parents=False)
            expected_parent = created[-1]
            if (
                guard.path != precondition.path
                or guard.root != precondition.root
                or (guard.root_device, guard.root_inode)
                != (precondition.root_device, precondition.root_inode)
                or (guard.parent_device, guard.parent_inode)
                != (expected_parent[1], expected_parent[2])
                or guard.target_existed
            ):
                raise WorkspacePathError(
                    "authorized output changed while creating its parent",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_parent_changed",
                )
            return replace(
                guard,
                owned_parent_directories=tuple(created),
            )
        except BaseException:
            self.cleanup_owned_parent_directories(created)
            raise

    @staticmethod
    def cleanup_owned_parent_directories(
        guard_or_directories: (
            WorkspaceOutputGuard | Iterable[tuple[Path, int, int]]
        ),
    ) -> bool:
        """Remove only exact, empty directories created for one publication."""

        directories = (
            guard_or_directories.owned_parent_directories
            if isinstance(guard_or_directories, WorkspaceOutputGuard)
            else tuple(guard_or_directories)
        )
        preserved = True
        for path, device, inode in reversed(directories):
            try:
                observed = os.stat(path, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if (
                not stat.S_ISDIR(observed.st_mode)
                or (observed.st_dev, observed.st_ino) != (device, inode)
            ):
                preserved = False
                continue
            try:
                os.rmdir(path)
            except OSError:
                preserved = False
        return preserved

    def _assert_output_guard(self, guard: WorkspaceOutputGuard) -> None:
        """Fail closed when an output root/parent changed after authorization."""

        try:
            current = self.resolve(guard.path, must_exist=False)
            parent = current.parent.resolve(strict=True)
            root_stat = os.stat(guard.root, follow_symlinks=False)
            parent_stat = os.stat(parent, follow_symlinks=False)
        except WorkspacePathError:
            raise
        except OSError as exc:
            raise WorkspacePathError(
                "authorized output path changed before publication",
                code="WORKSPACE_PATH_CHANGED",
                reason="output_parent_changed",
            ) from exc
        if (
            current != guard.path
            or self._authorized_root(parent) != guard.root
            or (root_stat.st_dev, root_stat.st_ino)
            != (guard.root_device, guard.root_inode)
            or (parent_stat.st_dev, parent_stat.st_ino)
            != (guard.parent_device, guard.parent_inode)
            or not stat.S_ISDIR(root_stat.st_mode)
            or not stat.S_ISDIR(parent_stat.st_mode)
        ):
            raise WorkspacePathError(
                "authorized output path changed before publication",
                code="WORKSPACE_PATH_CHANGED",
                reason="output_parent_changed",
            )

    def read_guarded_bytes(self, guard: WorkspaceOutputGuard) -> bytes:
        """Read the exact regular file captured by *guard* without path chasing."""

        self._assert_output_guard(guard)
        if not guard.target_existed:
            raise FileNotFoundError(guard.path)
        if not _descriptor_cas_supported():
            data = guard.path.read_bytes()
            (
                existed,
                device,
                inode,
                digest,
                mode,
            ) = _snapshot_target(guard.path)
            if (
                not existed
                or device != guard.target_device
                or inode != guard.target_inode
                or digest != guard.target_digest
                or mode != guard.target_mode
                or hashlib.sha256(data).hexdigest() != digest
            ):
                raise WorkspacePathError(
                    "authorized file changed while it was read",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_target_changed",
                )
            self._assert_output_guard(guard)
            return data

        relative_parent = guard.path.parent.relative_to(guard.root)
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        root_fd = os.open(guard.root, directory_flags)
        opened: list[int] = [root_fd]
        parent_fd = root_fd
        descriptor: int | None = None
        try:
            root_stat = os.fstat(root_fd)
            if (root_stat.st_dev, root_stat.st_ino) != (
                guard.root_device,
                guard.root_inode,
            ):
                raise WorkspacePathError(
                    "authorized workspace root changed before read",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="workspace_root_changed",
                )
            for component in relative_parent.parts:
                next_fd = os.open(component, directory_flags, dir_fd=parent_fd)
                opened.append(next_fd)
                parent_fd = next_fd
            parent_stat = os.fstat(parent_fd)
            if (parent_stat.st_dev, parent_stat.st_ino) != (
                guard.parent_device,
                guard.parent_inode,
            ):
                raise WorkspacePathError(
                    "authorized output parent changed before read",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_parent_changed",
                )
            self._assert_target_guard(guard, parent_fd)
            descriptor = os.open(
                guard.path.name,
                os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
                dir_fd=parent_fd,
            )
            before = os.fstat(descriptor)
            chunks: list[bytes] = []
            digest = hashlib.sha256()
            while True:
                chunk = os.read(descriptor, 1024 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
                digest.update(chunk)
            after = os.fstat(descriptor)
            if (
                (before.st_dev, before.st_ino)
                != (guard.target_device, guard.target_inode)
                or (
                    before.st_dev,
                    before.st_ino,
                    before.st_size,
                    before.st_mtime_ns,
                )
                != (
                    after.st_dev,
                    after.st_ino,
                    after.st_size,
                    after.st_mtime_ns,
                )
                or digest.hexdigest() != guard.target_digest
                or stat.S_IMODE(after.st_mode) != guard.target_mode
            ):
                raise WorkspacePathError(
                    "authorized file changed while it was read",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_target_changed",
                )
            self._assert_output_guard(guard)
            return b"".join(chunks)
        finally:
            if descriptor is not None:
                os.close(descriptor)
            for opened_descriptor in reversed(opened):
                os.close(opened_descriptor)

    @staticmethod
    def _assert_target_guard(
        guard: WorkspaceOutputGuard,
        parent_fd: int,
        *,
        name: str | None = None,
    ) -> None:
        """Compare a descriptor-relative target with the captured file bytes."""

        target_name = name or guard.path.name
        try:
            device, inode, digest, mode = _relative_file_snapshot(
                parent_fd,
                target_name,
            )
        except FileNotFoundError:
            if guard.target_existed:
                raise WorkspacePathError(
                    "authorized output target disappeared before publication",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_target_changed",
                ) from None
            return
        except OSError as exc:
            raise WorkspacePathError(
                "authorized output target changed before publication",
                code="WORKSPACE_PATH_CHANGED",
                reason="output_target_changed",
            ) from exc
        if (
            not guard.target_existed
            or device != guard.target_device
            or inode != guard.target_inode
            or digest != guard.target_digest
            or mode != guard.target_mode
        ):
            raise WorkspacePathError(
                "authorized output target changed before publication",
                code="WORKSPACE_PATH_CHANGED",
                reason="output_target_changed",
            )

    def atomic_publish_bytes(
        self,
        guard: WorkspaceOutputGuard,
        data: bytes,
        *,
        mode: int | None = None,
    ) -> WorkspaceOutputGuard:
        """Publish bytes and return the exact identity-bound candidate claim."""

        self._assert_output_guard(guard)
        if not _descriptor_cas_supported():
            # Portable fallback retains both identity checks. POSIX hosts use
            # the stronger root-anchored descriptor path below.
            original_data = (
                self.read_guarded_bytes(guard) if guard.target_existed else None
            )
            temporary = guard.path.parent / (
                f".{guard.path.name}.{secrets.token_hex(8)}.tmp"
            )
            candidate_identity: tuple[int, int, str, int] | None = None
            published = False

            def cleanup_owned_temporary(path: Path) -> None:
                try:
                    path.unlink(missing_ok=True)
                except PermissionError:
                    try:
                        os.chmod(path, stat.S_IWRITE)
                    except FileNotFoundError:
                        return
                    path.unlink(missing_ok=True)

            def restore_owned_fallback_candidate() -> None:
                """Best-effort rollback only while our exact candidate is live."""

                if candidate_identity is None:
                    return
                try:
                    observed = _snapshot_target(guard.path)
                except (OSError, WorkspacePathError):
                    return
                if not observed[0] or observed[1:] != candidate_identity:
                    return
                if not guard.target_existed:
                    try:
                        guard.path.unlink()
                    except PermissionError:
                        # Windows cannot unlink a read-only verification
                        # snapshot until its read-only bit is cleared.
                        os.chmod(guard.path, stat.S_IWRITE)
                        writable = _snapshot_target(guard.path)
                        if (
                            not writable[0]
                            or writable[1:4] != candidate_identity[:3]
                        ):
                            return
                        guard.path.unlink()
                    return
                if original_data is None:  # pragma: no cover - guard invariant
                    return
                restore = guard.path.parent / (
                    f".{guard.path.name}.{secrets.token_hex(8)}.restore"
                )
                try:
                    with restore.open("xb") as stream:
                        stream.write(original_data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.chmod(
                        restore,
                        guard.target_mode
                        if guard.target_mode is not None
                        else 0o600,
                    )
                    # Recheck ownership immediately before the portable replace.
                    current = _snapshot_target(guard.path)
                    if not current[0] or current[1:] != candidate_identity:
                        return
                    os.replace(restore, guard.path)
                finally:
                    cleanup_owned_temporary(restore)

            try:
                with temporary.open("xb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                desired_mode = (
                    mode
                    if mode is not None
                    else guard.target_mode
                    if guard.target_existed
                    else 0o600
                )
                os.chmod(temporary, desired_mode)
                (
                    candidate_existed,
                    candidate_device,
                    candidate_inode,
                    candidate_digest,
                    candidate_mode,
                ) = _snapshot_target(temporary)
                if (
                    not candidate_existed
                    or candidate_device is None
                    or candidate_inode is None
                    or candidate_digest != hashlib.sha256(data).hexdigest()
                    or candidate_mode is None
                ):
                    raise WorkspacePathError(
                        "output candidate changed before publication",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_candidate_changed",
                    )
                # Use the platform-observed mode. Windows normalizes chmod to
                # its read-only bit instead of preserving arbitrary POSIX bits.
                candidate_identity = (
                    candidate_device,
                    candidate_inode,
                    candidate_digest,
                    candidate_mode,
                )
                self._assert_output_guard(guard)
                (
                    target_existed,
                    target_device,
                    target_inode,
                    target_digest,
                    target_mode,
                ) = _snapshot_target(guard.path)
                if (
                    target_existed != guard.target_existed
                    or target_device != guard.target_device
                    or target_inode != guard.target_inode
                    or target_digest != guard.target_digest
                    or target_mode != guard.target_mode
                ):
                    raise WorkspacePathError(
                        "authorized output target changed before publication",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_target_changed",
                    )
                os.replace(temporary, guard.path)
                published = True
            finally:
                cleanup_owned_temporary(temporary)
            try:
                self._assert_output_guard(guard)
                observed = _snapshot_target(guard.path)
                if (
                    candidate_identity is None
                    or not observed[0]
                    or observed[1:] != candidate_identity
                ):
                    raise WorkspacePathError(
                        "published output differs from the verified candidate",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_target_changed",
                    )
            except BaseException:
                if published:
                    restore_owned_fallback_candidate()
                raise
            try:
                claim = self.capture_output(guard.path, create_parents=False)
                if (
                    candidate_identity is None
                    or claim.path != guard.path
                    or claim.root != guard.root
                    or (claim.root_device, claim.root_inode)
                    != (guard.root_device, guard.root_inode)
                    or (claim.parent_device, claim.parent_inode)
                    != (guard.parent_device, guard.parent_inode)
                    or not claim.target_existed
                    or (
                        claim.target_device,
                        claim.target_inode,
                        claim.target_digest,
                        claim.target_mode,
                    )
                    != candidate_identity
                ):
                    raise WorkspacePathError(
                        "published output changed before ownership was claimed",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_target_changed",
                    )
                return replace(
                    claim,
                    owned_parent_directories=guard.owned_parent_directories,
                )
            except BaseException:
                if published:
                    restore_owned_fallback_candidate()
                raise

        relative_parent = guard.path.parent.relative_to(guard.root)
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        root_fd = os.open(guard.root, directory_flags)
        opened: list[int] = [root_fd]
        temporary_name = f".{guard.path.name}.{secrets.token_hex(8)}.tmp"
        parent_fd = root_fd
        temp_created = False
        snapshot_file = None
        try:
            root_stat = os.fstat(root_fd)
            if (root_stat.st_dev, root_stat.st_ino) != (
                guard.root_device,
                guard.root_inode,
            ):
                raise WorkspacePathError(
                    "authorized workspace root changed before publication",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="workspace_root_changed",
                )
            for component in relative_parent.parts:
                next_fd = os.open(
                    component,
                    directory_flags,
                    dir_fd=parent_fd,
                )
                opened.append(next_fd)
                parent_fd = next_fd
            parent_stat = os.fstat(parent_fd)
            if (parent_stat.st_dev, parent_stat.st_ino) != (
                guard.parent_device,
                guard.parent_inode,
            ):
                raise WorkspacePathError(
                    "authorized output parent changed before publication",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_parent_changed",
                )
            self._assert_target_guard(guard, parent_fd)
            if guard.target_existed:
                snapshot_file = tempfile.TemporaryFile()
                source_fd = os.open(
                    guard.path.name,
                    os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0),
                    dir_fd=parent_fd,
                )
                try:
                    before = os.fstat(source_fd)
                    snapshot_digest = _digest_descriptor(
                        source_fd,
                        copy_to=snapshot_file.fileno(),
                    )
                    after = os.fstat(source_fd)
                finally:
                    os.close(source_fd)
                if (
                    not stat.S_ISREG(after.st_mode)
                    or (
                        before.st_dev,
                        before.st_ino,
                        before.st_size,
                        before.st_mtime_ns,
                    )
                    != (
                        after.st_dev,
                        after.st_ino,
                        after.st_size,
                        after.st_mtime_ns,
                    )
                    or snapshot_digest != guard.target_digest
                    or stat.S_IMODE(after.st_mode) != guard.target_mode
                ):
                    raise WorkspacePathError(
                        "authorized output target changed while snapshotting",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_target_changed",
                    )
            temp_fd = os.open(
                temporary_name,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent_fd,
            )
            temp_created = True
            try:
                desired_mode = (
                    mode
                    if mode is not None
                    else guard.target_mode
                    if guard.target_existed
                    else 0o600
                )
                os.fchmod(temp_fd, desired_mode)
                view = memoryview(data)
                while view:
                    written = os.write(temp_fd, view)
                    view = view[written:]
                os.fsync(temp_fd)
            finally:
                os.close(temp_fd)
            candidate_device, candidate_inode, candidate_digest, candidate_mode = (
                _relative_file_snapshot(parent_fd, temporary_name)
            )
            if (
                candidate_digest != hashlib.sha256(data).hexdigest()
                or candidate_mode != desired_mode
            ):
                raise WorkspacePathError(
                    "output candidate changed before publication",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_candidate_changed",
                )

            def candidate_matches(name: str) -> bool:
                try:
                    observed = _relative_file_snapshot(parent_fd, name)
                except (OSError, WorkspacePathError):
                    return False
                return observed == (
                    candidate_device,
                    candidate_inode,
                    candidate_digest,
                    candidate_mode,
                )

            def restore_original_if_candidate() -> bool:
                if snapshot_file is None or not candidate_matches(guard.path.name):
                    return False
                restore_name = (
                    f".{guard.path.name}.{secrets.token_hex(8)}.restore"
                )
                restore_created = False
                restore_fd = os.open(
                    restore_name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=parent_fd,
                )
                restore_created = True
                try:
                    os.fchmod(
                        restore_fd,
                        guard.target_mode
                        if guard.target_mode is not None
                        else 0o600,
                    )
                    os.lseek(snapshot_file.fileno(), 0, os.SEEK_SET)
                    while True:
                        chunk = os.read(snapshot_file.fileno(), 1024 * 1024)
                        if not chunk:
                            break
                        view = memoryview(chunk)
                        while view:
                            written = os.write(restore_fd, view)
                            view = view[written:]
                    os.fsync(restore_fd)
                finally:
                    os.close(restore_fd)
                try:
                    _exchange_entries(parent_fd, restore_name, guard.path.name)
                    if not candidate_matches(restore_name):
                        _exchange_entries(
                            parent_fd,
                            restore_name,
                            guard.path.name,
                        )
                        return False
                    os.unlink(restore_name, dir_fd=parent_fd)
                    restore_created = False
                    os.fsync(parent_fd)
                    return True
                finally:
                    if restore_created:
                        try:
                            os.unlink(restore_name, dir_fd=parent_fd)
                        except OSError:
                            pass

            self._assert_output_guard(guard)
            self._assert_target_guard(guard, parent_fd)
            published = False
            try:
                if guard.target_existed:
                    try:
                        _exchange_entries(parent_fd, temporary_name, guard.path.name)
                    except OSError as exc:
                        raise WorkspacePathError(
                            "authorized output target changed before publication",
                            code="WORKSPACE_PATH_CHANGED",
                            reason="output_target_changed",
                        ) from exc
                    published = True
                    try:
                        self._assert_target_guard(
                            guard,
                            parent_fd,
                            name=temporary_name,
                        )
                    except BaseException:
                        # The displaced entry is not the state we captured.
                        # Exchange it back so an external writer is preserved.
                        _exchange_entries(
                            parent_fd,
                            temporary_name,
                            guard.path.name,
                        )
                        published = False
                        raise
                    if not candidate_matches(guard.path.name):
                        raise WorkspacePathError(
                            "published output differs from the verified candidate",
                            code="WORKSPACE_PATH_CHANGED",
                            reason="output_target_changed",
                        )
                    self._assert_output_guard(guard)
                    os.unlink(temporary_name, dir_fd=parent_fd)
                    temp_created = False
                else:
                    try:
                        os.link(
                            temporary_name,
                            guard.path.name,
                            src_dir_fd=parent_fd,
                            dst_dir_fd=parent_fd,
                            follow_symlinks=False,
                        )
                    except FileExistsError as exc:
                        raise WorkspacePathError(
                            "authorized output target appeared before publication",
                            code="WORKSPACE_PATH_CHANGED",
                            reason="output_target_changed",
                        ) from exc
                    published = True
                    if not candidate_matches(guard.path.name):
                        raise WorkspacePathError(
                            "published output differs from the verified candidate",
                            code="WORKSPACE_PATH_CHANGED",
                            reason="output_target_changed",
                        )
                    self._assert_output_guard(guard)
                    os.unlink(temporary_name, dir_fd=parent_fd)
                    temp_created = False
                os.fsync(parent_fd)
                if not candidate_matches(guard.path.name):
                    raise WorkspacePathError(
                        "published output changed before completion",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_target_changed",
                    )
                self._assert_output_guard(guard)
            except BaseException:
                if published and guard.target_existed:
                    restore_original_if_candidate()
                elif published:
                    if candidate_matches(guard.path.name):
                        os.unlink(guard.path.name, dir_fd=parent_fd)
                os.fsync(parent_fd)
                raise
        finally:
            if temp_created:
                try:
                    os.unlink(temporary_name, dir_fd=parent_fd)
                except OSError:
                    pass
            if snapshot_file is not None:
                snapshot_file.close()
            for descriptor in reversed(opened):
                os.close(descriptor)
        return WorkspaceOutputGuard(
            path=guard.path,
            root=guard.root,
            root_device=guard.root_device,
            root_inode=guard.root_inode,
            parent_device=guard.parent_device,
            parent_inode=guard.parent_inode,
            target_existed=True,
            target_device=candidate_device,
            target_inode=candidate_inode,
            target_digest=candidate_digest,
            target_mode=candidate_mode,
            owned_parent_directories=guard.owned_parent_directories,
        )

    def atomic_write_bytes(
        self,
        guard: WorkspaceOutputGuard,
        data: bytes,
        *,
        mode: int | None = None,
    ) -> Path:
        """Publish bytes through a guarded writer and return the output path."""

        return self.atomic_publish_bytes(guard, data, mode=mode).path

    def remove_output(self, guard: WorkspaceOutputGuard) -> None:
        """Remove only the exact regular file captured by *guard*."""

        self._assert_output_guard(guard)
        if not guard.target_existed:
            return
        if not _descriptor_cas_supported():
            (
                existed,
                device,
                inode,
                digest,
                mode,
            ) = _snapshot_target(guard.path)
            if (
                not existed
                or device != guard.target_device
                or inode != guard.target_inode
                or digest != guard.target_digest
                or mode != guard.target_mode
            ):
                raise WorkspacePathError(
                    "authorized output target changed before removal",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_target_changed",
                )
            try:
                guard.path.unlink()
            except PermissionError:
                os.chmod(guard.path, stat.S_IWRITE)
                writable = _snapshot_target(guard.path)
                if (
                    not writable[0]
                    or writable[1] != guard.target_device
                    or writable[2] != guard.target_inode
                    or writable[3] != guard.target_digest
                ):
                    raise WorkspacePathError(
                        "authorized output target changed before removal",
                        code="WORKSPACE_PATH_CHANGED",
                        reason="output_target_changed",
                    )
                guard.path.unlink()
            self._assert_output_guard(guard)
            return

        relative_parent = guard.path.parent.relative_to(guard.root)
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        root_fd = os.open(guard.root, directory_flags)
        opened: list[int] = [root_fd]
        parent_fd = root_fd
        sentinel_name = f".{guard.path.name}.{secrets.token_hex(8)}.remove"
        sentinel_created = False
        exchanged = False
        sentinel_at_target = False
        try:
            root_stat = os.fstat(root_fd)
            if (root_stat.st_dev, root_stat.st_ino) != (
                guard.root_device,
                guard.root_inode,
            ):
                raise WorkspacePathError(
                    "authorized workspace root changed before removal",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="workspace_root_changed",
                )
            for component in relative_parent.parts:
                next_fd = os.open(component, directory_flags, dir_fd=parent_fd)
                opened.append(next_fd)
                parent_fd = next_fd
            parent_stat = os.fstat(parent_fd)
            if (parent_stat.st_dev, parent_stat.st_ino) != (
                guard.parent_device,
                guard.parent_inode,
            ):
                raise WorkspacePathError(
                    "authorized output parent changed before removal",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_parent_changed",
                )
            self._assert_target_guard(guard, parent_fd)
            os.mkdir(sentinel_name, mode=0o700, dir_fd=parent_fd)
            sentinel_created = True
            sentinel_stat = os.stat(
                sentinel_name,
                dir_fd=parent_fd,
                follow_symlinks=False,
            )
            sentinel_identity = (sentinel_stat.st_dev, sentinel_stat.st_ino)
            _exchange_entries(parent_fd, sentinel_name, guard.path.name)
            exchanged = True
            sentinel_at_target = True
            try:
                self._assert_target_guard(guard, parent_fd, name=sentinel_name)
            except BaseException:
                _exchange_entries(parent_fd, sentinel_name, guard.path.name)
                exchanged = False
                sentinel_at_target = False
                raise
            current_sentinel = os.stat(
                guard.path.name,
                dir_fd=parent_fd,
                follow_symlinks=False,
            )
            if (
                not stat.S_ISDIR(current_sentinel.st_mode)
                or (current_sentinel.st_dev, current_sentinel.st_ino)
                != sentinel_identity
            ):
                raise WorkspacePathError(
                    "authorized output target changed during removal",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_target_changed",
                )
            try:
                os.rmdir(guard.path.name, dir_fd=parent_fd)
            except OSError as exc:
                raise WorkspacePathError(
                    "authorized output target changed during removal",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_target_changed",
                ) from exc
            sentinel_at_target = False
            os.fsync(parent_fd)
            try:
                os.stat(
                    guard.path.name,
                    dir_fd=parent_fd,
                    follow_symlinks=False,
                )
            except FileNotFoundError:
                pass
            else:
                raise WorkspacePathError(
                    "authorized output target changed during removal",
                    code="WORKSPACE_PATH_CHANGED",
                    reason="output_target_changed",
                )
            self._assert_output_guard(guard)
            self._assert_target_guard(guard, parent_fd, name=sentinel_name)
            os.unlink(sentinel_name, dir_fd=parent_fd)
            sentinel_created = False
            exchanged = False
        except BaseException:
            if exchanged and sentinel_at_target:
                target_is_sentinel = False
                try:
                    current_sentinel = os.stat(
                        guard.path.name,
                        dir_fd=parent_fd,
                        follow_symlinks=False,
                    )
                    target_is_sentinel = bool(
                        stat.S_ISDIR(current_sentinel.st_mode)
                        and (current_sentinel.st_dev, current_sentinel.st_ino)
                        == sentinel_identity
                    )
                    if target_is_sentinel:
                        _exchange_entries(
                            parent_fd,
                            sentinel_name,
                            guard.path.name,
                        )
                        exchanged = False
                        sentinel_at_target = False
                except (FileNotFoundError, OSError, WorkspacePathError):
                    pass
                if exchanged and not target_is_sentinel:
                    try:
                        self._assert_target_guard(
                            guard,
                            parent_fd,
                            name=sentinel_name,
                        )
                        os.unlink(sentinel_name, dir_fd=parent_fd)
                        sentinel_created = False
                        exchanged = False
                        sentinel_at_target = False
                    except (FileNotFoundError, OSError, WorkspacePathError):
                        pass
            elif exchanged:
                try:
                    self._assert_target_guard(
                        guard,
                        parent_fd,
                        name=sentinel_name,
                    )
                    try:
                        os.link(
                            sentinel_name,
                            guard.path.name,
                            src_dir_fd=parent_fd,
                            dst_dir_fd=parent_fd,
                            follow_symlinks=False,
                        )
                    except FileExistsError:
                        # Preserve the external winner but remove only our exact,
                        # randomly named displaced candidate.
                        pass
                    os.unlink(sentinel_name, dir_fd=parent_fd)
                    sentinel_created = False
                    exchanged = False
                except (FileNotFoundError, OSError, WorkspacePathError):
                    pass
            raise
        finally:
            if sentinel_created and not exchanged:
                try:
                    os.rmdir(sentinel_name, dir_fd=parent_fd)
                except OSError:
                    pass
            for descriptor in reversed(opened):
                os.close(descriptor)

    def display_path(self, path: Path) -> str:
        resolved = path.resolve(strict=False)
        if resolved == self.primary_root or self.primary_root in resolved.parents:
            return str(resolved.relative_to(self.primary_root))
        return str(resolved)

    def describe(self) -> dict[str, object]:
        return {
            "source": self.source,
            "roots": [str(root) for root in self.roots],
            "rootCount": len(self.roots),
            "relativePathRoot": str(self.primary_root),
            "failClosed": True,
        }


@dataclass(frozen=True)
class BackupReport:
    """The ``backup`` block of a save result: the ``.bak`` made and the older ones moved up."""

    backup_path: Path | None
    rotated_paths: tuple[Path, ...] = ()
    record_path: Path | None = None

    @classmethod
    def from_dict(cls, payload: Any) -> "BackupReport":
        """The report back from its ``to_dict`` form (a save result's ``backup`` block)."""

        if not isinstance(payload, dict) or not payload.get("created") or not payload.get("path"):
            return cls(None)
        record = payload.get("recordPath")
        return cls(
            Path(payload["path"]),
            tuple(Path(item) for item in payload.get("rotatedPaths") or ()),
            Path(record) if record else None,
        )

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "created": self.backup_path is not None,
            "path": str(self.backup_path) if self.backup_path else None,
            "rotatedPaths": [str(path) for path in self.rotated_paths],
        }
        if self.record_path is not None:
            # The undo record beside the .bak (undo_last_edit reads it).
            payload["recordPath"] = str(self.record_path)
        return payload


def backup_path_for(path: Path) -> Path:
    return path.with_suffix(path.suffix + ".bak")


def rotated_backup_path(path: Path, index: int) -> Path:
    if index < 1:
        raise ValueError("backup rotation index must be >= 1")
    return path.with_suffix(path.suffix + f".bak.{index}")


def _same_existing_file(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def backup_replaced_output(
    target: str | os.PathLike[str],
    *,
    preimage: bytes | None = None,
    successor: bytes | None = None,
    max_backups: int = 5,
) -> BackupReport:
    """Keep the file a write replaced as ``<name>.bak``, moving older backups up.

    The backup rule of this package in one place: ``<name>.bak`` holds the bytes from just before
    the last write and ``<name>.bak.1`` .. ``.bak.<max_backups>`` the ones before that. A writer
    calls this once its new bytes have passed every check, so a refused or failed write leaves
    no backup, and a wrong output name cannot erase another document. Nothing is done when no
    file is at *target*.

    *preimage* is for a writer that has already published: the bytes *target* held before, written
    to ``.bak`` in place of a copy of the file (which by then holds the new bytes). Then the undo
    record (``<name>.bak.json``) names the ``.bak`` and the bytes written after it (*successor*,
    or what *target* holds now), so ``undo_last_edit`` can refuse a ``.bak`` that is not the one
    from just before the current file.
    """

    path = Path(target)
    if preimage is None and not path.is_file():
        return BackupReport(None)
    if preimage is not None and successor is None:
        successor = _file_bytes(path)

    backup = backup_path_for(path)
    rotated: list[Path] = []
    if max_backups > 0:
        oldest = rotated_backup_path(path, max_backups)
        if oldest.exists():
            oldest.unlink()
        for index in range(max_backups - 1, 0, -1):
            older = rotated_backup_path(path, index)
            if older.exists():
                moved = rotated_backup_path(path, index + 1)
                os.replace(older, moved)
                rotated.append(moved)
        if backup.exists():
            moved = rotated_backup_path(path, 1)
            os.replace(backup, moved)
            rotated.append(moved)

    record = undo_record_path_for(path)
    written_record: Path | None = None
    if preimage is None:
        record.unlink(missing_ok=True)  # the copy's successor is not known yet
        shutil.copy2(path, backup)
    else:
        replace_file_bytes(backup, preimage)
        if successor is not None:
            written_record = write_undo_record(path, backup=preimage, successor=successor)
        else:
            record.unlink(missing_ok=True)
    return BackupReport(backup, tuple(rotated), written_record)


@contextmanager
def keeping_replaced_output(
    target: object,
    *,
    source: object = None,
) -> Iterator[None]:
    """Run a writer that publishes on its own; keep the document it replaced as ``.bak``.

    For a writer this package cannot ask to back up first (python-hwpx writes the file itself).
    The bytes *target* held are read before the block runs. If the file holds other bytes when
    the block ends, by a return or by an error, the old bytes go to ``.bak`` through
    :func:`backup_replaced_output`; if that backup cannot be made they go back to *target* and
    the error is raised. A block that wrote nothing leaves no backup. *target* that is no path
    or names no file makes this a no-op. *target* that is *source* itself (an edit in place) is
    backed up the same way, so ``undo_last_edit`` undoes that edit and no earlier one.
    """

    del source  # an edit in place keeps its .bak like any other replaced document
    preimage: bytes | None = None
    path: Path | None = None
    if isinstance(target, (str, os.PathLike)) and os.fspath(target):
        path = Path(target)
        if path.is_file():
            preimage = path.read_bytes()
    try:
        yield
    finally:
        if path is not None and preimage is not None and _file_bytes(path) != preimage:
            try:
                backup_replaced_output(path, preimage=preimage)
            except BaseException:
                _restore_file_bytes(path, preimage)
                raise


def _file_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _restore_file_bytes(path: Path, data: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# The publish module: every document (.hwpx/.hwp) byte this package writes to disk
# goes through the functions below or through WorkspaceResolver.atomic_publish_bytes.
# tests/test_document_write_sites.py fails when a write appears anywhere else.
# ---------------------------------------------------------------------------

UNDO_RECORD_SCHEMA = "hwpx-automation.undo-backup/v1"


def revision_of(data: bytes) -> str:
    """The revision label of document bytes (the ``document_revision`` form)."""

    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def undo_record_path_for(path: Path) -> Path:
    """``<name>.bak.json``: which ``.bak`` belongs before which current file."""

    return path.with_suffix(path.suffix + ".bak.json")


def replace_file_bytes(path: str | os.PathLike[str], data: bytes, *, mode: int | None = None) -> Path:
    """Atomically put *data* at *path*: a temporary file beside it, flushed, then renamed.

    The writer for paths no workspace guard covers (library calls, the ``hwpx`` command,
    backups and undo records). Tool calls publish through a guard instead.
    """

    target = Path(path)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temporary, stat.S_IMODE(mode))
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return target


def write_undo_record(target: Path, *, backup: bytes, successor: bytes) -> Path:
    record = undo_record_path_for(target)
    payload = {
        "schemaVersion": UNDO_RECORD_SCHEMA,
        "document": target.name,
        "backupRevision": revision_of(backup),
        "successorRevision": revision_of(successor),
    }
    return replace_file_bytes(
        record, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )


def read_undo_record(target: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(undo_record_path_for(target).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict) or payload.get("schemaVersion") != UNDO_RECORD_SCHEMA:
        return None
    return payload


def undo_backup_problem(target: Path, *, current: bytes, backup: bytes) -> str | None:
    """Why ``<name>.bak`` is not the state from just before the current file, or None.

    ``no_record``: no write of this package made that ``.bak`` (or its record is gone).
    ``backup_changed``: the ``.bak`` holds other bytes than the write left there.
    ``document_changed``: the document was written after that ``.bak`` was made, by a writer
    that kept no backup (another program, or a write that failed before its backup).
    """

    record = read_undo_record(target)
    if record is None:
        return "no_record"
    if record.get("backupRevision") != revision_of(backup):
        return "backup_changed"
    if record.get("successorRevision") != revision_of(current):
        return "document_changed"
    return None


def is_hwp_name(path: str | os.PathLike[str]) -> bool:
    """Whether writing *path* writes HWP 5.0 (python-hwpx picks the format by extension)."""

    return os.fspath(path).lower().endswith(".hwp")


def refuse_existing_hwp_overwrite(
    target: Path | str, *, target_exists: bool | None = None
) -> None:
    """Refuse writing over an ``.hwp`` file that is already there.

    ``.hwp`` is an input format here: it is read into the HWPX document model and
    edited through an ``.hwpx`` copy. The HWP 5.0 writer rebuilds a file from that
    model, so writing ``.hwp`` over an ``.hwp`` already on disk would replace a file
    Hancom Office saved with a rebuilt one, whichever document is written: one
    opened from that ``.hwp`` (edit in place) or an ``.hwpx`` copied back over it.
    Core refuses only ``doc.save(<source>.hwp)`` (``hwp5-overwrite-source``); the
    save paths here serialize with ``to_bytes(format="hwp")``, which has no path, so
    they ask this first, before any backup. A dry run asks it too. Writing a new
    ``.hwp`` path (experimental) is not refused.

    *target_exists* is for storages whose target is not a local path.
    """

    from .errors import HwpDocumentError

    if not is_hwp_name(target):
        return
    exists = os.path.lexists(target) if target_exists is None else target_exists
    if not exists:
        return
    raise HwpDocumentError(
        "이미 있는 .hwp 파일은 덮어쓰지 않습니다. 그 파일은 바뀌지 않았습니다.",
        code="HWP_OVERWRITE_EXISTING",
        details={
            "path": str(target),
            "hwpxCopy": str(Path(target).with_suffix(".hwpx")),
        },
    )


def refuse_existing_output(target: Path | str) -> None:
    """Refuse an output that must be a new file but is already there."""

    from .errors import HwpDocumentError

    if os.path.lexists(target):
        raise HwpDocumentError(
            "출력 파일이 이미 있어 쓰지 않았습니다. 그 파일은 바뀌지 않았습니다.",
            code="OUTPUT_ALREADY_EXISTS",
            details={"path": str(target)},
        )


def refuse_read_only_output(target: Path | str) -> None:
    """Refuse writing over a file marked read-only, before anything is staged or backed up.

    The same question for a dry run and a real write (#246): on Windows replacing a read-only
    file fails half way through a publish; everywhere, a read-only mark says "do not change".
    """

    path = Path(target)
    if path.is_file() and not os.access(path, os.W_OK):
        raise PermissionError(f"output is read-only: {path.name}")


@dataclass(frozen=True)
class PublishReceipt:
    """What :func:`publish_document_bytes` did: the path, the backup, the new revision."""

    path: Path
    backup: BackupReport
    revision: str
    replaced: bool
    written: bool
    publication: WorkspaceOutputGuard | None = None


_ACTIVE_WORKSPACE_RESOLVER: ContextVar[WorkspaceResolver | None] = ContextVar(
    "hwpx_active_workspace_resolver", default=None
)


def current_workspace_resolver() -> WorkspaceResolver | None:
    """Return the active request-scoped workspace resolver, if any."""

    return _ACTIVE_WORKSPACE_RESOLVER.get()


@contextmanager
def active_workspace_resolver(resolver: WorkspaceResolver) -> Iterator[None]:
    """Bind *resolver* for downstream helpers that preserve a frozen signature."""

    token = _ACTIVE_WORKSPACE_RESOLVER.set(resolver)
    try:
        yield
    finally:
        _ACTIVE_WORKSPACE_RESOLVER.reset(token)


def guard_workspace_output(storage: Any, target: Path) -> Path:
    """Bind *target* to an authorized symlink-free parent when local storage supports guards."""

    if hasattr(storage, "capture_output_guard"):
        return storage.capture_output_guard(target, create_parents=True).path
    return target


def publish_workspace_artifact(storage: Any, target: Path, data: bytes) -> Path:
    """Publish non-document artifact bytes atomically through the storage output guard."""

    if hasattr(storage, "capture_output_guard") and hasattr(storage, "atomic_publish_bytes"):
        guard = storage.capture_output_guard(target, create_parents=True)
        storage.atomic_publish_bytes(guard, data)
        return guard.path
    target.parent.mkdir(parents=True, exist_ok=True)
    replace_file_bytes(target, data)
    return target


def publish_document_bytes(
    target: str | os.PathLike[str],
    data: bytes,
    *,
    resolver: WorkspaceResolver | None = None,
    guard: WorkspaceOutputGuard | None = None,
    mode: int | None = None,
    backup: bool = True,
    if_exists: str = "backup",
    verify: Any = None,
    create_parents: bool = True,
) -> PublishReceipt:
    """Write document bytes to *target*: the one way this package puts a document on disk.

    In order:

    1. an ``.hwp`` already at *target* is refused (``HWP_OVERWRITE_EXISTING``);
    2. a file already at *target* is refused when *if_exists* is ``"refuse"``
       (``OUTPUT_ALREADY_EXISTS``); with ``"backup"`` (today's rule) it is replaced and kept;
    3. the bytes are published atomically, through *guard* (or one *resolver* captures) for a
       path inside the workspace, else through a temporary file beside *target*;
    4. *verify* (a callable taking the path) checks the written file; if it raises, the file
       goes back to what it held (or away, if it was new) and the error is raised;
    5. only then does the replaced file become ``<name>.bak`` (*backup*), with the undo record.
       If that fails the file goes back too.

    Bytes equal to what *target* already holds are not written and make no backup.
    """

    path = Path(guard.path if guard is not None else target)
    refuse_existing_hwp_overwrite(path)
    if if_exists not in {"backup", "refuse", "replace"}:
        raise ValueError(f"unknown if_exists policy: {if_exists!r}")
    if guard is None and resolver is None:
        resolver = current_workspace_resolver()
    if guard is None and resolver is not None:
        guard = resolver.capture_output(path, create_parents=create_parents)
        path = guard.path
    if guard is not None:
        if resolver is None:
            raise ValueError("a guard publishes through its resolver")
        preimage = resolver.read_guarded_bytes(guard) if guard.target_existed else None
    else:
        preimage = path.read_bytes() if path.is_file() else None
        if preimage is None and os.path.lexists(path):
            raise IsADirectoryError(f"output is not a regular file: {path}")
    if preimage is not None and if_exists == "refuse":
        refuse_existing_output(path)
    if preimage is not None and preimage == data:
        return PublishReceipt(path, BackupReport(None), revision_of(data), True, False, guard)

    publication: WorkspaceOutputGuard | None = None
    if guard is not None and resolver is not None:
        publication = resolver.atomic_publish_bytes(guard, data, mode=mode)
    else:
        if create_parents:
            path.parent.mkdir(parents=True, exist_ok=True)
        if if_exists == "refuse":
            _publish_new_file(path, data, mode=mode)
        else:
            replace_file_bytes(path, data, mode=mode)

    try:
        if verify is not None:
            verify(path)
        report = BackupReport(None)
        if backup and preimage is not None:
            report = backup_replaced_output(path, preimage=preimage, successor=data)
    except BaseException:
        if preimage is None:
            path.unlink(missing_ok=True)
        else:
            _restore_file_bytes(path, preimage)
        raise
    return PublishReceipt(path, report, revision_of(data), preimage is not None, True, publication)


def publish_document_file(
    target: str | os.PathLike[str],
    staged: str | os.PathLike[str],
    **options: Any,
) -> PublishReceipt:
    """:func:`publish_document_bytes` for bytes a writer staged in a temporary file."""

    return publish_document_bytes(target, Path(staged).read_bytes(), **options)


def _publish_new_file(path: Path, data: bytes, *, mode: int | None = None) -> None:
    """Create *path* with *data*; never replace a file that appears meanwhile."""

    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temporary, stat.S_IMODE(mode))
        try:
            os.link(temporary, path)
        except FileExistsError:
            refuse_existing_output(path)
            raise
        except OSError:
            # No hard links here (some network or FAT volumes): a last look, then a rename.
            refuse_existing_output(path)
            os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def swap_with_backup(target: Path, *, current: bytes, backup: bytes) -> None:
    """Undo for a path no guard covers: the ``.bak`` bytes become the file and the other way round.

    The undo record then names the new pair, so a second undo puts the edit back.
    """

    backup_path = backup_path_for(target)
    replace_file_bytes(target, backup)
    try:
        replace_file_bytes(backup_path, current)
    except BaseException:
        _restore_file_bytes(target, current)
        raise
    write_undo_record(target, backup=current, successor=backup)
