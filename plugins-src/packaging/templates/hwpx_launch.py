# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Start the HWPX MCP server on the newest engines of the bundle's major lines.

A plugin bundle that pins exact engine versions stays on the day it was
installed: Claude Code does not auto-update third-party marketplaces by
default and the Antigravity CLI has no update command, so the pins in
``server/uv.lock`` used to decide which python-hwpx a user ran for months.
This launcher takes the engines out of the bundle's update cycle. It runs on
every operating system the hosts support (the Codex bundle's bash launcher
does the same job where bash is certain to exist).

``server/pyproject.toml`` pins the pair this bundle was verified with. From
those pins the launcher derives the install window, ``>= verified, < next
major``, and starts ``hwpx-automation-mcp`` with ``uv tool run`` inside it.

* Starting never waits on the package index once the engines are cached:
  without refresh flags uv reuses what it resolved last time.
* At most once per ``HWPX_STACK_UPDATE_INTERVAL_HOURS`` (default 24) a
  detached job asks the index for a newer pair and warms uv's cache with it.
  The next start then runs that pair. A failed or offline refresh changes
  nothing.
* ``HWPX_STACK_CHANNEL=verified`` runs the locked pair instead
  (``uv run --frozen --project server``) and never refreshes.
  ``HWPX_STACK_AUTO_UPDATE=0`` keeps the window but stops the refresh job.
* ``HWPX_AUTOMATION_PACKAGE`` / ``HWPX_PYTHON_HWPX_PACKAGE`` replace the two
  requests (for example a local wheel).
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import time
from pathlib import Path

CONSOLE = "hwpx-automation-mcp"
AUTOMATION = "python-hwpx-automation"
CORE = "python-hwpx"
_PIN = re.compile(
    r'^\s*"(?P<dist>python-hwpx(?:-automation)?)\[(?P<extras>[^\]]*)\]==(?P<version>\d+\.\d+\.\d+)",?\s*$'
)
_PYTHON = re.compile(r'^\s*requires-python\s*=\s*"==(?P<version>\d+\.\d+)\.\*"\s*$')


class LauncherError(RuntimeError):
    pass


def read_pins(pyproject: Path) -> tuple[dict[str, tuple[str, str]], str | None]:
    """``{distribution: (extras, version)}`` from the default dependencies, and the Python line."""

    pins: dict[str, tuple[str, str]] = {}
    python: str | None = None
    in_dependencies = False
    for line in pyproject.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        found_python = _PYTHON.match(line)
        if found_python:
            python = found_python["version"]
        if stripped.startswith("dependencies") and stripped.endswith("["):
            in_dependencies = True
            continue
        if in_dependencies:
            if stripped.startswith("]"):
                break
            found = _PIN.match(line)
            if found:
                pins[found["dist"]] = (found["extras"], found["version"])
    if set(pins) != {AUTOMATION, CORE}:
        raise LauncherError(f"{pyproject} does not pin {AUTOMATION} and {CORE}")
    return pins, python


def window(dist: str, extras: str, version: str) -> str:
    """``<dist>[<extras>]>=<verified>,<<next major>``: the verified version up to the next major."""

    return f"{dist}[{extras}]>={version},<{int(version.split('.')[0]) + 1}"


def state_dir(env: dict[str, str]) -> Path:
    override = env.get("CLAUDE_PLUGIN_DATA") or env.get("PLUGIN_DATA")
    if override:
        return Path(override)
    if os.name == "nt":
        root = env.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        root = env.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(root) / "hwpx-plugin"


def interval_seconds(env: dict[str, str]) -> int:
    raw = env.get("HWPX_STACK_UPDATE_INTERVAL_HOURS", "24")
    return (int(raw) if raw.isdigit() else 24) * 3600


def refresh_due(stamp: Path, interval: int, now: float) -> bool:
    try:
        return now - stamp.stat().st_mtime >= interval
    except OSError:
        return True


def tool_run(automation: str, core: str, python: str | None, *, refresh: bool) -> list[str]:
    command = ["uv", "tool", "run"]
    if refresh:
        # Only the detached job carries these: on a start they would cost an index
        # round trip every time and fail a start that has no network.
        command += ["--refresh-package", AUTOMATION, "--refresh-package", CORE]
    if python:
        command += ["--python", python]
    return [*command, "--with", core, "--from", automation, CONSOLE]


def spawn_refresh(command: list[str], log: Path) -> None:
    """Start the refresh job detached from the host's stdio pipes."""

    options: dict[str, object] = {}
    if os.name == "nt":
        options["creationflags"] = (
            subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        )
    else:
        options["start_new_session"] = True
    with open(log, "wb") as handle:
        subprocess.Popen(  # noqa: S603 - fixed uv command built above
            [*command, "--help"],
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=handle,
            close_fds=True,
            **options,
        )


def plan(plugin_root: Path, env: dict[str, str], now: float) -> tuple[list[str], list[str] | None, Path | None]:
    """The start command, the refresh command when one is due, and its stamp file."""

    server = plugin_root / "server"
    channel = env.get("HWPX_STACK_CHANNEL", "floor")
    if channel == "verified":
        return ["uv", "run", "--frozen", "--project", str(server), CONSOLE], None, None
    if channel != "floor":
        raise LauncherError(f"HWPX_STACK_CHANNEL must be 'floor' or 'verified' (got {channel!r})")
    pins, python = read_pins(server / "pyproject.toml")
    automation = env.get("HWPX_AUTOMATION_PACKAGE") or window(AUTOMATION, *pins[AUTOMATION])
    core = env.get("HWPX_PYTHON_HWPX_PACKAGE") or window(CORE, *pins[CORE])
    start = tool_run(automation, core, python, refresh=False)
    if env.get("HWPX_STACK_AUTO_UPDATE", "1") != "1":
        return start, None, None
    key = hashlib.sha256(f"{automation}\n{core}\n{python}".encode()).hexdigest()[:16]
    stamp = state_dir(env) / f"refresh-{key}.stamp"
    if not refresh_due(stamp, interval_seconds(env), now):
        return start, None, None
    return start, tool_run(automation, core, python, refresh=True), stamp


def main(argv: list[str]) -> int:
    plugin_root = Path(__file__).resolve().parent.parent
    env = dict(os.environ)
    try:
        start, refresh, stamp = plan(plugin_root, env, time.time())
    except (LauncherError, OSError) as exc:
        print(f"hwpx-plugin launcher: {exc}", file=sys.stderr)
        return 64
    os.environ.setdefault("HWPX_PLUGIN_ROOT", str(plugin_root))
    if refresh is not None and stamp is not None:
        try:
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.touch()
            spawn_refresh(refresh, stamp.with_suffix(".log"))
        except OSError:
            pass  # a refresh that cannot start must not stop the server
    command = [*start, *argv]
    if os.name == "nt":
        # Windows has no exec that keeps the stdio pipes: run the server as a child.
        return subprocess.call(command)  # noqa: S603
    os.execvp(command[0], command)  # noqa: S606
    return 127  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
