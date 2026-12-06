# SPDX-License-Identifier: Apache-2.0
"""Every path a call names is checked at the dispatch, before the tool runs.

The class, tried whole: each argument of each tool that names a file or a folder (and each path inside a
plan argument), through the real dispatch of both profiles, given a path outside the workspace -- one where
a file exists and one where nothing does. Each is refused with ``WORKSPACE_OUTSIDE_ROOT``, the two answers
are the same (no caller learns whether something is there), and nothing is written outside.

And the ratchet: a parameter named like a path is either a path (``tool_paths.PATH_PARAMETERS``) or
listed as not one (``tool_paths.NOT_PATHS``), so a new tool cannot leave one unchecked.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import hwpx_automation.server as server
from hwpx_automation.tool_bindings import TOOL_BINDINGS
from hwpx_automation.tool_paths import NESTED_PATHS, NOT_PATHS, PATH_PARAMETERS, path_values

#: A parameter named like this is checked for a classification ("profile" and "direction" are not paths).
_LOOKS_LIKE_A_PATH = re.compile(r"(?<!pro)file|path|dir(?!ection)|output|registry|source|target|folder", re.IGNORECASE)
MINIMAL_TOOLS = ("read_outline", "validate_document", "replace_text", "apply_text_changes", "create_from_markdown")


def _parameters() -> dict[str, list[str]]:
    from hwpx_automation.office import compact

    tools = {name: list(inspect.signature(func).parameters) for name, func in TOOL_BINDINGS.items()}
    for name in MINIMAL_TOOLS:
        tools[name] = list(inspect.signature(getattr(compact, name)).parameters)
    return tools


# --------------------------------------------------------------------------- #
# Ratchet: every parameter named like a path is classified
# --------------------------------------------------------------------------- #


def test_every_parameter_named_like_a_path_is_classified() -> None:
    unclassified = sorted(
        (tool, name)
        for tool, names in _parameters().items()
        for name in names
        if _LOOKS_LIKE_A_PATH.search(name)
        and name not in PATH_PARAMETERS
        and (tool, name) not in NOT_PATHS
        and ("*", name) not in NOT_PATHS
    )
    assert not unclassified, (
        f"{unclassified}: add each to tool_paths.PATH_PARAMETERS (the dispatch checks it is inside the "
        "workspace) or to tool_paths.NOT_PATHS with what it is"
    )


def test_the_tables_name_only_parameters_that_exist() -> None:
    parameters = _parameters()
    names = {name for names in parameters.values() for name in names}
    assert sorted(PATH_PARAMETERS - names) == []
    for tool, name in NOT_PATHS:
        assert (name in parameters.get(tool, ())) if tool != "*" else (name in names), (tool, name)
    for tool, pairs in NESTED_PATHS.items():
        assert all(argument in parameters[tool] for argument, _key in pairs), tool


# --------------------------------------------------------------------------- #
# Class: every path argument x outside the workspace
# --------------------------------------------------------------------------- #


@pytest.fixture()
def roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, Path]]:
    """(workspace, outside): the one workspace root, and a folder beside it holding a real document."""

    from hwpx import HwpxDocument

    from hwpx_automation.runtime import refresh_runtime_for_environment

    workspace, outside = tmp_path / "ws", tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    HwpxDocument.new().save(str(outside / "there.hwpx"))
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", json.dumps([str(workspace)]))
    original = os.environ.get("HWPX_AUTOMATION_ADVANCED")
    monkeypatch.setenv("HWPX_AUTOMATION_ADVANCED", "1")
    refresh_runtime_for_environment()
    yield workspace, outside
    if original is None:
        monkeypatch.delenv("HWPX_AUTOMATION_ADVANCED")
    else:
        monkeypatch.setenv("HWPX_AUTOMATION_ADVANCED", original)
    refresh_runtime_for_environment()


def _cases() -> list[tuple[str, str, str | None]]:
    """(tool, argument, plan key or None) for every path the dispatch checks."""

    cases: list[tuple[str, str, str | None]] = []
    for tool, names in sorted(_parameters().items()):
        if tool in MINIMAL_TOOLS:
            continue
        cases.extend((tool, name, None) for name in names if list(path_values(tool, {name: "x"})))
        cases.extend((tool, argument, key) for argument, key in NESTED_PATHS.get(tool, ()))
    return cases


def _arguments(argument: str, key: str | None, value: str) -> dict[str, Any]:
    return {argument: {key: value}} if key else {argument: value}


def _strict_code(tool: str, arguments: dict[str, Any]) -> tuple[str | None, str]:
    request = SimpleNamespace(params=SimpleNamespace(name=tool, arguments=arguments))
    response = asyncio.run(server._strict_call_tool_handler(request))
    root = getattr(response, "root", response)
    data = getattr(root, "data", None)
    code = data.get("errorCode") if isinstance(data, dict) else None
    return code, json.dumps(root.model_dump(), ensure_ascii=False, default=str)


def _listing(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))


@pytest.mark.parametrize(("tool", "argument", "key"), _cases(), ids=lambda part: str(part))
def test_a_path_outside_the_workspace_is_refused_alike_whether_or_not_it_exists(
    tool: str, argument: str, key: str | None, roots: tuple[Path, Path]
) -> None:
    _workspace, outside = roots
    before = _listing(outside)
    answers = []
    for name in ("there.hwpx", "nothing-here.hwpx"):
        code, text = _strict_code(tool, _arguments(argument, key, str(outside / name)))
        assert code == "WORKSPACE_OUTSIDE_ROOT", (tool, argument, key, text[:400])
        answers.append(text.replace(name, "<name>"))
    assert answers[0] == answers[1], (tool, argument, key)
    assert _listing(outside) == before


def _minimal(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    from mcp.shared.memory import create_connected_server_and_client_session

    from hwpx_automation.minimal_profile import build_minimal_server

    async def run() -> dict[str, Any]:
        async with create_connected_server_and_client_session(build_minimal_server("test")) as client:
            await client.initialize()
            result = await client.call_tool(name, arguments)
            return dict(result.structuredContent or {})

    return asyncio.run(run())


@pytest.mark.parametrize("tool", MINIMAL_TOOLS)
def test_minimal_profile_refuses_outside_paths_alike(tool: str, roots: tuple[Path, Path]) -> None:
    _workspace, outside = roots
    before = _listing(outside)
    names = [name for name in _parameters()[tool] if list(path_values(tool, {name: "x"}))]
    assert names, tool
    for argument in names:
        answers = []
        for name in ("there.hwpx", "nothing-here.hwpx"):
            result = _minimal(tool, {argument: str(outside / name)})
            assert result.get("ok") is False and result["error"]["code"] == "WORKSPACE_OUTSIDE_ROOT", (tool, result)
            answers.append(json.dumps(result, ensure_ascii=False).replace(name, "<name>"))
        assert answers[0] == answers[1], (tool, argument)
    assert _listing(outside) == before


# --------------------------------------------------------------------------- #
# A file name made from data stays in its folder
# --------------------------------------------------------------------------- #

HOSTILE_NAMES = (".", "..", ". ", ".. ", "...", " . . ", "", "   ", "../escape", "a/../../b", "/abs/x",
                 "C:\\x\\y", "\\\\server\\share\\f", "./.", "y/", "name.")


def test_mail_merge_names_from_rows_stay_in_the_output_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hwpx import HwpxDocument

    from hwpx_automation import mail_merge

    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", json.dumps([str(workspace)]))
    template = workspace / "t.hwpx"
    document = HwpxDocument.new()
    document.add_paragraph("이름: {{name}}")
    document.save(str(template))
    output = workspace / "out"
    rows = [{"name": name} for name in HOSTILE_NAMES]
    report = mail_merge.merge_template_rows(template, rows, output_dir=output, filename_pattern="{name}")
    assert report["createdCount"] == len(rows)  # the empty name is reported as missing, still written
    written = sorted(path for path in workspace.rglob("*") if path.is_file() and path != template)
    assert written and all(path.parent == output for path in written), [str(p.relative_to(workspace)) for p in written]
    assert all(path.name.strip(". ") for path in written)
