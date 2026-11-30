"""Agent table nodes read and set how a table flows over page ends (Hancom's 표 속성: 글자처럼 취급,
쪽 경계에서, 제목 줄 자동 반복), and a batch warns about a table Hancom will cut at a page end.

The fixture mirrors a filled form: a table set as a character and set not to split (``NONE``),
filled past one page. Hancom draws it on one page and cuts the rest; it splits once
``treatAsChar`` is off and ``pageSplit`` is ``CELL`` (Mac Hancom, 2026-11-30).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from hwpx import HwpxDocument
from hwpx_automation.office.agent import AGENT_BATCH_SCHEMA, HwpxAgentDocument, apply_document_commands
from hwpx_automation.office.agent.catalog import catalog_hash
from hwpx_automation.office.agent.model import NODE_PROPERTY_CATALOG_V1, NODE_PROPERTY_CATALOG_V2

_FLOW = ("treatAsChar", "pageSplit", "repeatHeader", "headerRows")


def _revision(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _batch(source: Path, output: Path, commands: list[dict[str, Any]], *, dry_run: bool = False) -> dict[str, Any]:
    return {
        "schemaVersion": AGENT_BATCH_SCHEMA,
        "input": {"filename": str(source)},
        "output": {"filename": str(output), "overwrite": True},
        "commands": commands,
        "expectedRevision": _revision(source),
        "idempotencyKey": None,
        "dryRun": dry_run,
        "quality": "transparent",
        "verificationRequirements": ["package", "reopen", "openSafety", "semanticDiff", "bytePreservation"],
    }


def _form(path: Path, *, rows: int = 30, row_height: int = 3600, page_split: str = "NONE") -> None:
    with HwpxDocument.new() as document:
        document.add_paragraph("신청서")
        table = document.add_table(rows, 2, height=rows * row_height)
        table.set_treat_as_char(True)  # python-hwpx 7.0.x API: this suite runs on the published floor too
        table.page_split = page_split
        table.element.set("id", "701")
        for row in range(rows):
            table.set_cell_text(row, 0, f"{row}행")
        document.save(path)


def _table(agent: HwpxAgentDocument):
    return next(record for record in agent.records if record.kind == "table")


def test_v2_catalog_reads_and_sets_page_flow_while_v1_stays_frozen() -> None:
    for name in _FLOW:
        assert name in NODE_PROPERTY_CATALOG_V2["table"]["readable"]
        assert name in NODE_PROPERTY_CATALOG_V2["table"]["editable"]
        assert name not in NODE_PROPERTY_CATALOG_V1["table"]["readable"]
    assert catalog_hash(1) != catalog_hash(2)


def test_table_node_reports_its_page_flow(tmp_path: Path) -> None:
    source = tmp_path / "form.hwpx"
    _form(source)
    with HwpxAgentDocument.open(source) as agent:
        summary = _table(agent).summary
    assert (summary["treatAsChar"], summary["pageSplit"], summary["repeatHeader"], summary["headerRows"]) == (
        True, "NONE", False, 0)


def test_batch_warns_about_a_table_cut_at_the_page_end_and_its_suggestion_fixes_it(tmp_path: Path) -> None:
    source, filled, fixed = tmp_path / "form.hwpx", tmp_path / "filled.hwpx", tmp_path / "fixed.hwpx"
    _form(source, rows=4)
    with HwpxAgentDocument.open(source) as agent:
        table = _table(agent)
        cell_path = next(r.path for r in agent.records if r.kind == "cell" and r.parent_path.startswith(table.path))
    # A fill that makes the table taller than the page: the rows grow with their lines.
    filled_text = "\n".join(f"{line}줄" for line in range(200))
    result = apply_document_commands(_batch(
        source, filled, [{"commandId": "fill", "op": "set", "path": cell_path, "properties": {"text": filled_text}}]
    ))
    assert result.ok, result.to_dict()
    report = result.verification_report["tablePageFlow"]
    [finding] = report["findings"]
    assert finding["path"] == table.path
    assert (finding["treatAsChar"], finding["pageSplit"]) == (True, "NONE")
    assert finding["minHeightMm"] > finding["pageBodyMm"]
    suggested = finding["suggestedCommand"]
    assert suggested == {"op": "set", "path": table.path, "properties": {"treatAsChar": False, "pageSplit": "CELL"}}
    [command_result] = result.command_results
    assert any(table.path in warning for warning in command_result["warnings"])

    repaired = apply_document_commands(_batch(filled, fixed, [{"commandId": "flow", **suggested}]))
    assert repaired.ok, repaired.to_dict()
    assert repaired.verification_report["tablePageFlow"]["findings"] == []
    with HwpxAgentDocument.open(fixed) as agent:
        summary = _table(agent).summary
    assert (summary["treatAsChar"], summary["pageSplit"]) == (False, "CELL")


def test_a_table_that_fits_gives_no_finding(tmp_path: Path) -> None:
    source, output = tmp_path / "form.hwpx", tmp_path / "out.hwpx"
    _form(source, rows=4)
    with HwpxAgentDocument.open(source) as agent:
        path = _table(agent).path
    result = apply_document_commands(_batch(
        source, output, [{"commandId": "c", "op": "set", "path": path, "properties": {"caption": "표 1"}}]
    ))
    assert result.ok, result.to_dict()
    assert result.verification_report["tablePageFlow"] == {"checked": True, "findings": []}
    assert result.command_results[0]["warnings"] == []


def test_set_and_add_take_the_page_flow_settings(tmp_path: Path) -> None:
    source, output = tmp_path / "form.hwpx", tmp_path / "out.hwpx"
    _form(source, rows=4)
    with HwpxAgentDocument.open(source) as agent:
        table = _table(agent)
        paragraph = table.parent_path
    result = apply_document_commands(_batch(source, output, [
        {"commandId": "set", "op": "set", "path": table.path,
         "properties": {"treatAsChar": False, "pageSplit": "table", "headerRows": 1}},
        {"commandId": "add", "op": "add", "parent": paragraph, "kind": "table",
         "properties": {"rowCount": 3, "columnCount": 2, "pageSplit": "NONE", "repeatHeader": True}},
    ]))
    assert result.ok, result.to_dict()
    with HwpxAgentDocument.open(output) as agent:
        first, second = [record.summary for record in agent.records if record.kind == "table"]
    assert (first["treatAsChar"], first["pageSplit"], first["headerRows"], first["repeatHeader"]) == (
        False, "TABLE", 1, True)
    assert (second["pageSplit"], second["repeatHeader"], second["headerRows"]) == ("NONE", True, 0)


@pytest.mark.parametrize(
    ("properties", "code"),
    [
        ({"treatAsChar": "no"}, "invalid_syntax"),
        ({"pageSplit": "ROW"}, "invalid_syntax"),
        ({"headerRows": -1}, "invalid_syntax"),
        ({"headerRows": 9}, "unsupported_content"),  # more than the table's rows: python-hwpx refuses it
    ],
)
def test_bad_page_flow_values_are_refused_and_nothing_is_written(
    tmp_path: Path, properties: dict[str, Any], code: str
) -> None:
    source, output = tmp_path / "form.hwpx", tmp_path / "out.hwpx"
    _form(source, rows=4)
    with HwpxAgentDocument.open(source) as agent:
        path = _table(agent).path
    result = apply_document_commands(_batch(
        source, output, [{"commandId": "c", "op": "set", "path": path, "properties": properties}]
    ))
    assert not result.ok
    assert result.error is not None and result.error.code == code
    assert not output.exists()
