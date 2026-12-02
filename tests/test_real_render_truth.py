"""087: what the engine says must match what Hancom draws.

* render_preview says its page count is an estimate and how to get Hancom's (a filled form came out at
  10 pages in the preview and 8 in Hancom, 2026-12-01); render_health without a queue says the same.
* A form whose legend reads 「예시안(청색) 지우고 작성」 has its blue example text found when it is left.
* A filled cell whose paragraph shape is an outline one gets a number (가), 1)) in Hancom only: every
  write says so, and agent-command v2 reads ``listHead`` and takes it away.
"""

from __future__ import annotations

import hashlib
import warnings
from pathlib import Path
from typing import Any

from hwpx import HwpxDocument
from hwpx_automation.office.agent import AGENT_BATCH_SCHEMA, HwpxAgentDocument, apply_document_commands
from hwpx_automation.office.form_fill.fill_residue import inspect_fill_residue
from hwpx_automation.office.form_fill.guidance import scan_form_guidance
from hwpx_automation.ops_services.preview_export import PAGE_COUNT_IS_ESTIMATE
from hwpx_automation.upstream import numbered_fill_targets
from hwpx_automation.workflow.rendering import NullRenderClientV2

_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def _laid_out(paragraph: Any) -> None:
    """Give *paragraph* a line layout cache, as Hancom saves every paragraph."""

    array = paragraph.element.makeelement(f"{_HP}linesegarray", {})
    array.append(array.makeelement(f"{_HP}lineseg", {"textpos": "0", "vertpos": "0", "vertsize": "1000",
                                                      "textheight": "1000", "baseline": "850", "spacing": "600",
                                                      "horzpos": "0", "horzsize": "42520", "flags": "393216"}))
    paragraph.element.append(array)


def _numbered_form(path: Path, *, numbered: bool = True) -> None:
    with HwpxDocument.new() as document:
        _laid_out(document.add_paragraph("[표지 서식Ⅰ]"))
        table = document.add_table(1, 2)
        table.cell(0, 0).text = "주소"
        table.cell(0, 1).text = "수원"
        if numbered:
            table.cell(0, 1).paragraphs[0].outline_level = 4  # Hancom draws 가) before it
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            document.save(path)


def test_render_preview_says_its_page_count_is_an_estimate() -> None:
    assert "page-count-is-estimate" in PAGE_COUNT_IS_ESTIMATE and "hwpx render-pdf" in PAGE_COUNT_IS_ESTIMATE
    from hwpx_automation.preview_output_models import RenderPreviewOutput

    assert RenderPreviewOutput.model_fields["page_count_authority"].alias == "pageCountAuthority"


def test_render_health_without_a_queue_points_at_hancom_rendering() -> None:
    health = NullRenderClientV2().capabilities()
    assert health["degradedReason"] == "NOT_CONFIGURED"
    assert "hwpx render-pdf" in health["hint"]


def _blue_example_form(path: Path, *, keep_example: bool, recolor: bool = False) -> None:
    with HwpxDocument.new() as document:
        document.add_paragraph("폰트 크기 및 줄 간격 변경 금지/ 예시안(청색) 지우고 작성하여 제출 요망")
        heading = document.add_paragraph("")
        if keep_example:
            heading.add_run("[내지 서식]").set_format(color="#000000" if recolor else "#0000FF")
        document.add_paragraph("본문입니다")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            document.save(path)


def test_the_example_colour_legend_is_read_and_its_text_left_in_colour_is_an_error(tmp_path: Path) -> None:
    blank, produced, cleaned = tmp_path / "blank.hwpx", tmp_path / "produced.hwpx", tmp_path / "cleaned.hwpx"
    _blue_example_form(blank, keep_example=True)
    _blue_example_form(produced, keep_example=True)
    _blue_example_form(cleaned, keep_example=False)
    [binding] = scan_form_guidance(blank).legend
    assert (binding.family, binding.action) == ("blue", "delete")
    left = inspect_fill_residue(produced, blank)
    assert [(f.kind, f.severity, f.text_preview) for f in left.errors] == [("delete_color_residue", "error", "[내지 서식]")]
    assert inspect_fill_residue(cleaned, blank).errors == []


def test_example_text_kept_in_another_colour_is_left_to_review(tmp_path: Path) -> None:
    blank, produced = tmp_path / "blank.hwpx", tmp_path / "produced.hwpx"
    _blue_example_form(blank, keep_example=True)
    _blue_example_form(produced, keep_example=True, recolor=True)
    report = inspect_fill_residue(produced, blank)
    assert report.errors == []
    assert [(f.kind, f.severity) for f in report.needs_review] == [("delete_color_residue", "needs_review")]


def test_coloured_text_of_a_form_without_a_legend_left_in_its_colour_is_left_to_review(tmp_path: Path) -> None:
    blank, produced = tmp_path / "blank.hwpx", tmp_path / "produced.hwpx"
    for path in (blank, produced):
        with HwpxDocument.new() as document:
            document.add_paragraph("").add_run("(작성 예시)").set_format(color="#FF0000")
            document.save(path)
    report = inspect_fill_residue(produced, blank)
    assert [(f.kind, f.text_preview) for f in report.needs_review] == [("colored_example_residue", "(작성 예시)")]


def test_a_filled_numbered_cell_is_found_and_a_plain_one_is_not(tmp_path: Path) -> None:
    numbered, plain = tmp_path / "numbered.hwpx", tmp_path / "plain.hwpx"
    _numbered_form(numbered)
    _numbered_form(plain, numbered=False)
    [entry] = numbered_fill_targets(HwpxDocument.open(numbered))
    assert (entry["text"], entry["head"], entry["level"]) == ("수원", "outline", 4)
    assert numbered_fill_targets(HwpxDocument.open(plain)) == []


def _revision(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _batch(source: Path, output: Path, commands: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schemaVersion": AGENT_BATCH_SCHEMA,
        "input": {"filename": str(source)},
        "output": {"filename": str(output), "overwrite": True},
        "commands": commands,
        "expectedRevision": _revision(source),
        "idempotencyKey": None,
        "dryRun": False,
        "quality": "transparent",
        "verificationRequirements": ["package", "reopen", "openSafety", "semanticDiff", "bytePreservation"],
    }


def _cell_paragraph(path: Path, text: str) -> Any:
    view = HwpxAgentDocument.open(path)
    return next(r for r in view.records if r.kind == "paragraph" and r.summary.get("text") == text and "/cell" in r.path)


def test_agent_reads_the_list_head_warns_when_it_fills_such_a_cell_and_takes_the_head_away(tmp_path: Path) -> None:
    source, filled, cleared = tmp_path / "form.hwpx", tmp_path / "filled.hwpx", tmp_path / "cleared.hwpx"
    _numbered_form(source)
    record = _cell_paragraph(source, "수원")
    assert record.summary["listHead"] == "outline"

    result = apply_document_commands(_batch(source, filled, [
        {"commandId": "fill", "op": "set", "path": record.path, "properties": {"text": "광교"}},
    ]))
    assert result.ok, result.to_dict()
    [found] = result.verification_report["numberedFillTargets"]
    assert found["suggestedCommand"] == {"op": "set", "path": found["path"], "properties": {"listHead": "none"}}
    assert any("fill-target-numbered" in w for w in result.command_results[0]["warnings"])

    result = apply_document_commands(_batch(filled, cleared, [{"commandId": "clear", **found["suggestedCommand"]}]))
    assert result.ok, result.to_dict()
    assert result.verification_report["numberedFillTargets"] == []
    assert _cell_paragraph(cleared, "광교").summary["listHead"] == "none"


def test_agent_refuses_a_list_head_other_than_none(tmp_path: Path) -> None:
    source = tmp_path / "form.hwpx"
    _numbered_form(source)
    record = _cell_paragraph(source, "수원")
    result = apply_document_commands(_batch(source, tmp_path / "out.hwpx", [
        {"commandId": "bad", "op": "set", "path": record.path, "properties": {"listHead": "number"}},
    ]))
    assert not result.ok
