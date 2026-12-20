# SPDX-License-Identifier: Apache-2.0
"""Page-fit candidates for a newly generated document (#367)."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.page_fit import check_page_fit
from hwpx_automation.page_fit_candidates import find_short_tail_lines, fit_new_document, main


_PLANS: dict[tuple, bytes] = {}


def _write_plan(path: Path, count: int, after: float, line_spacing: int | None, break_before: int | None) -> None:
    document = HwpxDocument.new()
    for index in range(count):
        paragraph = document.add_paragraph(f"{index + 1}. 추진 내용입니다. 학생 {index + 10}명이 참여한다.")
        paragraph.spacing_after_pt = after
        if line_spacing is not None:
            paragraph.line_spacing = line_spacing
        if break_before is not None and index == break_before:
            paragraph.page_break_before = True
    document.save(path)


def _plan(tmp_path: Path, *, spill_pages: int = 3, after: float = 6.0, line_spacing: int | None = None,
          break_before: int | None = None, name: str = "plan.hwpx") -> Path:
    """본문이 *spill_pages* 쪽째에 한 줄만 넘어가는 계획서."""

    path = tmp_path / name
    key = (spill_pages, after, line_spacing, break_before)
    if key not in _PLANS:
        low, high = 1, 400  # 쪽 수가 spill_pages 가 되는 가장 적은 문단 수를 찾는다
        while low < high:
            middle = (low + high) // 2
            _write_plan(path, middle, after, line_spacing, break_before)
            if (check_page_fit(path).page_count or 0) >= spill_pages:
                high = middle
            else:
                low = middle + 1
        _write_plan(path, low, after, line_spacing, break_before)
        report = check_page_fit(path)
        assert report.page_count == spill_pages and report.last_page_lines == 1
        _PLANS[key] = path.read_bytes()
    path.write_bytes(_PLANS[key])
    return path


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _text(path: Path) -> str:
    document = HwpxDocument.open(path)
    try:
        return document.text.plain()
    finally:
        document.close()


def test_one_spilled_line_is_pulled_back_within_the_allowed_paragraph_spacing(tmp_path: Path) -> None:
    source = _plan(tmp_path)
    before = _digest(source)
    output = tmp_path / "fitted.hwpx"
    result = fit_new_document(source, output, max_pages=2, paragraph_spacing_floor=0.5)

    assert result.status == "adjusted" and result.ok and result.chosen == 1
    assert result.original["pageCount"] == 3 and result.original["lastPageLines"] == 1
    chosen = result.candidates[-1]
    assert chosen.accepted and chosen.summary["pageCount"] == 2 and chosen.new_findings == ()
    assert _digest(source) == before                      # 첫 산출물은 그대로
    assert check_page_fit(output, max_pages=2).ok
    assert _text(output) == _text(source)                 # 글과 숫자는 그대로

    fitted = HwpxDocument.open(output)
    spacings = {paragraph.spacing_after_pt for paragraph in fitted.paragraphs if paragraph.text}
    assert spacings and all(3.0 <= value < 6.0 for value in spacings)   # 허용한 범위 안


def test_the_result_says_it_compared_estimates_not_hancom(tmp_path: Path) -> None:
    result = fit_new_document(_plan(tmp_path), max_pages=2, paragraph_spacing_floor=0.5)
    payload = result.to_dict()
    assert payload["measurement"] == "layout_estimate" and payload["hancomMeasured"] is False
    assert payload["sourceModified"] is False and payload["output"] is None    # 쓸 곳을 주지 않으면 비교만
    assert "추정" in payload["warnings"][0]
    assert payload["candidates"][0]["basis"] == "layout_estimate"
    assert set(payload["candidates"][0]) >= {"pageCount", "lastPageFillRatio", "strandedHeadings", "newFindings"}


def test_line_spacing_is_reduced_only_down_to_the_floor(tmp_path: Path) -> None:
    source = _plan(tmp_path, after=0.0)
    output = tmp_path / "fitted.hwpx"
    result = fit_new_document(source, output, max_pages=2, line_spacing_floor=150)
    assert result.status == "adjusted"
    fitted = HwpxDocument.open(output)
    values = {paragraph.line_spacing.value for paragraph in fitted.paragraphs if paragraph.text}
    assert values and all(150 <= value < 160 for value in values)


def test_without_an_allowed_range_nothing_is_tried(tmp_path: Path) -> None:
    source = _plan(tmp_path)
    output = tmp_path / "fitted.hwpx"
    result = fit_new_document(source, output, max_pages=2)
    assert result.status == "not_attempted" and not result.ok and result.candidates == ()
    assert not output.exists()


def test_when_no_candidate_solves_it_the_original_is_kept(tmp_path: Path) -> None:
    source = _plan(tmp_path, spill_pages=4)
    output = tmp_path / "fitted.hwpx"
    result = fit_new_document(source, output, max_pages=2, paragraph_spacing_floor=0.9, steps=2)
    assert result.status == "kept_original" and result.chosen is None and result.output is None
    assert len(result.candidates) == 2 and not any(item.accepted for item in result.candidates)
    assert "page_count_over" in result.candidates[-1].rejected_because
    assert not output.exists()


def test_nothing_to_reduce_keeps_the_original(tmp_path: Path) -> None:
    source = _plan(tmp_path, after=0.0, line_spacing=150)
    result = fit_new_document(source, max_pages=2, line_spacing_floor=150, paragraph_spacing_floor=0.5)
    assert result.status == "kept_original" and result.candidates == ()


def test_a_document_that_already_fits_is_left_alone(tmp_path: Path) -> None:
    document = HwpxDocument.new()
    document.add_paragraph("한 쪽짜리 계획서")
    path = tmp_path / "short.hwpx"
    document.save(path)
    output = tmp_path / "fitted.hwpx"
    result = fit_new_document(path, output, max_pages=2, paragraph_spacing_floor=0.5)
    assert result.status == "already_fit" and result.ok and not output.exists()


def test_a_page_break_the_author_placed_stays(tmp_path: Path) -> None:
    source = _plan(tmp_path, break_before=5)
    output = tmp_path / "fitted.hwpx"
    result = fit_new_document(source, output, max_pages=2, paragraph_spacing_floor=0.3)
    assert result.status == "adjusted"
    fitted = HwpxDocument.open(output)
    assert [index for index, paragraph in enumerate(fitted.paragraphs) if paragraph.page_break_before] == [
        index for index, paragraph in enumerate(HwpxDocument.open(source).paragraphs) if paragraph.page_break_before
    ]


def test_bad_arguments_are_refused(tmp_path: Path) -> None:
    source = _plan(tmp_path)
    with pytest.raises(ValueError, match="page goal"):
        fit_new_document(source, paragraph_spacing_floor=0.5)
    with pytest.raises(ValueError, match="output must not be the source"):
        fit_new_document(source, source, max_pages=2, paragraph_spacing_floor=0.5)
    with pytest.raises(ValueError, match="line_spacing_floor"):
        fit_new_document(source, max_pages=2, line_spacing_floor=10)
    with pytest.raises(ValueError, match="paragraph_spacing_floor"):
        fit_new_document(source, max_pages=2, paragraph_spacing_floor=1.5)
    with pytest.raises(ValueError, match="steps"):
        fit_new_document(source, max_pages=2, paragraph_spacing_floor=0.5, steps=9)


def _tail_document() -> HwpxDocument:
    document = HwpxDocument.new()
    document.add_paragraph("가나다라마바사아자차카타파하 " * 6 + "끝.")      # 꼬리 두 글자
    document.add_paragraph("가나다라마바사아자차카타파하 " * 6 + "여기까지입니다.")   # 꼬리가 길다
    document.add_paragraph("짧은 제목")                                    # 한 줄
    document.add_paragraph("첫 줄입니다\n둘")                               # 일부러 줄을 바꿨다
    return document


def test_short_tail_lines_are_a_separate_diagnostic() -> None:
    (tail,) = find_short_tail_lines(_tail_document())
    assert tail["code"] == "short_tail_line" and tail["tailText"] == "끝." and tail["tailChars"] == 2
    assert tail["basis"] == "layout_estimate" and tail["lines"] >= 2 and tail["page"] == 1
    assert find_short_tail_lines(_tail_document(), max_chars=1) == ()
    with pytest.raises(ValueError):
        find_short_tail_lines(_tail_document(), max_chars=0)


def test_heading_paragraphs_are_not_tail_lines() -> None:
    document = HwpxDocument.new()
    heading = document.add_paragraph("가나다라마바사아자차카타파하 " * 6 + "끝.")
    document.styles.apply_paragraph_format(paragraph=heading, outline_level=1)
    assert find_short_tail_lines(document) == ()


def test_tail_lines_ride_along_without_changing_the_verdict(tmp_path: Path) -> None:
    document = _tail_document()
    path = tmp_path / "tail.hwpx"
    document.save(path)
    result = fit_new_document(path, max_pages=2, paragraph_spacing_floor=0.5)
    assert result.status == "already_fit" and [item["tailText"] for item in result.tail_lines] == ["끝."]


def test_cli_writes_the_chosen_candidate_and_sets_the_exit_status(tmp_path: Path) -> None:
    source = _plan(tmp_path)
    output = tmp_path / "fitted.hwpx"
    out = io.StringIO()
    assert main(["fit-new-document", str(source), "--out", str(output), "--max-pages", "2",
                 "--paragraph-spacing-floor", "0.5", "--json"], stdout=out) == 0
    payload = json.loads(out.getvalue())
    assert payload["schemaVersion"] == "hwpx.page-fit-candidates.v1" and payload["status"] == "adjusted"
    assert payload["output"] == str(output) and output.exists()

    out = io.StringIO()
    assert main([str(source), "--max-pages", "2"], stdout=out) == 1      # 범위를 주지 않았다
    assert "not_attempted" in out.getvalue()


def test_cli_errors_are_exit_2(tmp_path: Path) -> None:
    source = _plan(tmp_path)
    out, err = io.StringIO(), io.StringIO()
    assert main([str(source), "--json"], stdout=out, stderr=err) == 2    # 쪽 목표가 없다
    assert json.loads(out.getvalue())["error"]["code"] == "usage"

    out = io.StringIO()
    assert main([str(tmp_path / "none.hwpx"), "--max-pages", "2", "--json"], stdout=out, stderr=err) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "input_not_found"

    broken = tmp_path / "broken.hwpx"
    broken.write_bytes(b"not a zip")
    out = io.StringIO()
    assert main([str(broken), "--max-pages", "2", "--paragraph-spacing-floor", "0.5", "--json"],
                stdout=out, stderr=err) in (2, 3)


def test_hwpx_command_delegates_fit_new_document(tmp_path: Path) -> None:
    from hwpx_automation.office.agent.cli import main as hwpx_main

    document = HwpxDocument.new()
    document.add_paragraph("본문")
    path = tmp_path / "doc.hwpx"
    document.save(path)
    out = io.StringIO()
    assert hwpx_main(["fit-new-document", str(path), "--max-pages", "1", "--json"], stdout=out) == 0
    assert json.loads(out.getvalue())["status"] == "already_fit"
