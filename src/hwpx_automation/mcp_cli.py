# SPDX-License-Identifier: Apache-2.0
"""Guarded entry point for the optional MCP adapter."""

from __future__ import annotations

import contextlib
import importlib
import os
import sys
import traceback
from collections.abc import Sequence

_INSTALL_HINT = (
    'MCP support is optional. Install it with '
    '"python-hwpx-automation[mcp]" and retry.'
)

# Windows reads a file whose full path is longer than this only when long paths
# are turned on for the whole system (LongPathsEnabled), or when the path is
# written in its extended form, which starts with ``\\?\``.
_WINDOWS_PATH_LIMIT = 259
_EXTENDED = "\\\\?\\"
# An import folder shorter than this is not searched for files past the limit:
# no installed file sits this deep below it.
_LONG_FOLDER = _WINDOWS_PATH_LIMIT - 120


def _on_windows() -> bool:
    return os.name == "nt"


def _has_unreadable_file(folder: str) -> bool:
    """True when *folder* holds a file Windows refuses to read by its plain path.

    The folder is walked in its extended form, which has no length limit, up to
    the first file whose plain path is past the limit: that one file tells
    whether this system reads long paths.
    """

    for parent, _folders, files in os.walk(_EXTENDED + folder):
        plain = parent[len(_EXTENDED):]
        for name in files:
            path = os.path.join(plain, name)
            if len(path) > _WINDOWS_PATH_LIMIT:
                return not os.path.exists(path)
    return False


def _reach_long_import_folders() -> list[str]:
    """Let Python import from folders that hold files past the Windows path limit.

    A plugin host can install the server deep in the user's folders. Where
    Windows long paths are off, Python then fails on the first module or data
    file whose path is too long, before the server says anything (#266). Each
    such import folder is replaced by its extended form, which Windows reads at
    any length. Returns the folders replaced; always empty off Windows, where
    long paths are on, and where nothing is past the limit.
    """

    if not _on_windows():
        return []
    replaced: list[str] = []
    for index, entry in enumerate(sys.path):
        if not entry or entry.startswith("\\\\"):  # a network share, or extended already
            continue
        folder = os.path.abspath(entry)
        try:
            if len(folder) < _LONG_FOLDER or not os.path.isdir(folder) or not _has_unreadable_file(folder):
                continue
        except OSError:
            continue
        sys.path[index] = _EXTENDED + folder
        replaced.append(folder)
    if replaced:
        # This package was imported before the change, by its plain path.
        package = sys.modules.get(__package__ or "")
        if package is not None and hasattr(package, "__path__"):
            package.__path__ = [
                _EXTENDED + item if any(_inside(item, folder) for folder in replaced) else item
                for item in package.__path__
            ]
            # Its own data files (identity.json) are found through its loader, which
            # still names __init__.py by the plain path.
            loader = getattr(getattr(package, "__spec__", None), "loader", None)
            origin = getattr(loader, "path", None)
            if isinstance(origin, str) and any(_inside(origin, folder) for folder in replaced):
                with contextlib.suppress(Exception):
                    setattr(loader, "path", _EXTENDED + origin)
            # Its version was read then too, from a METADATA file that may be past the
            # limit: the package then holds no version and the server refuses to start.
            resolve = getattr(package, "_resolve_version", None)
            if resolve is not None:
                with contextlib.suppress(Exception):
                    setattr(package, "__version__", resolve() or getattr(package, "__version__", ""))
        importlib.invalidate_caches()
    return replaced


def _inside(path: str, folder: str) -> bool:
    return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(folder) + os.sep)


def _long_path_hint() -> str | None:
    """What to tell a Windows user whose install folder is too deep, or ``None``."""

    if not _on_windows():
        return None
    # The folder this package is installed in, next to what it depends on.
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    here = here.removeprefix(_EXTENDED)
    try:
        if len(here) < _LONG_FOLDER or not _has_unreadable_file(here):
            return None
    except OSError:
        return None
    return (
        f"The HWPX MCP server is installed in a folder whose path is {len(here)} characters long:\n"
        f"  {here}\n"
        f"Windows does not read a file whose full path is over {_WINDOWS_PATH_LIMIT} characters unless "
        "long paths are turned on, and some of the files installed there are past that.\n"
        "Install it under a shorter folder (for a Claude Code plugin, point CLAUDE_CONFIG_DIR at a "
        "short folder such as C:\\claude and install the plugin again), or turn on Windows long paths "
        "(LongPathsEnabled) and restart."
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Start the MCP adapter or fail with an actionable extra-install hint."""

    with contextlib.suppress(Exception):  # never the reason the server does not start
        _reach_long_import_folders()
    try:
        from .server import main as server_main
    except ModuleNotFoundError as exc:
        if exc.name == "mcp" or (exc.name or "").startswith("mcp."):
            print(_INSTALL_HINT, file=sys.stderr)
            raise SystemExit(2) from exc
        _exit_with_long_path_hint(exc)
        raise
    except (ImportError, OSError) as exc:
        _exit_with_long_path_hint(exc)
        raise
    server_main(list(argv) if argv is not None else None)


def _exit_with_long_path_hint(exc: BaseException) -> None:
    """Exit with the long-path explanation after the traceback, when it applies."""

    hint = _long_path_hint()
    if hint is None:
        return
    traceback.print_exception(type(exc), exc, exc.__traceback__)
    print("\n" + hint, file=sys.stderr)
    raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
