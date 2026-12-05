# SPDX-License-Identifier: Apache-2.0
"""Storage backends for HWPX document operations."""

from __future__ import annotations

import copy
import filecmp
import hashlib
import logging
import os
import re
import shutil
import tempfile
import threading
import weakref
import zipfile
from collections import OrderedDict
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Protocol, Tuple, cast
from urllib import error, parse, request

try:  # python-hwpx >= 2.10.3
    from hwpx.tools.package_validator import validate_package
except Exception as exc:  # pragma: no cover - depends on installed python-hwpx
    validate_package = None
    _PACKAGE_VALIDATOR_IMPORT_ERROR: Exception | None = exc
else:
    _PACKAGE_VALIDATOR_IMPORT_ERROR = None

try:  # python-hwpx >= 2.10.3
    from hwpx.tools.package_validator import is_editor_open_blocking_issue
except Exception as exc:  # pragma: no cover - depends on installed python-hwpx
    is_editor_open_blocking_issue = None
    _OPEN_SAFETY_CLASSIFIER_IMPORT_ERROR: Exception | None = exc
else:
    _OPEN_SAFETY_CLASSIFIER_IMPORT_ERROR = None

from . import quality as quality_contract
from .errors import HwpDocumentError
from .upstream import (
    HwpxDocument,
    hwp5_conversion_report,
    hwp5_document_bytes,
    hwpx_view_bytes,
    is_hwp5_source,
    is_hwp5_target,
    native_hwp5_supported,
    open_document,
    validate_document_path,
)
from .workspace import (
    LEGACY_SANDBOX_ROOT_ENV,
    LEGACY_WORKSPACE_ROOTS_ENV,
    WORKSPACE_ROOTS_ENV,
    WorkspaceConfigurationError,
    WorkspaceMissingParentGuard,
    WorkspaceOutputGuard,
    WorkspaceResolver,
    publish_document_bytes,
    refuse_existing_hwp_overwrite,
    refuse_read_only_output,
    replace_file_bytes,
)
from .network_policy import NetworkPolicy, build_policy_opener

_REQUIRED_HWPX_FILES = [
    "mimetype",
    "Contents/content.hpf",
    "Contents/header.xml",
    "Contents/section0.xml",
]
_SECTION_XML_RE = re.compile(r"^Contents/section\d+\.xml$")
_PLACEHOLDER_PATTERNS = [
    re.compile(r"\[[^\[\]\n]{1,100}\]"),
    re.compile(r"\[\[[^\[\]\n]{1,100}\]\]"),
    re.compile(r"\{\{[^{}\n]{1,100}\}\}"),
    re.compile(r"__[^_\n]{1,100}__"),
]
_UNESCAPED_AMP_RE = re.compile(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9A-Fa-f]+;)")
_NESTED_OPENING_TAG_RE = re.compile(r"<hp:t\b[^>]*>[^<]*(<(?!/?hp:)[^>]+>)")
_EMPTY_HP_T_RE = re.compile(r"<hp:t\b[^>]*>\s*</hp:t>")

HwpxVerificationSource = Path | bytes


class DocumentStorage(Protocol):
    """Protocol describing storage backends used by :class:`HwpxOps`."""

    base_directory: Path

    def resolve_path(self, path: str, *, must_exist: bool = True) -> Path:
        """Return the backend-specific absolute path for *path*."""

    def resolve_output_path(self, path: str) -> Path:
        """Return a path suitable for writing output."""

    def relative_path(self, path: Path) -> str:
        """Return a user-friendly relative representation of *path*."""

    def ensure_backup(self, path: Path) -> Optional[Path]:
        """Create a backup of *path* if it exists, returning the backup path."""

    def maybe_backup(self, path: Path) -> None:
        """Create a backup of *path* when backend policy requires it."""

    def open_document(self, path: str) -> Tuple[HwpxDocument, Path]:
        """Open the document located at *path* and return it with the resolved path."""

    def save_document(
        self,
        document: HwpxDocument,
        target: Path,
        *,
        quality: Any = None,
        backup: bool | None = None,
    ) -> Dict[str, Any]:
        """Persist *document* to *target* using backend specific rules.

        *backup* asks for the replaced file to be kept as ``<name>.bak``
        (``None``: the backend's own policy)."""


class LocalDocumentStorage:
    """Filesystem based :class:`DocumentStorage` implementation."""

    def __init__(
        self,
        *,
        base_directory: Path | None = None,
        auto_backup: bool = False,
        logger: logging.Logger | None = None,
        workspace_resolver: WorkspaceResolver | None = None,
    ) -> None:
        if workspace_resolver is not None and base_directory is not None:
            raise ValueError("base_directory and workspace_resolver are mutually exclusive")
        self._deferred_workspace_error: WorkspaceConfigurationError | None = None
        if workspace_resolver is not None:
            self._workspace: WorkspaceResolver | None = workspace_resolver
        elif base_directory is not None:
            self._workspace = WorkspaceResolver.from_roots([base_directory])
        else:
            # Implicit cwd fallback. When neither HWPX_AUTOMATION_WORKSPACE_ROOTS
            # nor its supported HWPX_MCP_WORKSPACE_ROOTS fallback nor the
            # legacy root is configured and the cwd is degenerate (e.g. a GUI MCP
            # client launched from C:\Windows\System32 or /), defer the actionable
            # error to first use so import and startup do not crash and
            # mcp_server_health can still report the misconfiguration.
            try:
                self._workspace = WorkspaceResolver.from_environment()
            except WorkspaceConfigurationError as exc:
                if (
                    os.environ.get(WORKSPACE_ROOTS_ENV) is not None
                    or os.environ.get(LEGACY_WORKSPACE_ROOTS_ENV) is not None
                    or os.environ.get(LEGACY_SANDBOX_ROOT_ENV) is not None
                ):
                    raise
                self._workspace = None
                self._deferred_workspace_error = exc
        self.base_directory = (
            self._workspace.primary_root
            if self._workspace is not None
            else Path(os.devnull)
        )
        self._auto_backup = auto_backup
        self._logger = logger or logging.getLogger(__name__)

    @property
    def workspace(self) -> WorkspaceResolver:
        if self._workspace is None:
            # A degenerate/unconfigured cwd fallback deferred this error so the
            # server could boot; surface it now as a clean WORKSPACE_ROOT_INVALID.
            raise cast(WorkspaceConfigurationError, self._deferred_workspace_error)
        return self._workspace

    def resolve_path(self, path: str, *, must_exist: bool = True) -> Path:
        return self.workspace.resolve(path, must_exist=must_exist)

    def resolve_output_path(self, path: str) -> Path:
        return self.workspace.resolve_output(path)

    def capture_output_guard(
        self,
        path: str | os.PathLike[str],
        *,
        create_parents: bool = True,
    ) -> WorkspaceOutputGuard:
        return self.workspace.capture_output(path, create_parents=create_parents)

    def capture_output_precondition(
        self,
        path: str | os.PathLike[str],
    ) -> WorkspaceOutputGuard | WorkspaceMissingParentGuard:
        return self.workspace.capture_output_precondition(path)

    def materialize_output_guard(
        self,
        precondition: WorkspaceOutputGuard | WorkspaceMissingParentGuard,
    ) -> WorkspaceOutputGuard:
        return self.workspace.materialize_output_guard(precondition)

    def cleanup_owned_parent_directories(
        self,
        guard: WorkspaceOutputGuard,
    ) -> bool:
        return self.workspace.cleanup_owned_parent_directories(guard)

    def atomic_write_bytes(
        self,
        guard: WorkspaceOutputGuard,
        data: bytes,
        *,
        mode: int | None = None,
    ) -> Path:
        return self.workspace.atomic_write_bytes(guard, data, mode=mode)

    def atomic_publish_bytes(
        self,
        guard: WorkspaceOutputGuard,
        data: bytes,
        *,
        mode: int | None = None,
    ) -> WorkspaceOutputGuard:
        """Publish and return the exact candidate identity for transaction ownership."""

        return self.workspace.atomic_publish_bytes(guard, data, mode=mode)

    def read_guarded_bytes(self, guard: WorkspaceOutputGuard) -> bytes:
        """Read the exact preimage represented by an output guard."""

        return self.workspace.read_guarded_bytes(guard)

    def remove_guarded_output(self, guard: WorkspaceOutputGuard) -> None:
        """Remove only the exact candidate represented by an output guard."""

        self.workspace.remove_output(guard)

    def relative_path(self, path: Path) -> str:
        return self.workspace.display_path(path)

    def ensure_backup(self, path: Path) -> Optional[Path]:
        if not path.exists():
            return None
        if path.suffix.lower() == ".hwpx":
            require_hwpx_editor_open_safe(path, role="backup source")
        backup = path.with_suffix(path.suffix + ".bak")
        if _same_file_content(path, backup):
            # The same content is already in the ``.bak``; copying it a second
            # time changes nothing (audit EFF-15).
            return backup
        replace_file_bytes(backup, path.read_bytes())
        return backup

    def maybe_backup(self, path: Path) -> None:
        if not self._auto_backup:
            return
        backup = self.ensure_backup(path)
        if backup is not None:
            self._logger.info(
                "created backup",
                extra={"path": str(path), "backup": str(backup)},
            )

    def open_document(self, path: str) -> Tuple[HwpxDocument, Path]:
        resolved = self.resolve_path(path)
        document = open_local_document(resolved, role="local HWPX open")
        return document, resolved

    def save_document(
        self,
        document: HwpxDocument,
        target: Path,
        *,
        quality: Any = None,
        backup: bool | None = None,
    ) -> Dict[str, Any]:
        """Save *document* at *target* through the save gate, then publish it.

        Nothing is written before the gate passes: the document is staged in an
        isolated temporary file, checked, and only then published through the
        workspace guard (:func:`hwpx_automation.workspace.publish_document_bytes`).
        The file it replaces becomes ``<name>.bak`` after the publish succeeded
        (*backup*; ``None`` follows the storage's auto-backup setting), so a
        refused or failed save leaves the folder as it was.
        """

        # General document saves use the SavePipeline gate. Byte-preserving
        # form writers have their own guarded open-safety publication path.
        quality_contract.assert_write_capability()
        if is_hwp5_target(target):
            require_native_hwp5()
            refuse_existing_hwp_overwrite(target)
        refuse_read_only_output(target)  # asked by the dry run too (#246)
        keep_backup = self._auto_backup if backup is None else backup
        if keep_backup and target.suffix.lower() == ".hwpx" and target.is_file():
            # The file a save replaces must itself open safely: it becomes the .bak
            # that undo_last_edit would put back.
            require_hwpx_editor_open_safe(target, role="backup source")
        guard = self.capture_output_guard(target)
        pre_save_snapshot = build_hwpx_presave_snapshot(target)
        # Validate in an isolated temp, then publish through the identity-bound
        # workspace guard. Candidate creation never follows the output parent.
        # The gate always checks HWPX parts, so an .hwp target is staged as HWPX.
        tmp_fd, tmp_path_str = tempfile.mkstemp(suffix=_staging_suffix(target))
        tmp_path = Path(tmp_path_str)
        try:
            os.close(tmp_fd)
            with quality_contract.collect_save_receipts() as receipts:
                report = quality_contract.save_through_pipeline(document, tmp_path, quality=quality)
            # The gate already checked these exact bytes (audit EFF-08/15): take its verdict over
            # instead of running the same three checks again on them.
            take_over_gate_verdict(tmp_path, receipts)
            verification_report = build_hwpx_verification_report(tmp_path, pre_save_snapshot)
            if not verification_report["openSafety"]["ok"]:
                raise RuntimeError(
                    "saved HWPX failed open-safety verification: "
                    + verification_report["openSafety"]["summary"]
                )
            data = _published_bytes(document, target, tmp_path, verification_report)
        finally:
            tmp_path.unlink(missing_ok=True)
        receipt = publish_document_bytes(
            target,
            data,
            resolver=self.workspace,
            guard=guard,
            backup=keep_backup,
        )
        if receipt.backup.backup_path is not None:
            self._logger.info(
                "created backup",
                extra={"path": str(target), "backup": str(receipt.backup.backup_path)},
            )
        verification_report["filePath"] = str(target)
        verification_report["backup"] = receipt.backup.to_dict()
        verification_report["visualComplete"] = quality_contract.visual_complete_block(report)
        if receipts:
            # python-hwpx's own receipt: patch or rebuild, which parts changed, what it did not check.
            verification_report["mutationReport"] = quality_contract.mutation_receipt_payload(receipts[-1])
        return verification_report


class RemoteDocumentClient(Protocol):
    """Protocol describing the minimal HTTP client interface required."""

    def download(self, path: str) -> bytes:
        """Return the binary payload for *path* from the remote service."""

    def upload(self, path: str, data: bytes) -> None:
        """Persist *data* to *path* on the remote service."""


#: The one package error the open gate admits. python-hwpx reports a section whose
#: ``hp:secPr`` sits in a later paragraph than its first one with this code in the
#: message (6.x's ``section.insert_paragraphs(0, ...)`` left files that way). Such a
#: file opens and reads as it is: Hancom starts a new section at that paragraph.
#: python-hwpx 7.0.2 through 7.1.x report it as a package error and move the settings
#: to the first paragraph when saving; after python-hwpx#912 it is a warning and kept.
_SECTION_SETTINGS_NOT_FIRST_MARKER = "(section-properties-not-first)"


def _only_section_settings_not_first(package: Mapping[str, Any]) -> bool:
    """Whether every blocking package error is the section-settings shape a save repairs."""

    errors = package.get("errors")
    return bool(
        isinstance(errors, list)
        and errors
        and all(
            isinstance(error, str) and _SECTION_SETTINGS_NOT_FIRST_MARKER in error
            for error in errors
        )
    )


def open_safety_admits_editing(report: Mapping[str, Any]) -> bool:
    """Whether a document with this open-safety report may be opened, backed up and restored.

    True for a passing report and for one whose only package error is
    ``section-properties-not-first`` (see :func:`require_hwpx_editor_open_safe`).
    A file about to be written is held to ``report["ok"]`` instead.
    """

    return _report_allows_editor_open(report)


def _report_allows_editor_open(report: Mapping[str, Any]) -> bool:
    package = report.get("validatePackage", {})
    reopen = report.get("reopen", {})
    if not (
        isinstance(package, Mapping)
        and isinstance(reopen, Mapping)
        and reopen.get("ok")
    ):
        return False
    return bool(package.get("ok")) or _only_section_settings_not_first(package)


def require_hwpx_editor_open_safe(
    source: HwpxVerificationSource,
    *,
    role: str,
) -> Dict[str, Any]:
    """Fail only on conditions expected to stop an editor from opening HWPX.

    A file whose only package error is ``section-properties-not-first`` is admitted
    (the returned report still says ``ok: False``; after python-hwpx#912 the shape is a
    warning and the report says ``ok: True``): read tools read it, and a save keeps or
    moves the settings as the installed python-hwpx does. Any other
    failure is refused as ``DOCUMENT_OPEN_FAILED``, whose suggestion names
    ``repair_hwpx``; the error carries no path and none of the validators' text.
    """

    open_safety = build_hwpx_open_safety_report(source)
    if not _report_allows_editor_open(open_safety):
        failed_checks = [
            name
            for name in ("validatePackage", "reopen")
            if not open_safety[name].get("ok")
        ]
        raise HwpDocumentError(
            f"{role} failed open-safety verification: "
            + open_safety["summary"],
            code="DOCUMENT_OPEN_FAILED",
            details={"failedChecks": failed_checks},
        )
    return open_safety


def require_native_hwp5() -> None:
    """Refuse ``.hwp`` work clearly when the installed core cannot read or write it."""

    if not native_hwp5_supported():
        raise HwpDocumentError(
            "설치된 python-hwpx는 HWP 5.0(.hwp) 문서를 열거나 저장하지 못합니다.",
            code="READ_ONLY_HWP_DOCUMENT",
        )


def open_local_document(path: Path, *, role: str) -> HwpxDocument:
    """Open a local HWPX or HWP 5.0 document for editing.

    An HWPX package must pass the editor open-safety check first. An ``.hwp``
    file is converted by python-hwpx, which refuses damaged, encrypted and
    DRM files itself (``Hwp5Error``).
    """

    if is_hwp5_source(path):
        require_native_hwp5()
        return open_document(path)
    require_hwpx_editor_open_safe(path, role=role)
    return open_document(path)


def require_hwpx_package(
    source: Path | str, *, output: Path | str | None = None
) -> None:
    """Refuse an ``.hwp`` source or output for editors that patch HWPX package bytes."""

    if is_hwp5_source(source) or (output is not None and is_hwp5_target(output)):
        raise HwpDocumentError(
            "이 도구는 HWPX 패키지의 바이트를 직접 고치므로 HWP 5.0(.hwp) 문서를 입력이나 출력으로 쓸 수 없습니다.",
            code="HWPX_PACKAGE_REQUIRED",
        )


def _staging_suffix(target: Path) -> str:
    return ".hwpx" if is_hwp5_target(target) else (target.suffix or ".hwpx")


def _published_bytes(
    document: HwpxDocument,
    target: Path,
    staged: Path,
    verification_report: Dict[str, Any],
) -> bytes:
    """The bytes to publish at *target*: the verified HWPX, or HWP 5.0 for ``.hwp``.

    The HWP 5.0 bytes are reopened before anything is written, and the report
    records what an ``.hwp`` source could not carry into the document model.
    """

    conversion = hwp5_conversion_report(document)
    if conversion is not None and (conversion["unconverted"] or conversion["dropped"]):
        verification_report["hwpConversion"] = conversion
        verification_report["warnings"].append(
            "content the .hwp source could not carry into the document model is not in the saved file"
        )
    if not is_hwp5_target(target):
        return staged.read_bytes()
    data = hwp5_document_bytes(document)
    reopened = open_document(data)
    reopened.close()
    verification_report["format"] = "hwp"
    verification_report["fileSizeBytes"] = len(data)
    return data


@dataclass(slots=True)
class _RestDocumentClient:
    """Default HTTP client used by :class:`HttpDocumentStorage`."""

    base_url: str
    timeout: float | None
    headers: Mapping[str, str]
    allow_private_network: bool | None = None
    max_response_bytes: int = 128 * 1024 * 1024
    _network_policy: NetworkPolicy = field(init=False, repr=False)
    _opener: Any = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.base_url:
            raise ValueError("HTTP storage requires a base URL")
        self._network_policy = (
            NetworkPolicy.from_environment()
            if self.allow_private_network is None
            else NetworkPolicy(allow_private_network=self.allow_private_network)
        )
        self._opener = build_policy_opener(self._network_policy)

    def download(self, path: str) -> bytes:
        url = self._build_url(path)
        req = request.Request(url, method="GET")
        for key, value in self.headers.items():
            req.add_header(key, value)
        try:
            with self._opener.open(req, timeout=self.timeout) as response:
                data = response.read(self.max_response_bytes + 1)
        except error.HTTPError as exc:
            if exc.code == 404:
                raise FileNotFoundError(path) from exc
            raise RuntimeError(f"HTTP download failed: {exc}") from exc
        except error.URLError as exc:
            raise RuntimeError(f"HTTP download failed: {exc}") from exc
        if len(data) > self.max_response_bytes:
            raise ValueError(
                f"HTTP download exceeded maximum size of {self.max_response_bytes} bytes"
            )
        return data

    def upload(self, path: str, data: bytes) -> None:
        url = self._build_url(path)
        req = request.Request(url, data=data, method="PUT")
        for key, value in self.headers.items():
            req.add_header(key, value)
        req.add_header("Content-Type", "application/octet-stream")
        try:
            with self._opener.open(req, timeout=self.timeout):
                return None
        except error.HTTPError as exc:
            raise RuntimeError(f"HTTP upload failed: {exc}") from exc
        except error.URLError as exc:
            raise RuntimeError(f"HTTP upload failed: {exc}") from exc

    def _build_url(self, path: str) -> str:
        query = parse.urlencode({"path": path})
        url = f"{self.base_url.rstrip('/')}/documents?{query}"
        return self._network_policy.validate_url(url)


class HttpDocumentStorage:
    """HTTP based :class:`DocumentStorage` implementation with local caching."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout: float | None = None,
        headers: Mapping[str, str] | None = None,
        client: RemoteDocumentClient | None = None,
        logger: logging.Logger | None = None,
        allow_private_network: bool | None = None,
    ) -> None:
        if client is None and not base_url:
            raise ValueError("HTTP storage requires either a base URL or a client")

        self.base_directory = Path("/")
        self._logger = logger or logging.getLogger(__name__)
        self._headers = dict(headers or {})
        self._client = client or _RestDocumentClient(
            base_url=base_url or "",
            timeout=timeout,
            headers=self._headers,
            allow_private_network=allow_private_network,
        )
        self._cache_dir = Path(tempfile.mkdtemp(prefix="hwpx_http_cache_"))
        self._cache: Dict[str, Path] = {}
        self._cache_finalizer = weakref.finalize(
            self, shutil.rmtree, str(self._cache_dir), True
        )

    def close(self) -> None:
        """Remove the temporary cache directory created for this HTTP storage."""

        self._cache.clear()
        self._cache_finalizer()

    def __enter__(self) -> HttpDocumentStorage:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def resolve_path(self, path: str, *, must_exist: bool = True) -> Path:
        # HTTP storage treats the provided path as an opaque identifier.
        return Path(path)

    def resolve_output_path(self, path: str) -> Path:
        return self.resolve_path(path, must_exist=False)

    def relative_path(self, path: Path) -> str:
        return str(path)

    def ensure_backup(self, path: Path) -> Optional[Path]:
        # Backups are left to the remote service.
        return None

    def maybe_backup(self, path: Path) -> None:
        # No-op; backups must be handled remotely if supported.
        return None

    def open_document(self, path: str) -> Tuple[HwpxDocument, Path]:
        try:
            payload = self._client.download(path)
        except FileNotFoundError:
            raise
        except Exception as exc:  # pragma: no cover - handled in tests for fake clients
            raise RuntimeError(f"HTTP storage open failed: {exc}") from exc

        local_path = self._cache_path(path)
        tmp_fd, tmp_path_str = tempfile.mkstemp(
            suffix=local_path.suffix or ".hwpx",
            dir=str(local_path.parent),
        )
        tmp_path = Path(tmp_path_str)
        try:
            with os.fdopen(tmp_fd, "wb") as tmp_fh:
                tmp_fh.write(payload)
            if is_hwp5_source(tmp_path):
                require_native_hwp5()
            else:
                require_hwpx_editor_open_safe(tmp_path, role="HTTP storage open")
            os.replace(tmp_path, local_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        self._cache[path] = local_path

        document = open_document(local_path)
        return document, Path(path)

    def save_document(
        self,
        document: HwpxDocument,
        target: Path,
        *,
        quality: Any = None,
        backup: bool | None = None,
    ) -> Dict[str, Any]:
        del backup  # backups are left to the remote service
        quality_contract.assert_write_capability()
        if is_hwp5_target(target):
            require_native_hwp5()
        remote_key = str(target)
        cache_path = self._cache.get(remote_key)
        if cache_path is None:
            cache_path = self._cache_path(remote_key)
            self._cache[remote_key] = cache_path
        if is_hwp5_target(target):
            # The remote file is known to exist when it was opened (cached) here.
            refuse_existing_hwp_overwrite(target, target_exists=cache_path.exists())

        pre_save_snapshot = build_hwpx_presave_snapshot(cache_path if cache_path.exists() else None)
        tmp_fd, tmp_path_str = tempfile.mkstemp(
            suffix=_staging_suffix(cache_path),
            dir=str(cache_path.parent),
        )
        tmp_path = Path(tmp_path_str)
        replaced = False

        try:
            os.close(tmp_fd)
            try:
                report = quality_contract.save_through_pipeline(document, tmp_path, quality=quality)
                verification_report = build_hwpx_verification_report(tmp_path, pre_save_snapshot)
                if not verification_report["openSafety"]["ok"]:
                    raise RuntimeError(
                        "saved HWPX failed open-safety verification: "
                        + verification_report["openSafety"]["summary"]
                    )
                verification_report["visualComplete"] = quality_contract.visual_complete_block(report)
                payload = _published_bytes(document, target, tmp_path, verification_report)
                if is_hwp5_target(target):
                    tmp_path.write_bytes(payload)
            except quality_contract.QualityGateError:
                raise
            except Exception as exc:  # pragma: no cover - unexpected save error
                raise RuntimeError(f"HTTP storage save failed: {exc}") from exc

            try:
                self._client.upload(remote_key, payload)
            except Exception as exc:  # pragma: no cover - handled in tests for fake clients
                raise RuntimeError(f"HTTP storage save failed: {exc}") from exc
            os.replace(tmp_path, cache_path)
            replaced = True
            return verification_report
        finally:
            if not replaced:
                tmp_path.unlink(missing_ok=True)

    def _cache_path(self, path: str) -> Path:
        suffix = Path(path).suffix or ".hwpx"
        safe_name = parse.quote_plus(path)
        filename = safe_name if safe_name.endswith(suffix) else f"{safe_name}{suffix}"
        return self._cache_dir / filename


def build_hwpx_presave_snapshot(
    source: HwpxVerificationSource | None,
) -> Dict[str, Any] | None:
    if source is None or (isinstance(source, Path) and not source.exists()):
        return None
    return _collect_hwpx_snapshot(source)


def _hwpx_view(source: HwpxVerificationSource) -> HwpxVerificationSource:
    """*source* itself, or for an ``.hwp`` the HWPX package of its document model.

    HWPX verification reads package parts, so an HWP 5.0 file is checked
    through the model python-hwpx opens it to.
    """

    if is_hwp5_source(source):
        require_native_hwp5()
        return hwpx_view_bytes(source)
    return source


def _issue_messages(report: Any, attr_name: str = "issues") -> List[str]:
    return [str(issue) for issue in getattr(report, attr_name, ())]


def _open_safety_dependency_error() -> str | None:
    if validate_package is None:
        detail = (
            str(_PACKAGE_VALIDATOR_IMPORT_ERROR)
            if _PACKAGE_VALIDATOR_IMPORT_ERROR is not None
            else "hwpx.tools.package_validator.validate_package is unavailable"
        )
        return f"python-hwpx>=2.10.3 is required for HWPX open-safety validation: {detail}"
    if is_editor_open_blocking_issue is None:
        detail = (
            str(_OPEN_SAFETY_CLASSIFIER_IMPORT_ERROR)
            if _OPEN_SAFETY_CLASSIFIER_IMPORT_ERROR is not None
            else "hwpx.tools.package_validator.is_editor_open_blocking_issue is unavailable"
        )
        return f"python-hwpx>=2.10.3 is required for HWPX open-safety validation: {detail}"
    return None


def _same_file_content(first: Path, second: Path) -> bool:
    """Whether both paths exist as regular files holding the same bytes."""

    try:
        return (
            first.is_file()
            and second.is_file()
            and filecmp.cmp(str(first), str(second), shallow=False)
        )
    except OSError:
        return False


# One tool call checked the same unchanged document again and again: when it
# was opened, when the transaction backed it up, when storage backed it up, and
# the next call checked the bytes the previous call had just verified and
# written (audit EFF-15: six validations and fifteen opens for one edit). The
# open-safety verdict is a pure function of the package bytes and of the
# validators, so a passing report is remembered under the SHA-256 of the exact
# bytes it was computed for. Every check still happens once per distinct
# content; nothing is trusted by path, size or timestamp.
_OPEN_SAFETY_MEMO_LIMIT = 16
_OPEN_SAFETY_MEMO: "OrderedDict[tuple[Any, ...], Dict[str, Any]]" = OrderedDict()
_OPEN_SAFETY_MEMO_LOCK = threading.Lock()


def _open_safety_memo_key(data: bytes) -> tuple[Any, ...]:
    # The validators are part of the key: a replaced validator (a test double,
    # a reloaded module) never answers from another validator's verdict.
    return (
        hashlib.sha256(data).hexdigest(),
        len(data),
        validate_package,
        is_editor_open_blocking_issue,
        validate_document_path,
        open_document,
    )


def _source_bytes(source: HwpxVerificationSource) -> bytes | None:
    if isinstance(source, bytes):
        return source
    try:
        return Path(source).read_bytes()
    except OSError:
        return None


def clear_open_safety_memo() -> None:
    """Forget every remembered open-safety verdict (tests, long-lived hosts)."""

    with _OPEN_SAFETY_MEMO_LOCK:
        _OPEN_SAFETY_MEMO.clear()


def build_hwpx_open_safety_report(
    source: HwpxVerificationSource,
) -> Dict[str, Any]:
    """Validate the package, validate the document and reopen it.

    A passing verdict for byte-identical content is returned from the memo; a
    failing verdict is never remembered, so its messages always describe the
    source actually given.
    """

    source = _hwpx_view(source)
    before = _source_bytes(source)
    key = _open_safety_memo_key(before) if before is not None else None
    if key is not None:
        with _OPEN_SAFETY_MEMO_LOCK:
            remembered = _OPEN_SAFETY_MEMO.get(key)
            if remembered is not None:
                _OPEN_SAFETY_MEMO.move_to_end(key)
                return copy.deepcopy(remembered)

    report = _compute_hwpx_open_safety_report(source)

    if key is not None and report["ok"]:
        # A path may have been rewritten while it was being validated; remember
        # the verdict only when the bytes are still the ones that were hashed.
        after = before if isinstance(source, bytes) else _source_bytes(source)
        if after is not None and after == before:
            with _OPEN_SAFETY_MEMO_LOCK:
                _OPEN_SAFETY_MEMO[key] = copy.deepcopy(report)
                _OPEN_SAFETY_MEMO.move_to_end(key)
                while len(_OPEN_SAFETY_MEMO) > _OPEN_SAFETY_MEMO_LIMIT:
                    _OPEN_SAFETY_MEMO.popitem(last=False)
    return report


def _compute_hwpx_open_safety_report(
    source: HwpxVerificationSource,
) -> Dict[str, Any]:
    package_payload: Dict[str, Any]
    document_payload: Dict[str, Any]
    reopen_payload: Dict[str, Any]

    dependency_error = _open_safety_dependency_error()
    if dependency_error is not None:
        package_payload = {
            "ok": False,
            "validatorOk": False,
            "errors": [dependency_error],
            "warnings": [],
            "validatorErrors": [dependency_error],
        }
    else:
        try:
            assert validate_package is not None
            package_payload = _package_payload(validate_package(source))
        except Exception as exc:  # noqa: BLE001
            package_payload = {
                "ok": False,
                "validatorOk": False,
                "errors": [str(exc)],
                "warnings": [],
                "validatorErrors": [str(exc)],
            }

    try:
        document_payload = _document_payload(validate_document_path(source))
    except Exception as exc:  # noqa: BLE001
        document_payload = {
            "ok": False,
            "errors": [str(exc)],
            "warnings": [],
        }

    try:
        reopened = open_document(source)
        close = getattr(reopened, "close", None)
        if callable(close):
            close()
        reopen_payload = {"ok": True, "error": None}
    except Exception as exc:  # noqa: BLE001
        reopen_payload = {"ok": False, "error": str(exc)}

    return _open_safety_payload(package_payload, document_payload, reopen_payload)


def _package_payload(package_report: Any) -> Dict[str, Any]:
    assert is_editor_open_blocking_issue is not None
    package_errors = _issue_messages(package_report, "errors")
    blocking_issues = [
        issue for issue in package_report.errors if is_editor_open_blocking_issue(issue)
    ]
    advisory_issues = [
        issue for issue in package_report.errors if not is_editor_open_blocking_issue(issue)
    ]
    blocking_package_errors = [str(issue) for issue in blocking_issues]
    compatibility_warnings = [str(issue) for issue in advisory_issues]
    return {
        "ok": not blocking_package_errors,
        "validatorOk": bool(package_report.ok),
        "errors": blocking_package_errors,
        "warnings": [*_issue_messages(package_report, "warnings"), *compatibility_warnings],
        "validatorErrors": package_errors,
    }


def _document_payload(document_report: Any) -> Dict[str, Any]:
    return {
        "ok": bool(document_report.ok),
        "errors": _issue_messages(document_report, "errors"),
        "warnings": _issue_messages(document_report, "warnings"),
    }


# The checks python-hwpx's own save gate runs, as this module imported them. A saved archive's
# verdict is taken over from the gate only while these are still the ones in use here.
_ENGINE_OPEN_SAFETY_CHECKS = (validate_package, is_editor_open_blocking_issue, validate_document_path, open_document)


def remember_open_safety_from_save(data: bytes, gate_report: Any) -> bool:
    """Take over the save gate's open-safety verdict for the archive it just wrote.

    ``doc.save`` runs python-hwpx's ``validate_editor_open_safety`` on the archive it writes --
    the package check, the document check and a reopen, the three checks
    :func:`build_hwpx_open_safety_report` runs -- and returns that report as
    ``MutationReport.editor_open_safety``, bound to those bytes by their digest. Checking the
    same bytes again only repeats the work, so a passing report is remembered under *data*'s
    key, as if this module had computed it. Nothing is remembered for a failing or missing
    report, or while any of the checks here has been replaced (a test double, a reloaded
    module): then the next check runs in full. Returns whether the verdict was taken over.
    """

    if gate_report is None or not getattr(gate_report, "ok", False):
        return False
    if not data.startswith(b"PK\x03\x04"):
        # An .hwp save's report is about the HWPX it was made from, not these bytes.
        return False
    current =(validate_package, is_editor_open_blocking_issue, validate_document_path, open_document)
    if any(now is not then for now, then in zip(current, _ENGINE_OPEN_SAFETY_CHECKS)):
        return False
    if validate_package is None or is_editor_open_blocking_issue is None:
        return False
    package_report = getattr(gate_report, "validate_package", None)
    document_report = getattr(gate_report, "validate_document", None)
    if package_report is None or document_report is None or not getattr(gate_report, "reopen_ok", False):
        return False
    report = _open_safety_payload(
        _package_payload(package_report),
        _document_payload(document_report),
        {"ok": True, "error": None},
    )
    if not report["ok"]:
        return False
    key = _open_safety_memo_key(data)
    with _OPEN_SAFETY_MEMO_LOCK:
        _OPEN_SAFETY_MEMO[key] = copy.deepcopy(report)
        _OPEN_SAFETY_MEMO.move_to_end(key)
        while len(_OPEN_SAFETY_MEMO) > _OPEN_SAFETY_MEMO_LIMIT:
            _OPEN_SAFETY_MEMO.popitem(last=False)
    return True


def take_over_gate_verdict(path: Path, receipts: Any) -> bool:
    """:func:`remember_open_safety_from_save` for the file a ``doc.save`` in a
    ``collect_save_receipts()`` block just wrote at *path* (its last receipt)."""

    if not receipts:
        return False
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    return remember_open_safety_from_save(data, getattr(receipts[-1], "editor_open_safety", None))


def _open_safety_payload(
    package_payload: Dict[str, Any],
    document_payload: Dict[str, Any],
    reopen_payload: Dict[str, Any],
) -> Dict[str, Any]:
    ok = bool(package_payload["ok"] and document_payload["ok"] and reopen_payload["ok"])
    failures: List[str] = []
    if not package_payload["ok"]:
        failures.append("package validation failed")
    if not document_payload["ok"]:
        failures.append("document validation failed")
    if not reopen_payload["ok"]:
        failures.append("reopen failed")

    return {
        "ok": ok,
        "summary": "open-safety verification passed" if ok else "; ".join(failures),
        "validatePackage": package_payload,
        "validateDocument": document_payload,
        "reopen": reopen_payload,
    }


def build_hwpx_verification_report(
    source: HwpxVerificationSource,
    pre_save_snapshot: Dict[str, Any] | None = None,
    *,
    file_path: Path | None = None,
) -> Dict[str, Any]:
    view = _hwpx_view(source)
    snapshot = _collect_hwpx_snapshot(view)
    open_safety = build_hwpx_open_safety_report(view)
    displayed_path = file_path or (source if isinstance(source, Path) else None)
    file_size = len(source) if isinstance(source, bytes) else source.stat().st_size
    totals = snapshot["totals"]
    missing_files = snapshot["missing_files"]
    warnings: List[str] = []
    if missing_files:
        warnings.append(f"missing required files: {', '.join(missing_files)}")
    if totals["placeholders"]:
        warnings.append("placeholder-like tokens remain in saved document")
    if totals["suspiciousPatterns"]:
        warnings.append("suspicious XML/text patterns detected in saved document")

    diff_summary = {
        "xmlLength": 0,
        "hpTabs": 0,
        "paragraphs": 0,
        "tables": 0,
    }
    if pre_save_snapshot is not None:
        before = pre_save_snapshot["totals"]
        diff_summary = {
            "xmlLength": totals["xmlLength"] - before["xmlLength"],
            "hpTabs": totals["hpTabs"] - before["hpTabs"],
            "paragraphs": totals["paragraphs"] - before["paragraphs"],
            "tables": totals["tables"] - before["tables"],
        }

    # ``ok`` is "no check failed": the file opens safely and has its required parts. Placeholder-like
    # tokens and suspicious text patterns are the document's content (a form may hold them before and
    # after any edit): they are warnings, not a failed save (#244).
    ok = bool(open_safety["ok"] and not missing_files)
    summary = "verification passed"
    if not ok:
        failed = [w for w in warnings if w.startswith("missing required files")]
        summary = "; ".join(failed) if failed else "open-safety verification failed"
    elif warnings:
        summary = "verification passed with warnings: " + "; ".join(warnings)

    return {
        "ok": ok,
        "status": "verified" if ok else "failed",
        "summary": summary,
        "filePath": str(displayed_path) if displayed_path is not None else "<memory>",
        "fileSizeBytes": file_size,
        "requiredFilesChecked": list(_REQUIRED_HWPX_FILES),
        "missingFiles": missing_files,
        "openSafety": open_safety,
        "sectionReports": snapshot["section_reports"],
        "totals": {
            "sections": totals["sections"],
            "xmlLength": totals["xmlLength"],
            "hpTabs": totals["hpTabs"],
            "paragraphs": totals["paragraphs"],
            "tables": totals["tables"],
            "placeholders": totals["placeholders"],
            "suspiciousPatterns": totals["suspiciousPatterns"],
        },
        "diffSummary": diff_summary,
        "warnings": warnings,
    }


_MAX_SNAPSHOT_MEMBER_BYTES = 64 * 1024 * 1024
_MAX_SNAPSHOT_TOTAL_BYTES = 256 * 1024 * 1024


def _read_zip_member_bounded(archive: zipfile.ZipFile, name: str, *, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    with archive.open(name, "r") as handle:
        while True:
            block = handle.read(65536)
            if not block:
                break
            total += len(block)
            if total > max_bytes:
                raise ValueError(f"HWPX member {name!r} exceeds inspection size limit")
            chunks.append(block)
    return b"".join(chunks)


def _collect_hwpx_snapshot(source: HwpxVerificationSource) -> Dict[str, Any]:
    missing_files: List[str] = []
    section_reports: List[Dict[str, Any]] = []
    totals = {
        "sections": 0,
        "xmlLength": 0,
        "hpTabs": 0,
        "paragraphs": 0,
        "tables": 0,
        "placeholders": 0,
        "suspiciousPatterns": 0,
    }

    source = _hwpx_view(source)
    archive_source = BytesIO(source) if isinstance(source, bytes) else source
    with zipfile.ZipFile(archive_source) as archive:
        names = set(archive.namelist())
        for required in _REQUIRED_HWPX_FILES:
            if required not in names:
                missing_files.append(required)

        section_names = sorted(name for name in names if _SECTION_XML_RE.match(name))
        totals["sections"] = len(section_names)
        cumulative_bytes = 0
        for section_name in section_names:
            remaining = _MAX_SNAPSHOT_TOTAL_BYTES - cumulative_bytes
            member_limit = min(_MAX_SNAPSHOT_MEMBER_BYTES, remaining)
            raw_xml = _read_zip_member_bounded(archive, section_name, max_bytes=member_limit)
            cumulative_bytes += len(raw_xml)
            xml_text = raw_xml.decode("utf-8", errors="replace")
            section_index = int(section_name.removeprefix("Contents/section").removesuffix(".xml"))
            placeholder_examples: List[str] = []
            placeholder_count = 0
            for pattern in _PLACEHOLDER_PATTERNS:
                for match in pattern.findall(xml_text):
                    placeholder_count += 1
                    if match not in placeholder_examples and len(placeholder_examples) < 5:
                        placeholder_examples.append(match)

            suspicious_patterns: List[str] = []
            if _UNESCAPED_AMP_RE.search(xml_text):
                suspicious_patterns.append("unescaped_ampersand")
            if _EMPTY_HP_T_RE.search(xml_text):
                suspicious_patterns.append("empty_hp_t")
            if _NESTED_OPENING_TAG_RE.search(xml_text):
                suspicious_patterns.append("nested_opening_tag_in_text")
            if ">>" in xml_text or "<<" in xml_text:
                suspicious_patterns.append("double_angle_marker")

            paragraph_count = xml_text.count("<hp:p")
            table_count = xml_text.count("<hp:tbl")
            hp_tab_count = xml_text.count("<hp:tab")
            xml_length = len(xml_text)

            totals["xmlLength"] += xml_length
            totals["hpTabs"] += hp_tab_count
            totals["paragraphs"] += paragraph_count
            totals["tables"] += table_count
            totals["placeholders"] += placeholder_count
            totals["suspiciousPatterns"] += len(suspicious_patterns)

            section_reports.append(
                {
                    "section": section_index,
                    "xmlDeclaration": xml_text.startswith("<?xml"),
                    "truncatedXml": bool(re.search(r"<[^>]*$", xml_text)),
                    "brokenTagPattern": bool(re.search(r"<[^>]*<", xml_text)),
                    "xmlLength": xml_length,
                    "hpTabs": hp_tab_count,
                    "paragraphs": paragraph_count,
                    "tables": table_count,
                    "placeholderCount": placeholder_count,
                    "placeholderExamples": placeholder_examples,
                    "suspiciousPatternCount": len(suspicious_patterns),
                    "suspiciousPatterns": suspicious_patterns,
                }
            )

    return {
        "missing_files": missing_files,
        "section_reports": section_reports,
        "totals": totals,
    }
