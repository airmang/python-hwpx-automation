# SPDX-License-Identifier: Apache-2.0
"""The MCP server starts, or explains itself, when installed in a deep Windows folder (#266).

Windows with long paths off does not read a file whose full path is over 259
characters. A plugin host can install the server deep enough that modules and
data files of its dependencies pass that limit: Python then failed during
import, with an error that named neither the limit nor a way out.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest

import hwpx_automation
from hwpx_automation import mcp_cli

_EXTENDED = "\\\\?\\"


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_cli, "_on_windows", lambda: True)
    monkeypatch.setattr(mcp_cli, "_LONG_FOLDER", 1)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(hwpx_automation, "__path__", list(hwpx_automation.__path__))


def test_off_windows_nothing_is_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_cli, "_on_windows", lambda: False)
    before = list(sys.path)
    assert mcp_cli._reach_long_import_folders() == []
    assert sys.path == before and mcp_cli._long_path_hint() is None


def test_an_import_folder_with_an_unreadable_file_is_read_in_its_extended_form(
    windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    deep, fine = tmp_path / "deep", tmp_path / "fine"
    deep.mkdir()
    fine.mkdir()
    package = deep / "hwpx_automation"
    monkeypatch.setattr(sys, "path", [str(deep), str(fine), "", "\\\\server\\share"])
    monkeypatch.setattr(hwpx_automation, "__path__", [str(package), "/elsewhere/hwpx_automation"])
    monkeypatch.setattr(mcp_cli, "_has_unreadable_file", lambda folder: folder == str(deep))

    assert mcp_cli._reach_long_import_folders() == [str(deep)]
    assert sys.path == [_EXTENDED + str(deep), str(fine), "", "\\\\server\\share"]
    # The package itself was imported by its plain path: its submodules follow.
    assert hwpx_automation.__path__ == [_EXTENDED + str(package), "/elsewhere/hwpx_automation"]


def test_the_packages_own_data_files_are_found_by_the_extended_path_too(
    windows: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``files("hwpx_automation")`` follows the loader's path, not ``__path__`` (identity.json)."""

    loader: Any = hwpx_automation.__spec__.loader
    origin = loader.path
    site = os.path.dirname(os.path.dirname(origin))
    monkeypatch.setattr(loader, "path", origin)
    monkeypatch.setattr(sys, "path", [site])
    monkeypatch.setattr(mcp_cli, "_has_unreadable_file", lambda folder: True)

    mcp_cli._reach_long_import_folders()
    assert loader.path == _EXTENDED + origin


def test_the_version_is_read_again_once_the_folder_can_be_read(
    windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The package read its version on import, from a METADATA file that may be past the limit."""

    monkeypatch.setattr(sys, "path", [str(tmp_path)])
    monkeypatch.setattr(mcp_cli, "_has_unreadable_file", lambda folder: True)
    monkeypatch.setattr(hwpx_automation, "__version__", "")
    monkeypatch.setattr(hwpx_automation, "_resolve_version", lambda: "9.9.9")

    mcp_cli._reach_long_import_folders()
    assert hwpx_automation.__version__ == "9.9.9"


def test_a_readable_install_is_left_alone(windows: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_cli, "_has_unreadable_file", lambda folder: False)
    before = list(sys.path)
    assert mcp_cli._reach_long_import_folders() == []
    assert sys.path == before


def test_a_short_import_folder_is_not_searched(windows: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def searched(folder: str) -> bool:
        raise AssertionError(f"searched {folder}")

    monkeypatch.setattr(mcp_cli, "_LONG_FOLDER", 10_000)
    monkeypatch.setattr(mcp_cli, "_has_unreadable_file", searched)
    assert mcp_cli._reach_long_import_folders() == []


def test_an_import_that_still_fails_names_the_path_limit_and_the_way_out(
    windows: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(mcp_cli, "_reach_long_import_folders", list)
    monkeypatch.setattr(mcp_cli, "_has_unreadable_file", lambda folder: True)
    monkeypatch.setitem(sys.modules, "hwpx_automation.server", None)  # importing it raises

    with pytest.raises(SystemExit) as stopped:
        mcp_cli.main([])

    assert stopped.value.code == 2
    shown = capsys.readouterr().err
    assert "Traceback" in shown
    assert "259 characters" in shown and "CLAUDE_CONFIG_DIR" in shown and "LongPathsEnabled" in shown
    assert os.path.dirname(os.path.dirname(os.path.abspath(mcp_cli.__file__))) in shown


def test_an_unrelated_import_failure_is_not_blamed_on_the_path(
    windows: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(mcp_cli, "_reach_long_import_folders", list)
    monkeypatch.setattr(mcp_cli, "_has_unreadable_file", lambda folder: False)
    monkeypatch.setitem(sys.modules, "hwpx_automation.server", None)

    with pytest.raises(ImportError):
        mcp_cli.main([])
    assert "LongPathsEnabled" not in capsys.readouterr().err


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows path limit")
def test_a_file_past_the_limit_is_found_and_judged_by_whether_windows_reads_it(tmp_path: Path) -> None:
    folder = tmp_path / "site"
    deep = folder
    while len(str(deep)) < 250:
        deep = deep / ("d" * 40)
    os.makedirs(_EXTENDED + str(deep))
    target = str(deep / "data.json")
    with open(_EXTENDED + target, "w", encoding="utf-8") as handle:
        handle.write("{}")

    assert mcp_cli._has_unreadable_file(str(folder)) is (not os.path.exists(target))
