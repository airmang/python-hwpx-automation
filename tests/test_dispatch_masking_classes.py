# SPDX-License-Identifier: Apache-2.0
"""A call that asks for masking gets no piece of a personal number back, whatever it cuts.

The mask is a property of the call, kept by the dispatch: every text a handler cuts short goes through
``masked_cut`` (masked, then cut), and the whole result is masked once more on the way out. The class is
tried as a whole: each tool that cuts text, through the real dispatch of both profiles, at every length
that lands inside one of the numbers. A cut that runs through a number (``010-2468-13``) no longer looks
like one to the detector, so a handler that cut before masking let its first digits out.

Errors are the other channel: an error message of either profile names no folder of the server and no
personal number.
"""
from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from hwpx import HwpxDocument

import hwpx_automation.server as server
from hwpx_automation.office.compliance import DEFAULT_POLICY, mask_pii

#: One of each kind the detector masks, each written differently from the others.
VALUES = ("010-2468-1357", "850315-2345678", "qorwyn@example.com", "01098765432", "4539-1488-0343-6467")


def _leak_marker(value: str) -> str:
    """What masking hides first: the visible beginning of *value* and the next character after it, after
    the space the document puts before every value (so no id or digest of the document matches it)."""

    masked = mask_pii(value, DEFAULT_POLICY)
    first_hidden = next(i for i, (a, b) in enumerate(zip(value, masked)) if a != b)
    return " " + value[: first_hidden + 1]


MARKERS = {value: _leak_marker(value) for value in VALUES}


def _document(folder: Path) -> Path:
    document = HwpxDocument.new()
    for label, value in zip(("연락처", "주민", "메일", "휴대", "카드"), VALUES):
        document.add_paragraph(f"{label} {value} 끝")
    table = document.add_table(2, 2)
    for index, value in enumerate(VALUES[:4]):
        table.cell(index // 2, index % 2).text = f"칸 {value}"
    path = folder / "numbers.hwpx"
    document.save(str(path))
    return path


def _leaks(payload: Any) -> list[str]:
    blob = json.dumps(payload, ensure_ascii=False, default=str)
    return sorted(value for value, marker in MARKERS.items() if marker in blob)


def _strict(name: str, arguments: dict[str, Any]) -> Any:
    request = SimpleNamespace(params=SimpleNamespace(name=name, arguments=arguments))
    response = asyncio.run(server._strict_call_tool_handler(request))
    root = getattr(response, "root", response)
    return root.model_dump() if hasattr(root, "model_dump") else root


@pytest.fixture()
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """*tmp_path* as the one workspace root, with the advanced tools (the package readers) registered."""

    from hwpx_automation.runtime import refresh_runtime_for_environment

    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", json.dumps([str(tmp_path)]))
    original = os.environ.get("HWPX_AUTOMATION_ADVANCED")
    monkeypatch.setenv("HWPX_AUTOMATION_ADVANCED", "1")
    refresh_runtime_for_environment()
    yield tmp_path
    if original is None:
        monkeypatch.delenv("HWPX_AUTOMATION_ADVANCED")
    else:
        monkeypatch.setenv("HWPX_AUTOMATION_ADVANCED", original)
    refresh_runtime_for_environment()


def test_the_markers_are_hidden_by_masking_and_present_in_the_document(workspace: Path) -> None:
    for value, marker in MARKERS.items():
        assert marker not in mask_pii(value, DEFAULT_POLICY)
    text = _strict("get_document_text", {"filename": str(_document(workspace)), "mask": False})
    assert _leaks(text) == sorted(VALUES)


#: Each tool that cuts a text short, and the argument that sets the length.
CUTTING_TOOLS = {
    "get_document_text": ("max_chars", {}),
    "get_paragraphs_text": ("max_chars", {}),
    "get_table_map": ("text_preview_chars", {}),
    "get_document_map": ("max_preview_chars", {}),
    "package_get_text": ("max_chars", {"part_name": "Contents/section0.xml"}),
    "package_get_xml": ("max_chars", {"part_name": "Contents/section0.xml"}),
}


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for item in value.values() for s in _strings(item)]
    if isinstance(value, list):
        return [s for item in value for s in _strings(item)]
    return []


def _lengths(tool: str, path: Path) -> list[int]:
    """Every length that ends inside one of the numbers: for a text cut from its start (a paragraph, a
    cell, the whole document or part), the positions of the numbers in what the tool returns uncut."""

    argument, extra = CUTTING_TOOLS[tool]
    whole = _strict(tool, {"filename": str(path), "mask": False, argument: 1_000_000, **extra})
    strings = _strings(whole.get("structuredContent"))
    texts = [*strings, "".join(strings)]
    lengths: set[int] = set()
    for label_width in range(0, 12):
        for value in VALUES:
            lengths.update(label_width + offset for offset in range(1, len(value) + 1))
    for text in texts:
        for value in VALUES:
            start = text.find(value)
            while start >= 0:
                lengths.update(range(start + 1, start + len(value) + 1))
                start = text.find(value, start + 1)
    return sorted(length for length in lengths if length > 0)


@pytest.mark.parametrize("tool", sorted(CUTTING_TOOLS))
def test_no_cut_lets_part_of_a_number_out(tool: str, workspace: Path) -> None:
    path = _document(workspace)
    argument, extra = CUTTING_TOOLS[tool]
    leaked: dict[int, list[str]] = {}
    answered = 0
    for length in _lengths(tool, path):
        response = _strict(tool, {"filename": str(path), "mask": True, argument: length, **extra})
        if "structuredContent" not in response and "content" not in response:
            continue  # refused (a length below the tool's floor): nothing came back
        answered += 1
        found = _leaks(response)
        if found:
            leaked[length] = found
    assert answered, tool
    assert not leaked, f"{tool}: {dict(list(leaked.items())[:5])}"


def test_the_whole_result_is_masked_when_a_handler_masks_nothing(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The dispatch masks what comes back even from a handler that forgot to (the class's backstop)."""

    from hwpx_automation.runtime_services import RUNTIME_SERVICES

    mcp = RUNTIME_SERVICES.require_mcp()

    async def careless(_name: str, _arguments: dict[str, Any]) -> dict[str, Any]:
        return {"text": f"연락처 {VALUES[0]}", "nested": [{"cell": f"카드 {VALUES[4]}"}], "ok": True}

    monkeypatch.setattr(mcp, "call_tool", careless)
    masked = _strict("get_document_text", {"filename": "x.hwpx", "mask": True})
    plain = _strict("get_document_text", {"filename": "x.hwpx"})
    assert _leaks(masked) == []
    assert _leaks(plain) == sorted([VALUES[0], VALUES[4]])  # without the mask argument the text is as written


# --------------------------------------------------------------------------- #
# Minimal profile
# --------------------------------------------------------------------------- #


def _minimal(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """One call to the minimal profile, as a client makes it (over an in-memory MCP session)."""

    from mcp.shared.memory import create_connected_server_and_client_session

    from hwpx_automation.minimal_profile import build_minimal_server

    async def run() -> dict[str, Any]:
        async with create_connected_server_and_client_session(build_minimal_server("test")) as client:
            await client.initialize()
            result = await client.call_tool(name, arguments)
            return dict(result.structuredContent or {})

    return asyncio.run(run())


@pytest.mark.parametrize("max_chars", [*range(5, 120, 3), 50_000])
def test_minimal_outline_masks_at_every_length(max_chars: int, workspace: Path) -> None:
    path = _document(workspace)
    result = _minimal("read_outline", {"path": str(path), "mask": True, "max_chars": max_chars})
    assert _leaks(result) == []


def test_minimal_errors_name_no_folder_and_no_number(workspace: Path) -> None:
    path = _document(workspace)
    (workspace / "taken.hwpx").write_bytes(path.read_bytes())
    calls = [
        ("replace_text", {"path": str(path), "old": "끝", "new": "T", "output": str(workspace / "taken.hwpx" / "o.hwpx")}),
        ("create_from_markdown", {"markdown": f"# {VALUES[0]}", "output": str(workspace / "taken.hwpx" / "o.hwpx")}),
        ("read_outline", {"path": str(workspace / f"{VALUES[1]}.hwpx")}),
    ]
    for name, arguments in calls:
        result = _minimal(name, arguments)
        assert result["ok"] is False, (name, result)
        message = json.dumps(result, ensure_ascii=False)
        assert str(workspace) not in message and str(workspace.resolve()) not in message, (name, message)
        assert _leaks(result) == [], (name, message)


def test_a_server_that_masks_every_call_masks_edit_echoes_too(workspace: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``HWPX_AUTOMATION_FORCE_MASK=1``: an edit's echo of the text it changed (raw by contract) is masked."""

    path = _document(workspace)
    arguments = {"filename": str(path), "find_text": "끝", "replace_text": "E", "dry_run": True}
    assert _leaks(_strict("search_and_replace", arguments))  # the echo carries the paragraphs as written
    monkeypatch.setenv("HWPX_AUTOMATION_FORCE_MASK", "1")
    assert _leaks(_strict("search_and_replace", arguments)) == []
    assert _leaks(_strict("get_paragraphs_text", {"filename": str(path), "mask": False})) == []


def test_strict_errors_name_no_folder_and_no_number(workspace: Path) -> None:
    missing = workspace / f"{VALUES[1]} {VALUES[0]}.hwpx"
    for name, arguments in (
        ("get_document_text", {"filename": str(missing)}),
        ("get_paragraphs_text", {"filename": str(workspace / "nested" / f"{VALUES[3]}.hwpx")}),
    ):
        response = _strict(name, arguments)
        message = json.dumps(response, ensure_ascii=False)
        assert "structuredContent" not in response or response.get("isError"), (name, message)
        assert str(workspace) not in message and str(workspace.resolve()) not in message, (name, message)
        assert _leaks(response) == [], (name, message)


# --------------------------------------------------------------------------- #
# A number written over several runs
# --------------------------------------------------------------------------- #

#: A mobile number written over two runs (the second bold): no run holds a number.
SPLIT = ("연락 010-24", "68-1357 끝")
SPLIT_PIECES = ("010-24", "68-1357")


def _split_document(folder: Path) -> Path:
    document = HwpxDocument.new()
    document.add_paragraph(SPLIT[0]).add_run(SPLIT[1], bold=True)
    path = folder / "split.hwpx"
    document.save(str(path))
    return path


def _contract_tools() -> list[str]:
    from test_read_surface_masking import MASKED, RAW

    return sorted({*MASKED, *RAW})


@pytest.mark.parametrize("tool", _contract_tools())
def test_a_number_written_over_two_runs_is_masked_by_every_reader(tool: str, workspace: Path) -> None:
    from test_read_surface_masking import _calls

    path = _split_document(workspace)
    response = _strict(tool, {**_calls(path)[tool], "mask": True})
    blob = json.dumps(response, ensure_ascii=False)
    assert not [piece for piece in SPLIT_PIECES if piece in blob], (tool, blob[:600])
