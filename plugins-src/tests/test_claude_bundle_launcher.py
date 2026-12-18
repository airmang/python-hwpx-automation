# SPDX-License-Identifier: Apache-2.0
"""The Claude bundle's launcher runs the newest engines of the bundle's major lines.

The bundle used to start ``uv run --frozen`` on exact pins, so an install kept
the engines of the day it was made: Claude Code does not auto-update
third-party marketplaces by default and the Antigravity CLI has no update
command. These tests pin what replaces it: the window comes from the bundle's
own pins, a start carries no refresh flags (it must work without a network and
must not cost an index round trip), and the refresh job is detached and runs
at most once per interval.
"""
from __future__ import annotations

import importlib.util
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "packaging" / "templates" / "hwpx_launch.py"
RUNTIME = ROOT / "packaging" / "templates" / "claude-runtime" / "pyproject.toml"


def _load():
    spec = importlib.util.spec_from_file_location("hwpx_launch", TEMPLATE)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


launcher = _load()


def _bundle(tmp_path: Path, automation: str = "8.1.0", core: str = "7.1.0") -> Path:
    root = tmp_path / "hwpx-plugin"
    (root / "server").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "server" / "pyproject.toml").write_text(
        "[project]\n"
        'name = "hwpx-plugin-claude-runtime"\n'
        'requires-python = "==3.12.*"\n'
        "dependencies = [\n"
        f'    "python-hwpx-automation[mcp,preview]=={automation}",\n'
        f'    "python-hwpx[preview]=={core}",\n'
        "]\n"
        "[dependency-groups]\n"
        f'render = ["python-hwpx-automation[oracle]=={automation}"]\n',
        encoding="utf-8",
    )
    (root / "scripts" / "hwpx_launch.py").write_bytes(TEMPLATE.read_bytes())
    return root


def test_reads_the_real_runtime_pins() -> None:
    pins, python = launcher.read_pins(RUNTIME)
    assert set(pins) == {"python-hwpx-automation", "python-hwpx"}
    assert pins["python-hwpx-automation"][0] == "mcp,preview"  # the render group's oracle pin is not a default
    assert python == "3.12"


def test_start_runs_the_window_without_refresh_flags(tmp_path: Path) -> None:
    root = _bundle(tmp_path)
    start, refresh, stamp = launcher.plan(root, {"CLAUDE_PLUGIN_DATA": str(tmp_path / "data")}, now=1000.0)
    assert start == [
        "uv", "tool", "run", "--python", "3.12",
        "--with", "python-hwpx[preview]>=7.1.0,<8",
        "--from", "python-hwpx-automation[mcp,preview]>=8.1.0,<9",
        "hwpx-automation-mcp",
    ]
    assert not [arg for arg in start if arg.startswith("--refresh")]
    assert refresh is not None and refresh.count("--refresh-package") == 2
    assert stamp is not None and stamp.parent == tmp_path / "data"


def test_refresh_runs_once_per_interval(tmp_path: Path) -> None:
    root = _bundle(tmp_path)
    env = {"CLAUDE_PLUGIN_DATA": str(tmp_path / "data")}
    _, refresh, stamp = launcher.plan(root, env, now=1000.0)
    assert refresh is not None and stamp is not None
    stamp.parent.mkdir(parents=True)
    stamp.touch()
    touched = stamp.stat().st_mtime
    assert launcher.plan(root, env, now=touched + 3600)[1] is None
    assert launcher.plan(root, env, now=touched + 24 * 3600)[1] is not None
    assert launcher.plan(root, {**env, "HWPX_STACK_UPDATE_INTERVAL_HOURS": "1"}, now=touched + 3600)[1] is not None
    assert launcher.plan(root, {**env, "HWPX_STACK_AUTO_UPDATE": "0"}, now=touched + 10**9)[1] is None


def test_verified_channel_runs_the_locked_pair_and_never_refreshes(tmp_path: Path) -> None:
    root = _bundle(tmp_path)
    start, refresh, stamp = launcher.plan(root, {"HWPX_STACK_CHANNEL": "verified"}, now=0.0)
    assert start == ["uv", "run", "--frozen", "--project", str(root / "server"), "hwpx-automation-mcp"]
    assert refresh is None and stamp is None
    with pytest.raises(launcher.LauncherError):
        launcher.plan(root, {"HWPX_STACK_CHANNEL": "nightly"}, now=0.0)


def test_package_overrides_replace_the_requests(tmp_path: Path) -> None:
    root = _bundle(tmp_path)
    env = {"HWPX_AUTOMATION_PACKAGE": "/w/automation.whl", "HWPX_PYTHON_HWPX_PACKAGE": "/w/core.whl"}
    start, _, _ = launcher.plan(root, {**env, "HWPX_STACK_AUTO_UPDATE": "0"}, now=0.0)
    assert start[start.index("--from") + 1] == "/w/automation.whl"
    assert start[start.index("--with") + 1] == "/w/core.whl"


def test_missing_pins_are_an_error_not_an_unbounded_install(tmp_path: Path) -> None:
    root = _bundle(tmp_path)
    (root / "server" / "pyproject.toml").write_text('[project]\ndependencies = [\n    "python-hwpx>=7",\n]\n', encoding="utf-8")
    with pytest.raises(launcher.LauncherError):
        launcher.plan(root, {}, now=0.0)


@pytest.mark.skipif(os.name == "nt", reason="the fake uv is a POSIX script")
def test_start_execs_uv_with_the_host_arguments_and_spawns_one_refresh(tmp_path: Path) -> None:
    root = _bundle(tmp_path)
    calls = tmp_path / "calls.txt"
    fake = tmp_path / "bin" / "uv"
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n', encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    env = {
        **os.environ,
        "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}",
        "CLAUDE_PLUGIN_DATA": str(tmp_path / "data"),
    }
    command = [sys.executable, str(root / "scripts" / "hwpx_launch.py"), "--workspace-root", "/w"]
    for _ in range(2):
        subprocess.run(command, env=env, check=True, timeout=60)
    deadline = 50
    while deadline and len(calls.read_text(encoding="utf-8").splitlines()) < 3:
        deadline -= 1
        subprocess.run(["sleep", "0.1"], check=True)
    lines = calls.read_text(encoding="utf-8").splitlines()
    starts = [line for line in lines if line.endswith("hwpx-automation-mcp --workspace-root /w")]
    refreshes = [line for line in lines if "--refresh-package" in line]
    assert len(starts) == 2 and not [line for line in starts if "--refresh" in line]
    assert len(refreshes) == 1 and refreshes[0].endswith("hwpx-automation-mcp --help")
