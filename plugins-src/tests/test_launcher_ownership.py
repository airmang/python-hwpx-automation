# SPDX-License-Identifier: Apache-2.0
"""Who owns a launcher lock or build folder, tried as a class through the real launcher.

One rule decides for every lock (the install lock and the refresh lock) and every build folder: the owner
holds while a process with the recorded pid runs *and* started at the recorded time. So a waiter keeps
waiting while the owner lives, however long the install takes; an owner that stopped -- or whose pid the
system gave to another process -- is reclaimed at once; and a process leaves nothing behind on any exit,
while a build folder left by a killed process is removed by the next start.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "packaging" / "templates" / "hwpx-automation-mcp"
HARNESS_BIN = ROOT / "tests" / "launcher_harness" / "bin"
IDENTITY = json.loads((ROOT / "packaging" / "product-identity.json").read_text(encoding="utf-8"))
CORE = IDENTITY["components"]["core"]["currentVersion"]
AUTOMATION = IDENTITY["components"]["automation"]["currentVersion"]
CORE_NEXT = ".".join([*CORE.split(".")[:2], str(int(CORE.split(".")[2]) + 1)])
INDEX_V1 = {"python-hwpx": [CORE], "python-hwpx-automation": [AUTOMATION]}
INDEX_V2 = {"python-hwpx": [CORE, CORE_NEXT], "python-hwpx-automation": [AUTOMATION]}
#: A wait well short of the 2 minutes the launcher used to give up after.
QUICK = 20


def _env(tmp_path: Path, index: dict | None = None, **extra: str) -> dict[str, str]:
    env = {
        "PATH": f"{HARNESS_BIN}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "FAKE_UV_INDEX": json.dumps(index or INDEX_V1),
        "HWPX_AUTOMATION_DISABLE_LOCAL_EDITABLE": "1",
        "HWPX_AUTOMATION_RUNTIME_ROOT": str(tmp_path / "runtime"),
        "HWPX_STACK_UPDATE_INTERVAL_HOURS": "24",
    }
    env.update(extra)
    return env


def _start(env: dict[str, str], *args: str) -> subprocess.Popen[str]:
    # A session of its own, so a kill reaches the launcher and every child it started.
    return subprocess.Popen(
        ["bash", str(TEMPLATE), *args], env=env, cwd=env["HOME"], text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
    )


def _launch(env: dict[str, str], *args: str, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(TEMPLATE), *args], env=env, cwd=env["HOME"], capture_output=True, text=True, timeout=timeout)


def _started(pid: int) -> str:
    out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    return out.stdout.strip()


def _env_dir(tmp_path: Path) -> Path:
    (env_dir,) = [p for p in (tmp_path / "runtime" / "envs").iterdir() if p.is_dir()]
    return env_dir


def _generations(tmp_path: Path) -> list[str]:
    return sorted(p.name for p in _env_dir(tmp_path).glob("gen-*") if p.is_dir())


def _leftovers(tmp_path: Path) -> list[str]:
    runtime = tmp_path / "runtime"
    return sorted(str(p.relative_to(runtime)) for p in [*runtime.glob(".build-*"), *runtime.glob("install.lock*"),
                                                        *runtime.glob("envs/*/refresh.lock*")])


@pytest.fixture()
def live() -> Iterator[int]:
    """A process that runs for the whole test."""

    process = subprocess.Popen(["sleep", "300"])
    yield process.pid
    process.kill()
    process.wait()


def _dead_pid() -> int:
    process = subprocess.Popen(["true"])
    process.wait()
    return process.pid


def _owned_by(folder: Path, owner: str, live_pid: int) -> None:
    """Gives *folder* one of the owner states a lock or build record can be found in."""

    folder.mkdir(parents=True, exist_ok=True)
    if owner == "running":
        (folder / "started").write_text(_started(live_pid) + "\n")
        (folder / "pid").write_text(f"{live_pid}\n")
    elif owner == "pid-reused":  # the pid runs, but it is another process than the one that wrote the record
        (folder / "started").write_text("Thu Jan  1 00:00:00 1970\n")
        (folder / "pid").write_text(f"{live_pid}\n")
    elif owner == "stopped":
        (folder / "started").write_text("Thu Jan  1 00:00:00 1970\n")
        (folder / "pid").write_text(f"{_dead_pid()}\n")
    elif owner == "older-launcher-running":
        (folder / "pid").write_text(f"{live_pid}\n")
    elif owner == "older-launcher-stopped":
        (folder / "pid").write_text(f"{_dead_pid()}\n")
    elif owner == "being-written":
        pass
    elif owner == "never-written":  # created, and its owner died before writing a record
        old = time.time() - 600
        os.utime(folder, (old, old))
    else:  # pragma: no cover
        raise AssertionError(owner)


HELD = ("running", "older-launcher-running", "being-written")
ABANDONED = ("pid-reused", "stopped", "older-launcher-stopped", "never-written")


# --------------------------------------------------------------------------- #
# The install lock
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("owner", ABANDONED)
def test_an_abandoned_install_lock_is_taken_at_once(owner: str, tmp_path: Path, live: int) -> None:
    _owned_by(tmp_path / "runtime" / "install.lock", owner, live)
    result = _launch(_env(tmp_path), "--help", timeout=QUICK)
    assert result.returncode == 0, result.stderr
    assert _generations(tmp_path) == [f"gen-{CORE}-{AUTOMATION}"]
    assert _leftovers(tmp_path) == []


@pytest.mark.parametrize("owner", HELD)
def test_a_held_install_lock_is_waited_for_and_never_taken(owner: str, tmp_path: Path, live: int) -> None:
    lock = tmp_path / "runtime" / "install.lock"
    _owned_by(lock, owner, live)
    record = sorted((p.name, p.read_text()) for p in lock.iterdir())
    process = _start(_env(tmp_path), "--help")
    time.sleep(3)
    assert process.poll() is None, process.communicate()
    assert sorted((p.name, p.read_text()) for p in lock.iterdir()) == record  # still the owner's
    for item in lock.iterdir():
        item.unlink()
    lock.rmdir()  # the owner finishes
    out, err = process.communicate(timeout=QUICK)
    assert process.returncode == 0, err
    assert _leftovers(tmp_path) == []


# --------------------------------------------------------------------------- #
# The refresh lock
# --------------------------------------------------------------------------- #


def _installed(tmp_path: Path) -> dict[str, str]:
    env = _env(tmp_path)
    assert _launch(env, "--help").returncode == 0
    return env


def _refresh(env: dict[str, str], index: dict) -> subprocess.CompletedProcess[str]:
    return _launch({**env, "FAKE_UV_INDEX": json.dumps(index), "HWPX_STACK_REFRESH_JOB": "1"}, timeout=QUICK * 3)


@pytest.mark.parametrize("owner", ABANDONED)
def test_an_abandoned_refresh_lock_is_taken(owner: str, tmp_path: Path, live: int) -> None:
    env = _installed(tmp_path)
    _owned_by(_env_dir(tmp_path) / "refresh.lock", owner, live)
    assert _refresh(env, INDEX_V2).returncode == 0
    assert _generations(tmp_path) == [f"gen-{CORE}-{AUTOMATION}", f"gen-{CORE_NEXT}-{AUTOMATION}"]
    assert _leftovers(tmp_path) == []


@pytest.mark.parametrize("owner", HELD)
def test_a_held_refresh_lock_is_left_to_its_owner(owner: str, tmp_path: Path, live: int) -> None:
    env = _installed(tmp_path)
    lock = _env_dir(tmp_path) / "refresh.lock"
    _owned_by(lock, owner, live)
    assert _refresh(env, INDEX_V2).returncode == 0
    assert _generations(tmp_path) == [f"gen-{CORE}-{AUTOMATION}"]
    assert lock.is_dir()


# --------------------------------------------------------------------------- #
# Build folders: every exit path, and what a killed process left
# --------------------------------------------------------------------------- #


def _wait_for_build(tmp_path: Path, process: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + QUICK
    while not [p for p in (tmp_path / "runtime").glob(".build-*") if not p.name.endswith(".owner")]:
        assert process.poll() is None and time.monotonic() < deadline, process.communicate()
        time.sleep(0.05)


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT])
@pytest.mark.parametrize("job", ["install", "refresh"])
def test_a_stopped_build_leaves_nothing(job: str, sig: signal.Signals, tmp_path: Path) -> None:
    if job == "install":
        env = _env(tmp_path, FAKE_UV_SLEEP="3")
        process = _start(env, "--help")
    else:
        env = _installed(tmp_path)
        process = _start({**env, "FAKE_UV_INDEX": json.dumps(INDEX_V2), "FAKE_UV_SLEEP": "3", "HWPX_STACK_REFRESH_JOB": "1"})
    _wait_for_build(tmp_path, process)
    process.send_signal(sig)
    process.communicate(timeout=QUICK)
    assert process.returncode == {signal.SIGTERM: 143, signal.SIGINT: 130}[sig]  # stops, never runs on unlocked
    assert _leftovers(tmp_path) == []


@pytest.mark.parametrize("job", ["install", "refresh"])
def test_the_next_start_removes_what_a_killed_build_left(job: str, tmp_path: Path) -> None:
    if job == "install":
        env = _env(tmp_path, FAKE_UV_SLEEP="3")
        process = _start(env, "--help")
    else:
        env = _installed(tmp_path)
        process = _start({**env, "FAKE_UV_INDEX": json.dumps(INDEX_V2), "FAKE_UV_SLEEP": "3", "HWPX_STACK_REFRESH_JOB": "1"})
    _wait_for_build(tmp_path, process)
    os.killpg(process.pid, signal.SIGKILL)
    process.communicate(timeout=QUICK)
    assert _leftovers(tmp_path)  # a kill runs no trap
    result = _launch(_env(tmp_path), "--help", timeout=QUICK)
    assert result.returncode == 0, result.stderr
    assert _leftovers(tmp_path) == []


@pytest.mark.parametrize("owner", ABANDONED[:3])
def test_build_folders_of_stopped_builders_go_and_running_ones_stay(owner: str, tmp_path: Path, live: int) -> None:
    env = _installed(tmp_path)
    runtime = tmp_path / "runtime"
    gone = runtime / ".build-abc-1"
    gone.mkdir()
    _owned_by(runtime / ".build-abc-1.owner", owner, live)
    kept = runtime / ".build-abc-2"
    kept.mkdir()
    _owned_by(runtime / ".build-abc-2.owner", "running", live)
    legacy_kept = runtime / f".build-abc-{live}"  # an older launcher's build, its builder still running
    legacy_kept.mkdir()
    legacy_gone = runtime / f".build-abc-{_dead_pid()}"
    legacy_gone.mkdir()
    assert _launch(env, "--help", timeout=QUICK).returncode == 0
    assert not gone.exists() and not (runtime / ".build-abc-1.owner").exists()
    assert kept.is_dir() and legacy_kept.is_dir()
    assert not legacy_gone.exists()


# --------------------------------------------------------------------------- #
# The refresh interval is decimal
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("hours", ["08", "09", "010"])
def test_an_interval_with_a_leading_zero_is_decimal(hours: str, tmp_path: Path) -> None:
    env = _installed(tmp_path)
    result = _launch({**env, "HWPX_STACK_UPDATE_INTERVAL_HOURS": hours}, "--help", timeout=QUICK)
    assert result.returncode == 0, result.stderr
    assert "value too great" not in result.stderr
