# SPDX-License-Identifier: Apache-2.0
"""The server says when the installed python-hwpx-automation is behind PyPI (mcp_cli)."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from hwpx_automation import mcp_cli

DIST = "python-hwpx-automation"


@pytest.fixture()
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HWPX_UPDATE_CHECK_CACHE_DIR", str(tmp_path))
    for name in ("HWPX_NO_UPDATE_CHECK", "CI", "HWPX_STACK_UPDATE_STATE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(mcp_cli, "_installed_release", lambda: "8.3.1")
    return tmp_path / "update-check.json"


def _write(cache: Path, latest: str | None, *, age: float = 0.0, extra: dict | None = None) -> None:
    entry: dict[str, object] = {"checked_at": time.time() - age}
    if latest is not None:
        entry["latest"] = latest
    cache.write_text(json.dumps({DIST: entry, **(extra or {})}), encoding="utf-8")


def _no_fetch() -> str:
    raise AssertionError("PyPI must not be asked")


def _run() -> None:
    worker = mcp_cli.start_update_check()
    assert worker is not None
    worker.join(5)
    assert not worker.is_alive()


def test_one_stderr_line_when_behind(cache, monkeypatch, capsys):
    monkeypatch.setattr(mcp_cli, "_fetch_latest_release", _no_fetch)
    _write(cache, "8.4.0")
    _run()
    err = capsys.readouterr().err
    assert err.count("\n") == 1
    assert "8.4.0" in err and "8.3.1" in err
    assert "python-hwpx-automation[mcp]@latest" in err
    assert "HWPX_NO_UPDATE_CHECK=1" in err
    assert mcp_cli.update_available() == {
        "installed": "8.3.1",
        "latest": "8.4.0",
        "upgrade": mcp_cli.UPGRADE_HINT,
    }


@pytest.mark.parametrize("latest", ["8.3.1", "8.3.0", "not-a-version", None])
def test_silent_when_not_behind(cache, monkeypatch, capsys, latest):
    monkeypatch.setattr(mcp_cli, "_fetch_latest_release", _no_fetch)
    _write(cache, latest)
    _run()
    assert capsys.readouterr().err == ""
    assert mcp_cli.update_available() is None


def test_first_start_asks_pypi_once_and_the_next_start_tells(cache, monkeypatch, capsys):
    calls: list[int] = []

    def fetch() -> str:
        calls.append(1)
        return "8.4.0"

    monkeypatch.setattr(mcp_cli, "_fetch_latest_release", fetch)
    _run()
    assert capsys.readouterr().err == ""
    _run()
    assert "8.4.0" in capsys.readouterr().err
    assert len(calls) == 1


def test_a_failed_lookup_keeps_the_old_answer_and_waits_a_day(cache, monkeypatch, capsys):
    calls: list[int] = []

    def fetch() -> str:
        calls.append(1)
        raise OSError("offline")

    monkeypatch.setattr(mcp_cli, "_fetch_latest_release", fetch)
    _write(cache, "8.4.0", age=2 * 24 * 3600, extra={"python-hwpx": {"checked_at": 1, "latest": "7.4.0"}})
    _run()
    _run()
    assert len(calls) == 1
    data = json.loads(cache.read_text(encoding="utf-8"))
    assert data[DIST]["latest"] == "8.4.0"
    assert data["python-hwpx"] == {"checked_at": 1, "latest": "7.4.0"}  # core's entry is left alone


@pytest.mark.parametrize(
    "name, value",
    [("HWPX_NO_UPDATE_CHECK", "1"), ("CI", "true"), ("HWPX_STACK_UPDATE_STATE", "/somewhere/update-state.json")],
)
def test_switched_off(cache, monkeypatch, name, value):
    monkeypatch.setattr(mcp_cli, "_fetch_latest_release", _no_fetch)
    monkeypatch.setenv(name, value)
    _write(cache, "9.0.0", age=2 * 24 * 3600)
    assert mcp_cli.start_update_check() is None
    assert mcp_cli.update_available() is None


def test_development_install_does_not_ask(cache, monkeypatch):
    monkeypatch.setattr(mcp_cli, "_installed_release", lambda: None)
    monkeypatch.setattr(mcp_cli, "_fetch_latest_release", _no_fetch)
    _run()
    assert not cache.exists()


def test_unwritable_cache_is_harmless(tmp_path, cache, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("HWPX_UPDATE_CHECK_CACHE_DIR", str(blocker / "below-a-file"))
    monkeypatch.setattr(mcp_cli, "_fetch_latest_release", _no_fetch)
    _run()


def test_health_tells_the_agent(cache, monkeypatch):
    from hwpx_automation.server import mcp_server_health

    _write(cache, "8.4.0")
    assert mcp_server_health()["stackUpdate"] == {
        "available": False,
        "reason": "NOT_MANAGED",
        "updateAvailable": {
            DIST: {"installed": "8.3.1", "latest": "8.4.0", "upgrade": mcp_cli.UPGRADE_HINT}
        },
    }
    _write(cache, "8.3.1")
    assert mcp_server_health()["stackUpdate"] == {"available": False, "reason": "NOT_MANAGED"}
