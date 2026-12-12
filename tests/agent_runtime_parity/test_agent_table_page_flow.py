"""Agent table nodes read and set how a table flows over page ends (Hancom's 표 속성: 글자처럼 취급,
쪽 경계에서, 제목 줄 자동 반복), and a batch warns about a table Hancom will cut at a page end.

The fixture mirrors a filled form: a table set as a character and set not to split (``NONE``),
filled past one page. Hancom draws it on one page and cuts the rest; it splits once
``treatAsChar`` is off and ``pageSplit`` is ``CELL`` (Mac Hancom, 2026-11-30).
"""

from __future__ import annotations

import hashlib
import inspect
import warnings
from pathlib import Path
from typing import Any

import pytest
from hwpx import HwpxDocument
from hwpx_automation.office.agent import AGENT_BATCH_SCHEMA, HwpxAgentDocument, apply_document_commands
from hwpx_automation.office.agent.catalog import catalog_hash
from hwpx_automation.office.agent.model import NODE_PROPERTY_CATALOG_V1, NODE_PROPERTY_CATALOG_V2

_FLOW = ("treatAsChar", "pageSplit", "repeatHeader", "headerRows")

with HwpxDocument.new() as _doc:
    _CORE_FIXES = "scope" in inspect.signature(_doc.tables.fix_page_overflow).parameters
needs_core_fix = pytest.mark.skipif(not _CORE_FIXES, reason="python-hwpx without scoped table correction")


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
        with warnings.catch_warnings():  # a fixture cut at the page end on purpose: python-hwpx says so
            warnings.simplefilter("ignore", UserWarning)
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


def _cell_path(source: Path) -> tuple[str, str]:
    with HwpxAgentDocument.open(source) as agent:
        table = _table(agent)
        cell = next(r.path for r in agent.records if r.kind == "cell" and r.parent_path.startswith(table.path))
    return table.path, cell


#: A fill that makes the table taller than the page: the rows grow with their lines.
_TALL_TEXT = "\n".join(f"{line}줄" for line in range(200))


@needs_core_fix
def test_batch_makes_a_table_cut_at_the_page_end_run_across_pages(tmp_path: Path) -> None:
    source, filled = tmp_path / "form.hwpx", tmp_path / "filled.hwpx"
    _form(source, rows=4)
    table_path, cell_path = _cell_path(source)
    result = apply_document_commands(_batch(
        source, filled, [{"commandId": "fill", "op": "set", "path": cell_path, "properties": {"text": _TALL_TEXT}}]
    ))
    assert result.ok, result.to_dict()
    report = result.verification_report["tablePageFlow"]
    assert report["findings"] == []
    [fixed] = report["fixed"]
    assert fixed["path"] == table_path
    assert fixed["was"] == {"treatAsChar": True, "pageSplit": "NONE"}
    assert fixed["now"] == {"treatAsChar": False, "pageSplit": "CELL"}
    [command_result] = result.command_results
    assert any("runs across pages" in warning for warning in command_result["warnings"])
    with HwpxAgentDocument.open(filled) as agent:
        summary = _table(agent).summary
    assert (summary["treatAsChar"], summary["pageSplit"]) == (False, "CELL")


def test_without_the_core_fix_the_batch_warns_and_its_suggestion_fixes_the_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hwpx_automation.office.agent.commands as commands

    monkeypatch.setattr(commands, "flow_tables_cut_at_page_end", lambda document: None)  # a core without it
    source, filled, fixed = tmp_path / "form.hwpx", tmp_path / "filled.hwpx", tmp_path / "fixed.hwpx"
    _form(source, rows=4)
    table_path, cell_path = _cell_path(source)
    result = apply_document_commands(_batch(
        source, filled, [{"commandId": "fill", "op": "set", "path": cell_path, "properties": {"text": _TALL_TEXT}}]
    ))
    assert result.ok, result.to_dict()
    report = result.verification_report["tablePageFlow"]
    assert report["fixed"] == []
    [finding] = report["findings"]
    assert finding["path"] == table_path
    assert (finding["treatAsChar"], finding["pageSplit"]) == (True, "NONE")
    assert finding["minHeightMm"] > finding["pageBodyMm"]
    suggested = finding["suggestedCommand"]
    assert suggested == {"op": "set", "path": table_path, "properties": {"treatAsChar": False, "pageSplit": "CELL"}}
    [command_result] = result.command_results
    assert any(table_path in warning for warning in command_result["warnings"])

    repaired = apply_document_commands(_batch(filled, fixed, [{"commandId": "flow", **suggested}]))
    assert repaired.ok, repaired.to_dict()
    assert repaired.verification_report["tablePageFlow"]["findings"] == []
    with HwpxAgentDocument.open(fixed) as agent:
        summary = _table(agent).summary
    assert (summary["treatAsChar"], summary["pageSplit"]) == (False, "CELL")


@needs_core_fix
def test_every_mcp_save_makes_a_cut_table_run_across_pages(tmp_path: Path) -> None:
    from hwpx_automation.quality import save_through_pipeline

    source, output = tmp_path / "form.hwpx", tmp_path / "out.hwpx"
    _form(source, rows=4)
    with HwpxDocument.open(source) as document:
        document.tables.all[0].cell(1, 1).text = _TALL_TEXT
        report = save_through_pipeline(document, output)
    assert any("table-page-overflow-fixed" in warning for warning in report.warnings)
    with HwpxDocument.open(output) as saved:
        table = saved.tables.all[0]
        assert (table.treat_as_char, table.page_split) == (False, "CELL")


def test_a_table_that_fits_gives_no_finding(tmp_path: Path) -> None:
    source, output = tmp_path / "form.hwpx", tmp_path / "out.hwpx"
    _form(source, rows=4)
    with HwpxAgentDocument.open(source) as agent:
        path = _table(agent).path
    result = apply_document_commands(_batch(
        source, output, [{"commandId": "c", "op": "set", "path": path, "properties": {"caption": "표 1"}}]
    ))
    assert result.ok, result.to_dict()
    assert result.verification_report["tablePageFlow"] == {"checked": True, "fixed": [], "findings": []}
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


def _mixed_form(source: Path) -> None:
    """Start with an external hwpxlib table. Only the second table grows during the test."""
    external = Path(__file__).parents[1] / "fixtures/moved/misc/reader_writer__SimpleTable.hwpx"
    with HwpxDocument.open(external) as doc:
        old = doc.tables.all[0]
        old.set_treat_as_char(True)
        old.set_row_height(0, 140000)
        for index in (702, 703):
            new = doc.add_table(2, 2)
            new.element.set("id", str(index))
            new.set_treat_as_char(True)
            new.page_split = "NONE"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            doc.save(source)


def _check_mixed_output(path: Path) -> None:
    with HwpxDocument.open(path) as doc:
        old, grown, small = doc.tables.all
        assert old.treat_as_char
        assert not grown.treat_as_char and grown.page_split == "CELL"
        assert small.treat_as_char and small.page_split == "NONE"
        assert grown.cell(0, 0).text == _TALL_TEXT


@needs_core_fix
def test_mixed_batch_discards_failed_candidate_and_only_fixes_new_overflow(tmp_path: Path) -> None:
    source, out = tmp_path / "in.hwpx", tmp_path / "out.hwpx"
    _mixed_form(source)
    out.write_bytes(b"original")
    with HwpxAgentDocument.open(source) as agent:
        target = [r for r in agent.records if r.kind == "table"][1]
        path = next(r.path for r in agent.records if r.kind == "cell" and r.parent_path.startswith(target.path))
    batch = _batch(source, out, [{"commandId": "fill", "op": "set", "path": path,
                                 "properties": {"text": _TALL_TEXT}}])

    def fail(stage, index):
        if stage == "after_serialize":
            raise RuntimeError("refuse candidate")

    refused = apply_document_commands(batch, fault_injector=fail)
    assert refused.rolled_back and not refused.ok and out.read_bytes() == b"original"
    result = apply_document_commands(batch)
    assert result.ok, result.to_dict()
    report = result.verification_report["tablePageFlow"]
    assert [entry["tableId"] for entry in report["fixed"]] == ["702"]
    assert len(report["findings"]) == 1
    _check_mixed_output(out)


@needs_core_fix
@pytest.mark.parametrize("failure", ["refusal", "write"])
def test_mixed_pipeline_restores_live_references_then_retries(tmp_path: Path, monkeypatch, failure) -> None:
    from hwpx.quality import QualityPolicy, SavePipeline
    from hwpx_automation.office import rendering
    from hwpx_automation.quality import QualityGateError, gate_error_scope, save_through_pipeline

    source, output = tmp_path / "in.hwpx", tmp_path / "out.hwpx"
    _mixed_form(source)
    output.write_bytes(b"original")
    with HwpxDocument.open(source) as doc:
        old, target, small = doc.tables.all
        target.cell(0, 0).text = _TALL_TEXT
        paragraph = target.paragraph.element
        cache = paragraph.makeelement("{http://www.hancom.co.kr/hwpml/2011/paragraph}linesegarray")
        paragraph.append(cache)
        children = list(paragraph)

        def reject(*args, **kwargs):
            assert not target.treat_as_char
            if failure == "write":
                raise OSError("write failed")
            return original(*args, **kwargs)

        original = rendering.save_gate_report
        with gate_error_scope(), monkeypatch.context() as patch:
            patch.setattr(rendering, "hancom_save_pipeline", SavePipeline)
            patch.setattr(rendering, "save_gate_report", reject)
            with pytest.raises(OSError if failure == "write" else QualityGateError):
                save_through_pipeline(doc, output, quality=QualityPolicy.strict())
        assert output.read_bytes() == b"original"
        assert old.treat_as_char and small.treat_as_char
        assert target.treat_as_char and doc.tables.all[1].page_split == "NONE"
        assert list(paragraph) == children
        assert target.cell(0, 0).text == _TALL_TEXT
        report = save_through_pipeline(doc, output)
        assert sum("table-page-overflow-fixed" in w for w in report.warnings) == 1
        assert any("table-taller-than-page" in w for w in report.warnings)
    _check_mixed_output(output)


def test_old_core_never_falls_back_to_fixing_every_table() -> None:
    from types import SimpleNamespace

    from hwpx_automation.upstream import flow_tables_cut_at_page_end

    def fix():
        pytest.fail("unscoped fix")

    assert flow_tables_cut_at_page_end(SimpleNamespace(tables=SimpleNamespace(all=[], fix_page_overflow=fix))) is None


@needs_core_fix
def test_rejected_file_replacement_after_preview_preserves_the_edits(tmp_path, monkeypatch):
    import os

    from hwpx_automation.quality import gate_error_scope, save_through_pipeline

    source = tmp_path / "in.hwpx"
    _mixed_form(source)
    output = tmp_path / "out.hwpx"
    output.write_bytes(b"keep")
    control = tmp_path / "control.hwpx"

    def refuse(_source, _target):
        raise PermissionError(13, "denied")

    with HwpxDocument.open(source) as direct, HwpxDocument.open(source) as doc, gate_error_scope():
        direct.tables[1].cell(0, 0).text = _TALL_TEXT
        expected = save_through_pipeline(direct, control)
        held = doc.tables[1]
        held.cell(0, 0).text = _TALL_TEXT
        doc.to_bytes()
        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", refuse)
            with pytest.raises(OSError) as denied:
                save_through_pipeline(doc, output)
            assert denied.value.code == "save-target-denied"
        assert output.read_bytes() == b"keep"
        assert held.element is doc.tables[1].element and held.treat_as_char
        assert held.cell(0, 0).text == _TALL_TEXT
        actual = save_through_pipeline(doc, output)
        assert actual.warnings == expected.warnings
        _check_mixed_output(output)
        _check_mixed_output(control)
