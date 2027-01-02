# SPDX-License-Identifier: Apache-2.0
"""Cells behind a merge: a row the merge runs through holds fewer cells than the grid has columns."""

from __future__ import annotations

from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.api import analyze_form_fill, apply_form_fill
from hwpx_automation.core.content import set_cell_text, split_cell_in_table


def _form(path: Path) -> Path:
    doc = HwpxDocument.new()
    table = doc.add_table(2, 5)
    table.merge_cells("A1:A2")
    table.merge_cells("C2:E2")
    for row, col, text in ((0, 0, "신청인"), (0, 1, "성명"), (0, 3, "생년월일"), (1, 1, "주소")):
        table.cell(row, col).text = text
    doc.save(path)
    return path


def test_apply_fills_the_cell_analysis_resolved(tmp_path: Path) -> None:
    form, out = _form(tmp_path / "form.hwpx"), tmp_path / "out.hwpx"
    fields = [{"label": "성명", "value": "이가온"}, {"label": "생년월일", "value": "2001. 3. 4."}, {"label": "주소", "value": "합성시 가상로 12"}]
    analysis = analyze_form_fill(source_filename=str(form), destination_filename=str(out), input_json={"fields": fields})
    assert not analysis["mappings"]["unresolved"]
    assert apply_form_fill(analysis=analysis, mask=False)["handoff_status"] == "ready"
    with HwpxDocument.open(out) as doc:
        table = doc.tables[0]
        assert [table.cell(0, 2).text, table.cell(0, 4).text, table.cell(1, 2).text] == ["이가온", "2001. 3. 4.", "합성시 가상로 12"]
        assert [table.cell(0, 0).text, table.cell(1, 1).text] == ["신청인", "주소"]


def test_set_and_split_reach_a_cell_behind_a_merge(tmp_path: Path) -> None:
    with HwpxDocument.open(_form(tmp_path / "form.hwpx")) as doc:
        set_cell_text(doc, 0, 1, 2, "합성시")
        assert doc.tables[0].cell(1, 2).text == "합성시"
        with pytest.raises(ValueError, match="col"):
            set_cell_text(doc, 0, 1, 5, "없는 열")
        assert split_cell_in_table(doc, 0, 1, 2) == {"rowSpan": 1, "colSpan": 3}


def test_the_text_before_is_that_of_the_filled_cell(tmp_path: Path) -> None:
    form, out = tmp_path / "form.hwpx", tmp_path / "out.hwpx"
    doc = HwpxDocument.new()
    table = doc.add_table(2, 5)
    table.merge_cells("A1:A2")
    table.cell(1, 1).text, table.cell(1, 3).text = "주소", "전화"
    doc.save(form)
    analysis = analyze_form_fill(source_filename=str(form), destination_filename=str(out), input_json={"fields": [{"label": "주소", "value": "합성시"}]})
    assert "'before_text': ''" in str(apply_form_fill(analysis=analysis, mask=False))
