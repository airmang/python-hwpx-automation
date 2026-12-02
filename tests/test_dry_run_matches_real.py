# SPDX-License-Identifier: Apache-2.0
"""A dry run and the real call give the same answer (#246).

For every writing tool with ``dry_run`` (41) and the three analyze/apply pairs, the same input
is given to the preview and to the real call, each in its own fresh copy of one folder:

* the same outcome: both succeed, or both are refused with the same error code;
* a dry run changes nothing: the document's bytes and the folder's listing are as before;
* a refused real call changes nothing either (no ``.bak``, no recovery copy, no new folder).

The inputs are the ones that used to split them (reliability audit, downstream-writes 4.1): a
document that is not there, a path outside the workspace, a read-only document, a stale
``expected_revision``, an index out of range, an output that is already there and an output in a
folder that is not there yet. ``KNOWN_MISMATCH`` lists what still differs, and may only shrink.

Calls go through the MCP call gate, as an agent's do. Synthetic documents only.
"""

from __future__ import annotations

import asyncio
import inspect
import os
import shutil
import stat
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import mcp.types as mcp_types
import pytest
from test_existing_outputs import PNG, _first_paragraph_path, _source

import hwpx_automation.server as server
from hwpx_automation.tool_contract import TOOL_SPECS

DOC = "doc.hwpx"
STALE = "sha256:" + "0" * 64

Args = Callable[[Path], dict[str, Any]]


def _doc(folder: Path) -> str:
    return str(folder / DOC)


def _plan(folder: Path, output: str = "plan-out.hwpx") -> dict[str, Any]:
    return {
        "schemaVersion": "hwpx.edit-plan/v1",
        "source": _doc(folder),
        "output": str(folder / output),
        "steps": [
            {"id": "s1", "op": "paragraph_patch", "args": {"patches": [{"paragraphIndex": 0, "text": "DELTA"}]}}
        ],
    }


#: Valid arguments for each writing tool with dry_run, on the folder's ``doc.hwpx``.
VALID: dict[str, Args] = {
    "apply_document_commands": lambda f: {
        "filename": _doc(f),
        "output": str(f / "agent-out.hwpx"),
        "commands": [
            {"commandId": "set", "op": "set", "path": _first_paragraph_path(Path(_doc(f))), "properties": {"text": "DELTA"}}
        ],
    },
    "apply_table_ops": lambda f: {"filename": _doc(f), "ops": [{"op": "fill_cell", "tableIndex": 0, "row": 1, "col": 1, "text": "v"}]},
    "apply_body_ops": lambda f: {"filename": _doc(f), "ops": [{"op": "replace_text", "find": "ALPHA", "replace": "DELTA"}]},
    "run_edit_plan": lambda f: {"plan": _plan(f)},
    "add_form_field": lambda f: {"filename": _doc(f), "name": "F1", "paragraph_index": 0},
    "fill_form_field": lambda f: {"filename": _doc(f), "value": "v", "field_index": 0},
    "fill_by_path": lambda f: {"filename": _doc(f), "mappings": {"label > right": "DELTA"}},
    "add_heading": lambda f: {"filename": _doc(f), "text": "합성 제목", "level": 1},
    "add_paragraph": lambda f: {"filename": _doc(f), "text": "합성 문단"},
    "insert_paragraph": lambda f: {"filename": _doc(f), "paragraph_index": 0, "text": "합성 문단"},
    "delete_paragraph": lambda f: {"filename": _doc(f), "paragraph_index": 1},
    "add_page_break": lambda f: {"filename": _doc(f)},
    "apply_edits": lambda f: {"filename": _doc(f), "operations": [{"type": "add_paragraph", "text": "합성"}]},
    "replace_by_anchor": lambda f: {"filename": _doc(f), "anchor": "ALPHA", "old_text": "ALPHA", "new_text": "DELTA"},
    "replace_in_paragraph": lambda f: {"filename": _doc(f), "paragraph_index": 0, "old_text": "ALPHA", "new_text": "DELTA"},
    "search_and_replace": lambda f: {"filename": _doc(f), "find_text": "ALPHA", "replace_text": "DELTA"},
    "batch_replace": lambda f: {"filename": _doc(f), "replacements": [{"find": "ALPHA", "replace": "DELTA"}]},
    "insert_picture": lambda f: {"filename": _doc(f), "image_base64": PNG},
    "replace_picture": lambda f: {"filename": _doc(f), "image_base64": PNG, "picture_index": 0},
    "add_equation": lambda f: {"filename": _doc(f), "latex": "x^2", "paragraph_index": 0},
    "add_chart": lambda f: {
        "filename": _doc(f),
        "chart_type": "bar",
        "categories": ["A", "B"],
        "series": [{"name": "s", "values": [1, 2]}],
    },
    "add_table": lambda f: {"filename": _doc(f), "rows": 2, "cols": 2},
    "set_table_cell_text": lambda f: {"filename": _doc(f), "table_index": 0, "row": 1, "col": 1, "text": "v"},
    "merge_table_cells": lambda f: {"filename": _doc(f), "table_index": 0, "start_row": 0, "start_col": 0, "end_row": 0, "end_col": 1},
    "split_table_cell": lambda f: {"filename": _doc(f), "table_index": 0, "row": 0, "col": 0},
    "format_table": lambda f: {"filename": _doc(f), "table_index": 0, "has_header_row": True},
    "create_custom_style": lambda f: {"filename": _doc(f), "style_name": "합성 스타일", "bold": True},
    "set_paragraph_format": lambda f: {"filename": _doc(f), "paragraph_index": 0, "alignment": "CENTER"},
    "set_list_format": lambda f: {"filename": _doc(f), "paragraph_index": 0, "kind": "bullet"},
    "format_text": lambda f: {"filename": _doc(f), "paragraph_index": 0, "start_pos": 0, "end_pos": 2, "bold": True},
    "set_page_setup": lambda f: {"filename": _doc(f), "orientation": "landscape"},
    "set_header_footer": lambda f: {"filename": _doc(f), "kind": "header", "text": "합성 머리말"},
    "set_page_number": lambda f: {"filename": _doc(f)},
    "add_toc": lambda f: {"filename": _doc(f)},
    "add_cross_reference": lambda f: {"filename": _doc(f), "paragraph_index": 0, "target_heading_text": "BETA"},
    "add_tracked_edit": lambda f: {
        "source_filename": _doc(f),
        "destination_filename": str(f / "tracked.hwpx"),
        "edits": [{"type": "insert", "paragraph_index": 0, "text": " 합성"}],
    },
    "place_seal": lambda f: {
        "filename": _doc(f),
        "sender_text": "ALPHA",
        "image_base64": PNG,
        "anchor_x": 100.0,
        "anchor_y": 100.0,
        "verify": False,
    },
    "add_boxed_org_chart": lambda f: {"filename": _doc(f), "hierarchy": {"label": "대표", "children": [{"label": "팀"}]}},
    "add_memo": lambda f: {"filename": _doc(f), "paragraph_index": 0, "text": "합성 메모"},
    "add_memo_by_anchor": lambda f: {"filename": _doc(f), "anchor": "ALPHA", "text": "합성 메모"},
    "remove_memo": lambda f: {"filename": _doc(f), "paragraph_index": 0},
}

#: Where each tool names its document, and its output when it writes elsewhere.
DOCUMENT_KEY = {"add_tracked_edit": "source_filename"}
OUTPUT_KEY = {
    "apply_document_commands": "output",
    "apply_table_ops": "output",
    "apply_body_ops": "output",
    "insert_picture": "output",
    "replace_picture": "output",
    "place_seal": "output",
    "add_tracked_edit": "destination_filename",
}
INDEX_KEYS = ("paragraph_index", "table_index", "field_index", "picture_index")


def _with_document(args: dict[str, Any], tool: str, value: str) -> dict[str, Any]:
    changed = dict(args)
    if tool == "run_edit_plan":
        changed["plan"] = {**args["plan"], "source": value}
    else:
        changed[DOCUMENT_KEY.get(tool, "filename")] = value
    return changed


def _with_output(args: dict[str, Any], tool: str, value: str) -> dict[str, Any]:
    changed = dict(args)
    if tool == "run_edit_plan":
        changed["plan"] = {**args["plan"], "output": value}
    else:
        changed[OUTPUT_KEY[tool]] = value
    return changed


def _parameters(tool: str) -> set[str]:
    return set(inspect.signature(getattr(server, tool)).parameters)


def _scenarios(tool: str, outside: Path) -> dict[str, Callable[[Path], dict[str, Any]]]:
    valid = VALID[tool]
    scenarios: dict[str, Callable[[Path], dict[str, Any]]] = {
        "valid": valid,
        "missing document": lambda f: _with_document(valid(f), tool, str(f / "missing.hwpx")),
        "outside the workspace": lambda f: _with_document(valid(f), tool, str(outside / DOC)),
        "read-only document": valid,  # the folder's copy is made read-only (see _prepare)
    }
    parameters = _parameters(tool)
    if "expected_revision" in parameters:
        scenarios["stale revision"] = lambda f: {**valid(f), "expected_revision": STALE}
    for key in INDEX_KEYS:
        if key in parameters:
            scenarios[f"{key} out of range"] = lambda f, key=key: {**valid(f), key: 99}
            break
    if tool in OUTPUT_KEY or tool == "run_edit_plan":
        scenarios["output already there"] = lambda f: _with_output(valid(f), tool, str(f / "taken.hwpx"))
        scenarios["output in a new folder"] = lambda f: _with_output(valid(f), tool, str(f / "new" / "out.hwpx"))
    return scenarios


#: (tool, scenario) whose dry run and real call still differ, with the reason. May only shrink.
KNOWN_MISMATCH: dict[tuple[str, str], str] = {}


def _call(name: str, arguments: dict[str, Any]) -> Any:
    request = SimpleNamespace(params=SimpleNamespace(name=name, arguments=arguments))
    return asyncio.run(server._strict_call_tool_handler(request))


def _outcome(response: Any) -> str:
    if isinstance(response, mcp_types.ErrorData):
        return str(response.data.get("errorCode"))
    return "ok"


def _listing(folder: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(folder).as_posix(): (path.read_bytes() if path.is_file() else None)
        for path in sorted(folder.rglob("*"))
    }


def _prepare(template: Path, target: Path, scenario: str) -> Path:
    shutil.copytree(template, target)
    if scenario == "read-only document":
        os.chmod(target / DOC, stat.S_IREAD)
    return target


def _release(folder: Path) -> None:
    for path in folder.rglob("*"):
        if path.is_file():
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


@pytest.fixture
def outside(tmp_path: Path):
    """A folder with a document, outside the workspace roots (tmp_path is one of them)."""

    made = tmp_path / "made-outside"
    made.mkdir()
    _source(made / DOC)
    folder = tmp_path.parent / f"outside-{uuid.uuid4().hex}"
    folder.mkdir()
    shutil.copyfile(made / DOC, folder / DOC)
    shutil.rmtree(made)
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def _template(tmp_path: Path) -> Path:
    template = tmp_path / "template"
    template.mkdir()
    _source(template / DOC)
    (template / "taken.hwpx").write_bytes((template / DOC).read_bytes())
    return template


def test_every_writing_tool_with_dry_run_is_covered() -> None:
    with_dry_run = {spec.name for spec in TOOL_SPECS if spec.mutates and "dry_run" in _parameters(spec.callable_name or spec.name)}
    assert with_dry_run == set(VALID)
    assert len(VALID) == 41


def _compare(tool: str, scenario: str, args: Callable[[Path], dict[str, Any]], template: Path, work: Path) -> str | None:
    dry_folder = _prepare(template, work / "dry", scenario)
    real_folder = _prepare(template, work / "real", scenario)
    try:
        dry_before = _listing(dry_folder)
        dry = _outcome(_call(tool, {**args(dry_folder), "dry_run": True}))
        dry_after = _listing(dry_folder)
        real_before = _listing(real_folder)
        real = _outcome(_call(tool, {**args(real_folder), "dry_run": False}))
        real_after = _listing(real_folder)
    finally:
        _release(dry_folder)
        _release(real_folder)
    problems = []
    if dry != real:
        problems.append(f"dry run {dry} but real {real}")
    if dry_after != dry_before:
        problems.append(f"the dry run changed the folder: {sorted(set(dry_after) ^ set(dry_before)) or 'bytes'}")
    if real != "ok" and real_after != real_before:
        problems.append(f"the refused real call changed the folder: {sorted(set(real_after) ^ set(real_before)) or 'bytes'}")
    return "; ".join(problems) or None


@pytest.mark.parametrize("tool", sorted(VALID))
def test_a_dry_run_gives_the_real_calls_answer(tool: str, tmp_path: Path, outside: Path) -> None:
    template = _template(tmp_path)
    found: dict[tuple[str, str], str] = {}
    for index, (scenario, args) in enumerate(_scenarios(tool, outside).items()):
        problem = _compare(tool, scenario, args, template, tmp_path / f"case-{index}")
        if problem:
            found[(tool, scenario)] = problem
    known = {key: reason for key, reason in KNOWN_MISMATCH.items() if key[0] == tool}
    assert set(found) == set(known), found


# --------------------------------------------------------------------------- #
# The three analyze/apply pairs: the analysis refuses what the apply refuses.
# --------------------------------------------------------------------------- #
def _replay_request(folder: Path, output: Path, *, dry_run: bool, overwrite: bool = False) -> dict[str, Any]:
    source = Path(_doc(folder))
    bundle = folder / "paragraph.hwpxbp"
    if not bundle.exists():
        _call("dump_document_blueprint", {"filename": str(source), "path": _first_paragraph_path(source), "output": str(bundle), "overwrite": True})
    dumped = server.dump_document_blueprint(str(source), path=_first_paragraph_path(source))
    return {
        "request": {
            "schemaVersion": "hwpx.agent-blueprint-replay/v1",
            "bundle": {"filename": str(bundle), "blueprintHash": dumped["blueprintHash"]},
            "target": {"input": str(source), "output": str(output), "overwrite": overwrite},
            "targetParent": "/section[1]",
            "position": {"mode": "append"},
            "mode": "portable",
            "mappingPolicy": {"strict": True},
            "expectedRevision": None,
            "idempotencyKey": None,
            "dryRun": dry_run,
            "quality": "transparent",
            "verificationRequirements": ["package", "reopen", "openSafety"],
        }
    }


@pytest.mark.parametrize("output", ["taken.hwpx", "fresh.hwpx"])
def test_a_replay_dry_run_gives_the_real_replays_answer(output: str, tmp_path: Path) -> None:
    template = _template(tmp_path)
    outcomes = {}
    for dry_run in (True, False):
        folder = _prepare(template, tmp_path / f"replay-{dry_run}", "valid")
        request = _replay_request(folder, folder / output, dry_run=dry_run)
        before = _listing(folder)
        response = _call("replay_document_blueprint", request)
        outcomes[dry_run] = _outcome(response) if isinstance(response, mcp_types.ErrorData) else (
            "ok" if response.root.structuredContent.get("ok", True) else "refused"
        )
        if dry_run or outcomes[dry_run] != "ok":
            assert _listing(folder) == before
    assert outcomes[True] == outcomes[False], outcomes


def _form_template(folder: Path) -> Path:
    from test_form_fill_mcp_e2e import _build_template

    template = folder / "form-template.hwpx"
    _build_template(template)
    return template


def _form_pair(template: Path, destination: Path) -> tuple[Any, Any]:
    from test_form_fill_mcp_e2e import _structured_input

    analysis = _call(
        "analyze_form_fill",
        {"source_filename": str(template), "input_json": _structured_input(), "destination_filename": str(destination)},
    )
    if isinstance(analysis, mcp_types.ErrorData):
        return analysis, None
    applied = _call("apply_form_fill", {"analysis": analysis.root.structuredContent, "confirm": True})
    return analysis, applied


def _old_hwp(path: Path) -> None:
    path.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1") + bytes(504))  # an .hwp already there


@pytest.mark.parametrize("destination", ["fresh.hwpx", "new/fresh.hwpx", "old.hwp"])
def test_a_form_fill_analysis_refuses_what_the_apply_refuses(destination: str, tmp_path: Path) -> None:
    folder = _template(tmp_path)
    template = _form_template(folder)
    target = folder / destination
    if target.suffix == ".hwp":
        _old_hwp(target)
    before = _listing(folder)
    analysis, applied = _form_pair(template, target)

    if isinstance(analysis, mcp_types.ErrorData):
        assert _listing(folder) == before
        return
    assert not isinstance(applied, mcp_types.ErrorData), (analysis.root.structuredContent, applied)


def _formfit(source: Path, destination: Path) -> tuple[Any, Any]:
    from test_audit_formfit_insert_readback import BODY, _baseline

    analysis = _call(
        "analyze_template_formfit",
        {
            "source_filename": str(source),
            "baseline": _baseline(),
            "content": {"body": BODY},
            "destination_filename": str(destination),
        },
    )
    if isinstance(analysis, mcp_types.ErrorData):
        return analysis, None
    applied = _call("apply_template_formfit", {"analysis": analysis.root.structuredContent, "confirm": True})
    return analysis, applied


@pytest.mark.parametrize("destination", ["fresh.hwpx", "taken.hwpx", "old.hwp"])
def test_a_template_formfit_analysis_refuses_what_the_apply_refuses(destination: str, tmp_path: Path) -> None:
    from test_audit_formfit_insert_readback import _template_with_table

    folder = _template(tmp_path)
    source = folder / "formfit-source.hwpx"
    _template_with_table(source)
    target = folder / destination
    if target.suffix == ".hwp":
        _old_hwp(target)
    before = _listing(folder)
    analysis, applied = _formfit(source, target)

    if isinstance(analysis, mcp_types.ErrorData):
        assert _listing(folder) == before
        return
    assert not isinstance(applied, mcp_types.ErrorData), (analysis.root.structuredContent, applied.data)
