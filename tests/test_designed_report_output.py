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


@pytest.mark.parametrize("layout", ["institutional", "policy"])
@pytest.mark.parametrize("fonts,expected", [("hancom_formal", "함초롬바탕"), ("hancom_sans", "함초롬돋움")])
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


def test_paragraphs_that_hold_tables_or_shapes_do_not_use_fixed_line_spacing(tmp_path):
    """Hancom does not grow a FIXED line around an inline table or shape, so the
    text after it is drawn over the object. The showcase plan uses every block."""
    import json
    import re
    import zipfile
    from pathlib import Path

    showcase = Path(__file__).resolve().parents[1] / "examples" / "design_showcase"
    for name in ("plan.json", "report.json"):
        path = tmp_path / name.replace(".json", ".hwpx")
        data = json.loads((showcase / name).read_text(encoding="utf-8"))
        assert create_document_from_plan(data).save(path).ok
        with zipfile.ZipFile(path) as archive:
            header = archive.read("Contents/header.xml").decode("utf-8")
            sections = [archive.read(n).decode("utf-8") for n in archive.namelist()
                        if re.fullmatch(r"Contents/section\d+\.xml", n)]
        spacing = {
            match.group(1): set(re.findall(r'<hh:lineSpacing type="(\w+)"', match.group(2)))
            for match in re.finditer(r'<hh:paraPr id="(\d+)"(.*?)</hh:paraPr>', header, re.DOTALL)
        }
        hosts = set()
        for xml in sections:
            # A host paragraph's own runs (before any nested sub-list) carry the object.
            for match in re.finditer(r'<hp:p [^>]*paraPrIDRef="(\d+)"[^>]*><hp:run[^>]*>(?:<hp:t/>|</hp:run><hp:run[^>]*>)*'
                                     r'(?:<hp:t/></hp:run><hp:run[^>]*>)?<hp:(tbl|rect|line)\b', xml):
                hosts.add(match.group(1))
        assert hosts, name
        assert all("FIXED" not in spacing[host] for host in hosts), (name, {h: spacing[h] for h in hosts})
