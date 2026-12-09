# SPDX-License-Identifier: Apache-2.0
"""Output invariants for the opt-in report design path, using synthetic data."""
from copy import deepcopy

import pytest

from hwpx import HwpxDocument
from hwpx_automation.office.authoring import create_document_from_plan
from hwpx_automation.office.authoring.report_design import get_palette


def plan(*blocks, **design):
    return {"schemaVersion": "hwpx.document_plan.v1", "title": "가상 보고서", "design": design, "blocks": list(blocks)}


@pytest.mark.parametrize("palette", ["ink_blue", "teal", "mono"])
def test_gantt_cells_follow_months_and_palette_after_reopen(tmp_path, palette):
    data = plan({"type": "gantt", "year": 2027, "rows": [
        {"label": "가상 작업", "start": 3, "end": 5, "checkpoints": [5]},
    ]}, palette=palette)
    doc = create_document_from_plan(data)
    path = tmp_path / "gantt.hwpx"
    assert doc.save(path).ok
    reopened = HwpxDocument.open(path)
    assert reopened.validate().ok
    table = next(t for t in reopened.tables if t.column_count == 13)
    for month in range(1, 13):
        cell = table.cell(2, month)
        color = reopened.styles.border_fill(cell.border_fill_id_ref).fill
        assert color == (get_palette(palette).series[0] if 3 <= month <= 5 else None)
        assert cell.text == ("◆" if month == 5 else "")


@pytest.mark.parametrize("layout", ["standard", "brief"])
@pytest.mark.parametrize("fonts,expected", [("hancom_serif", "함초롬바탕"), ("hancom_sans", "함초롬돋움")])
def test_body_font_selection_preserves_content_and_input(layout, fonts, expected):
    data = plan({"type": "paragraph", "text": "바꿀 수 있는 본문"}, layout=layout, font_pack=fonts)
    before = deepcopy(data)
    doc = create_document_from_plan(data)
    paragraph = next(p for p in doc.paragraphs if p.text == "바꿀 수 있는 본문")
    assert paragraph.runs[-1].font == expected
    assert data == before
    assert doc.validate().ok


def test_budget_uses_input_totals_and_preserves_small_amounts():
    data = plan({"type": "budget", "items": [
        {"label": "항목 A", "basis": "가상 산출", "planned": 3000050, "spent": 2000000},
        {"label": "항목 B", "basis": "가상 산출", "planned": 1999950, "spent": 1000000},
    ]})
    doc = create_document_from_plan(data)
    text = doc.text.plain()
    assert "300.005" in text
    assert "199.995" in text
    assert "집행률 60.0%" in text
    assert "잔액 200만 원" in text
    table = next(t for t in doc.tables if t.column_count == 4)
    assert table.cell(3, 2).text == "500"
    assert table.cell(3, 3).text == "300"


def test_native_comparison_shapes_are_proportional_and_zero_is_visible():
    doc = create_document_from_plan(plan({"type": "comparison", "unit": "분", "items": [
        {"label": "작업 A", "target": 28, "actual": 20},
        {"label": "작업 B", "target": 34, "actual": 0},
    ]}))
    shapes = [s for place in doc.text.iter_paragraphs() for s in place.paragraph.shapes
              if s.shape_type == "rect"]
    assert len(shapes) == 3  # Zero remains a visible label, not a false positive bar.
    assert shapes[1].width / shapes[0].width == pytest.approx(20 / 28, rel=0.001)
    assert shapes[2].width / shapes[0].width == pytest.approx(34 / 28, rel=0.001)
    assert "\t0" in doc.text.plain()


def test_caption_role_uses_smaller_type_without_losing_text():
    doc = create_document_from_plan(plan(
        {"type": "paragraph", "text": "일반 본문"},
        {"type": "paragraph", "text": "자료: 가상 예시", "role": "caption"},
    ))
    body = next(p for p in doc.paragraphs if p.text == "일반 본문")
    caption = next(p for p in doc.paragraphs if p.text == "자료: 가상 예시")
    assert caption.runs[-1].size < body.runs[-1].size
    assert caption.runs[-1].font == "함초롬돋움"


def test_paragraphs_that_hold_tables_or_shapes_use_single_percent_line_spacing(tmp_path):
    """Hancom does not grow a FIXED line around an inline table or shape, so the
    text after it is drawn over the object. Every object-hosting paragraph must
    use 100% PERCENT spacing in both the HwpUnitChar case and the default branch
    of its paraPr. The showcase plans use every block type."""
    import json
    import zipfile
    from pathlib import Path
    from xml.etree import ElementTree as ET

    hp = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"
    hh = "{http://www.hancom.co.kr/hwpml/2011/head}"
    showcase = Path(__file__).resolve().parents[1] / "examples" / "design_showcase"
    for name in ("plan.json", "report.json"):
        path = tmp_path / name.replace(".json", ".hwpx")
        data = json.loads((showcase / name).read_text(encoding="utf-8"))
        if name == "report.json":  # its budget totals are {budget.*} marks that the example's build.py fills
            import importlib.util
            spec = importlib.util.spec_from_file_location("design_showcase_build", showcase / "build.py")
            build = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(build)
            data = build.fill_budget_figures(data)
        assert create_document_from_plan(data).save(path).ok
        with zipfile.ZipFile(path) as archive:
            header = ET.fromstring(archive.read("Contents/header.xml"))
            sections = [ET.fromstring(archive.read(n)) for n in archive.namelist()
                        if n.startswith("Contents/section") and n.endswith(".xml")]
        para_prs = {node.get("id"): node for node in header.iter(f"{hh}paraPr")}
        hosts = {
            paragraph.get("paraPrIDRef")
            for section in sections
            for paragraph in section.iter(f"{hp}p")
            # The paragraph's own runs carry the object (nested cell text is a separate hp:p).
            if any(run.find(f"{hp}{kind}") is not None
                   for run in paragraph.findall(f"{hp}run") for kind in ("tbl", "rect", "line"))
        }
        assert hosts, name
        for host in hosts:
            switch = para_prs[host].find(f"{hp}switch")
            assert switch is not None, (name, host)
            for branch in ("case", "default"):
                spacing = switch.find(f"{hp}{branch}/{hh}lineSpacing")
                assert spacing is not None, (name, host, branch)
                assert (spacing.get("type"), spacing.get("value")) == ("PERCENT", "100"), (name, host, branch)


@pytest.mark.parametrize("blocks, expected", [
    pytest.param(["p", "break"], 1, id="trailing"),
    pytest.param(["p", "break", "break", "p"], 2, id="consecutive"),
    pytest.param(["p", "break", "p", "break", "break"], 3, id="consecutive-trailing"),
    pytest.param(["break", "p"], 1, id="leading"),
])
def test_every_requested_page_break_is_a_page_break_paragraph(tmp_path, blocks, expected):
    from hwpx_automation.office.authoring import inspect_document_authoring_quality

    data = plan(*({"type": "page_break"} if kind == "break" else {"type": "paragraph", "text": "본문"}
                  for kind in blocks))
    path = tmp_path / "breaks.hwpx"
    assert create_document_from_plan(data).save(path).ok
    with HwpxDocument.open(path) as document:
        assert sum(1 for paragraph in document.paragraphs if paragraph.page_break) == expected
        quality = inspect_document_authoring_quality(document, plan=data)
    assert not any("page_break" in gap for gap in quality["gaps"]), quality["gaps"]
