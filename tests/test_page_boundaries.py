# SPDX-License-Identifier: Apache-2.0
"""What a newly made document leaves at the foot of a page."""
from __future__ import annotations

from typing import Any

import pytest
from hwpx import HwpxDocument
from hwpx.experimental import estimate_layout
from hwpx.form_fit import estimate_text_width

from hwpx_automation.markdown import from_markdown
from hwpx_automation.markdown._import import settle_long_tables
from hwpx_automation.office.authoring import create_document_from_plan


def _plan(*blocks: dict[str, Any], **extra: Any) -> HwpxDocument:
    return create_document_from_plan(
        {"schemaVersion": "hwpx.document_plan.v1", "title": "시험 문서", "blocks": list(blocks), **extra})


def _table_block(rows: int) -> dict[str, Any]:
    return {"type": "table", "caption": "추진 일정", "columns": [{"key": "a", "label": "시기"}, {"key": "b", "label": "내용"}],
            "rows": [{"a": f"{index}월", "b": "점검"} for index in range(rows)]}


def _paragraph(document: HwpxDocument, text: str) -> Any:
    return next(item for item in document.sections[0].paragraphs if item.text.strip() == text)


def test_plan_heading_and_table_caption_stay_with_what_follows() -> None:
    document = _plan({"type": "heading", "level": 1, "text": "추진 배경"}, _table_block(3),
                     {"type": "paragraph", "text": "맺는 글"})
    assert _paragraph(document, "추진 배경").keep_with_next
    assert _paragraph(document, "추진 일정").keep_with_next
    assert not _paragraph(document, "맺는 글").keep_with_next


@pytest.mark.parametrize(("rows", "whole"), [(4, True), (40, False)])
def test_only_a_long_table_runs_across_pages(rows: int, whole: bool) -> None:
    planned = _plan(_table_block(rows)).tables.all[-1]
    written = from_markdown("# 표\n\n|시기|내용|\n|-|-|\n" + "|3월|점검|\n" * rows).tables.all[-1]
    assert (planned.treat_as_char, written.treat_as_char) == (whole, whole)


MANY = ("번호", "사업명", "담당부서", "추진시기", "예산(천원)", "대상", "비고", "성과지표", "확인방법")
MANY_ROW = ("1", "디지털 기반 교육혁신 선도학교 운영", "교육혁신정책과", "2026. 3.~12.", "12,500", "교원 및 학생", "상반기 점검",
            "참여율 80%", "설문조사")


def _many(columns: int) -> Any:
    def line(cells: tuple[str, ...]) -> str:
        return "|" + "|".join(cells[:columns]) + "|\n"

    return from_markdown("# 표\n\n" + line(MANY) + "|" + "-|" * columns + "\n" + line(MANY_ROW)).tables.all[-1]


def test_a_table_of_many_columns_keeps_its_words_whole() -> None:
    table = _many(len(MANY))
    size = table.cell(1, 0).paragraphs[0].runs[-1].size
    assert 9 <= size < 12
    widths = table.column_widths
    for column, texts in enumerate(zip(MANY, MANY_ROW)):
        for word in " ".join(texts).split():
            assert estimate_text_width(word, size) <= widths[column], (word, widths[column])
    assert {run.size for row in table.rows for cell in row.cells for paragraph in cell.paragraphs
            for run in paragraph.runs if run.text} == {size}


def test_a_table_of_five_columns_keeps_its_text_size() -> None:
    assert _many(5).cell(1, 0).paragraphs[0].runs[-1].size == 12


def _designed(*blocks: dict[str, Any]) -> HwpxDocument:
    return _plan(*blocks, design={"palette": "ink_blue"})


BARS = {"type": "comparison", "title": "목표 대비", "unit": "명",
        "items": [{"label": f"항목{index}", "target": 10, "actual": 8} for index in range(4)]}
CALLOUT = {"type": "callout", "title": "알림", "text": "알림 글"}


def test_designed_title_and_unit_line_stay_with_their_table() -> None:
    document = _designed(BARS)
    paragraphs = list(document.sections[0].paragraphs)
    title = next(index for index, item in enumerate(paragraphs) if item.text.strip() == "목표 대비")
    table = next(index for index in range(title, len(paragraphs)) if paragraphs[index].tables)
    assert all(item.keep_with_next for item in paragraphs[title:table])


def test_designed_document_ends_with_its_last_block_not_a_spacer() -> None:
    document = _designed({"type": "paragraph", "text": "앞글"}, CALLOUT)
    last = document.sections[0].paragraphs[-1]
    assert last.tables, "a spacer after the last box can end up alone on an empty page"


def test_spacer_is_not_written_before_a_page_break() -> None:
    document = _designed(CALLOUT, {"type": "page_break"}, {"type": "paragraph", "text": "뒷글"})
    paragraphs = list(document.sections[0].paragraphs)
    box = next(index for index, item in enumerate(paragraphs) if item.tables and "알림 글" in item.tables[0].cell(0, 0).text)
    assert paragraphs[box + 1].page_break


@pytest.mark.parametrize(("rows", "whole"), [(3, True), (20, False)])
def test_a_long_designed_table_runs_across_pages(rows: int, whole: bool) -> None:
    document = _designed({"type": "table", "header": ["가", "나"], "rows": [[f"항목 {index}", "값"] for index in range(rows)]})
    assert document.tables.all[-1].treat_as_char is whole


def test_designed_body_breaks_between_words_and_cells_between_letters() -> None:
    document = _designed({"type": "paragraph", "text": "본문"}, {"type": "table", "header": ["가"], "rows": [["값"]]})

    def breaks(paragraph: Any) -> str:
        return document.oxml.paragraph_property(paragraph.para_pr_id_ref).break_setting.break_non_latin_word

    assert breaks(_paragraph(document, "본문")) == "BREAK_WORD"
    assert breaks(document.tables.all[-1].cell(1, 0).paragraphs[0]) == "KEEP_WORD"


def test_a_long_table_leaves_no_lone_title_or_header_at_the_foot_of_a_page() -> None:
    whole = 0
    for lead in range(16, 34):
        document = _plan(*({"type": "paragraph", "text": "채우는 문단입니다."} for _ in range(lead)), _table_block(20))
        placed = estimate_layout(document).tables[-1]
        rows = [row for row in placed.rows if not row.repeated]
        assert sum(row.page == rows[0].page for row in rows) >= 3, lead
        whole += document.tables.all[-1].treat_as_char
    assert 0 < whole < 18  # most still run across the page


def test_short_words_stay_whole_when_not_every_word_fits() -> None:
    header = [*MANY, "협조기관", "후속조치사항", "누적집행액"]
    row = [*MANY_ROW, "교육지원청", "결과보고서 제출", "10,000"]
    table = from_markdown("# 표\n\n|" + "|".join(header) + "|\n|" + "-|" * 12 + "\n|" + "|".join(row) + "|\n").tables.all[-1]
    assert table.cell(1, 0).paragraphs[0].runs[-1].size == 9
    for column in (0, 5):  # 번호, 대상
        assert all(estimate_text_width(word, 9) + 1020 <= table.column_widths[column] + 1
                   for word in f"{header[column]} {row[column]}".split())


def test_a_table_inside_a_cell_does_not_stop_the_settling() -> None:
    document = HwpxDocument.new()
    document.add_table(1, 1).cell(0, 0).add_table(2, 2)
    settle_long_tables(document)
    assert document.tables.all[0].treat_as_char
