# SPDX-License-Identifier: Apache-2.0
"""Guarded entry point for the optional MCP adapter."""

from __future__ import annotations

import contextlib
import importlib
import json
import os
import re
import sys
import threading
import time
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


# --- 새 버전 안내 -------------------------------------------------------------
#
# 이미 깔린 서버는 스스로 올라가지 않는다. 그래서 서버를 띄울 때 설치된
# python-hwpx-automation이 PyPI 최신보다 뒤처졌는지 보고, 뒤처졌으면 표준 오류에 한 줄
# 쓰고 mcp_server_health의 stackUpdate.updateAvailable에도 싣는다(에이전트는 표준 오류를
# 보지 못한다). python-hwpx의 hwpx._update_check와 같은 규칙, 같은 캐시 파일을 쓴다
# (배포판마다 한 칸: {"<배포판>": {"checked_at": 초, "latest": "X.Y.Z"}}). 서버 시작을
# 막지 않고(데몬 스레드), PyPI 공개 JSON을 하루에 한 번만 읽으며, 실패해도 조용하다.
# HWPX_NO_UPDATE_CHECK=1로 끄고, CI와 플러그인 런처가 관리하는 런타임
# (HWPX_STACK_UPDATE_STATE: 런처가 직접 올린다)에서는 스스로 꺼진다.

_UPDATE_DISTRIBUTION = "python-hwpx-automation"
_UPDATE_DISABLE_ENV = "HWPX_NO_UPDATE_CHECK"
_UPDATE_CACHE_DIR_ENV = "HWPX_UPDATE_CHECK_CACHE_DIR"
_UPDATE_INTERVAL_SECONDS = 24 * 60 * 60
_UPDATE_FETCH_TIMEOUT_SECONDS = 2.0
_UPDATE_RELEASE = re.compile(r"\d+(?:\.\d+)*")
UPGRADE_HINT = (
    'uvx 설정은 "python-hwpx-automation[mcp]@latest"로 바꾸고, '
    'pip는 pip install -U "python-hwpx-automation[mcp]", '
    "uv tool은 uv tool upgrade python-hwpx-automation"
)


def _release(version: object) -> tuple[int, ...] | None:
    """``8.3.1`` -> ``(8, 3, 1)``. 시험판·개발판·로컬 버전은 ``None`` (비교하지 않는다)."""

    if not isinstance(version, str) or not _UPDATE_RELEASE.fullmatch(version.strip()):
        return None
    return tuple(int(part) for part in version.strip().split("."))


def _update_check_disabled() -> bool:
    if os.environ.get(_UPDATE_DISABLE_ENV, "").strip().casefold() in {"1", "true", "yes", "on"}:
        return True
    return bool(os.environ.get("CI", "").strip() or os.environ.get("HWPX_STACK_UPDATE_STATE"))


def _update_cache_path() -> str:
    override = os.environ.get(_UPDATE_CACHE_DIR_ENV, "").strip()
    if override:
        base = override
    elif os.name == "nt":
        root = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        base = os.path.join(root, "python-hwpx")
    else:
        root = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
        base = os.path.join(root, "python-hwpx")
    return os.path.join(base, "update-check.json")


def _read_update_cache(path: str) -> dict[str, dict[str, object]]:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: value for key, value in data.items() if isinstance(value, dict)}


def _write_update_entry(path: str, entry: dict[str, object]) -> None:
    data = _read_update_cache(path)
    data[_UPDATE_DISTRIBUTION] = entry
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = f"{path}.{os.getpid()}.tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(temporary, path)


def _fetch_latest_release() -> str | None:
    from urllib.request import Request, urlopen

    request = Request(
        f"https://pypi.org/pypi/{_UPDATE_DISTRIBUTION}/json",
        headers={"Accept": "application/json", "User-Agent": "python-hwpx-update-check"},
    )
    with urlopen(request, timeout=_UPDATE_FETCH_TIMEOUT_SECONDS) as response:
        version = json.load(response)["info"]["version"]
    return version if _release(version) is not None else None


def _installed_release() -> str | None:
    from importlib.metadata import PackageNotFoundError, version

    try:
        installed = version(_UPDATE_DISTRIBUTION)
    except PackageNotFoundError:
        return None
    return installed if _release(installed) is not None else None


def update_available() -> dict[str, str] | None:
    """캐시만 보고, 설치된 것보다 새 릴리스가 알려져 있으면 알린다. PyPI에 묻지 않는다."""

    try:
        if _update_check_disabled():
            return None
        installed = _installed_release()
        current = _release(installed)
        entry = _read_update_cache(_update_cache_path()).get(_UPDATE_DISTRIBUTION, {})
        latest = _release(entry.get("latest"))
        if installed is None or current is None or latest is None or latest <= current:
            return None
        return {"installed": installed, "latest": str(entry["latest"]), "upgrade": UPGRADE_HINT}
    except Exception:  # noqa: BLE001 - 버전 확인은 서버를 깨지 않는다
        return None


def _check_for_update() -> None:
    try:
        news = update_available()
        if news is not None:
            print(
                f"[{_UPDATE_DISTRIBUTION}] 새 버전이 있습니다: {news['latest']} "
                f"(설치된 버전 {news['installed']}). 올리기: {UPGRADE_HINT} | "
                f"이 안내 끄기: {_UPDATE_DISABLE_ENV}=1",
                file=sys.stderr,
                flush=True,
            )
        if _installed_release() is None:
            return
        path = _update_cache_path()
        previous = _read_update_cache(path).get(_UPDATE_DISTRIBUTION, {})
        checked_at = previous.get("checked_at")
        if isinstance(checked_at, (int, float)) and 0 <= time.time() - checked_at < _UPDATE_INTERVAL_SECONDS:
            return
        entry: dict[str, object] = {"checked_at": time.time()}
        if isinstance(previous.get("latest"), str):
            entry["latest"] = previous["latest"]
        # 시도 시각을 먼저 적는다. 실패해도 하루에 한 번만 시도한다.
        _write_update_entry(path, entry)
        latest = _fetch_latest_release()
        if latest is not None:
            entry["latest"] = latest
            _write_update_entry(path, entry)
    except Exception:  # noqa: BLE001 - 버전 확인은 서버를 깨지 않는다
        return


def start_update_check() -> threading.Thread | None:
    """서버 시작을 기다리게 하지 않고 뒤에서 새 버전을 확인한다. 꺼져 있으면 ``None``."""

    if _update_check_disabled():
        return None
    worker = threading.Thread(target=_check_for_update, name="hwpx-automation-update-check", daemon=True)
    worker.start()
    return worker


def main(argv: Sequence[str] | None = None) -> None:
    """Start the MCP adapter or fail with an actionable extra-install hint."""

    with contextlib.suppress(Exception):  # never the reason the server does not start
        _reach_long_import_folders()
    with contextlib.suppress(Exception):
        start_update_check()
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
