# SPDX-License-Identifier: Apache-2.0
"""Line ends of a newly made document: dates and amounts stay whole, short last lines are pulled up."""
from __future__ import annotations

import io
import json
from pathlib import Path

import hwpx.experimental
import pytest
from hwpx import HwpxDocument
from hwpx.experimental import estimate_layout

import hwpx_automation.line_tidy as line_tidy
from hwpx_automation.office.agent.cli import main as hwpx_main
from hwpx_automation.line_tidy import main, tidy_lines

NBSP = "\u00a0"


def _lines(document: HwpxDocument, index: int) -> list[str]:
    placed = next(item for item in estimate_layout(document).paragraphs if item.paragraph == index)
    return [line.text or "" for line in placed.lines if not line.hidden]


def _document_where(split) -> tuple[HwpxDocument, int]:
    """A document whose last paragraph's estimated lines satisfy *split*, found by lengthening its start."""

    for lead in range(60):
        document = HwpxDocument.new()
        document.add_paragraph("가 " * lead + "이번 행사는 2026. 10. 1. 에 열며 학생 100 명 과 함께한다")
        index = len(document.sections[0].paragraphs) - 1
        if split(_lines(document, index)):
            return document, index
    raise AssertionError("no lead length gives the wanted line ends")


def test_a_date_split_at_a_line_end_is_kept_on_one_line() -> None:
    if not hasattr(hwpx.experimental, "keep_together"):
        pytest.skip("keep_together is new in python-hwpx 7.4")
    document, index = _document_where(lambda lines: len(lines) > 1 and lines[0].rstrip().endswith("2026. 10."))
    before = document.sections[0].paragraphs[index].text
    result = tidy_lines(document, max_squeeze=0)
    text = document.sections[0].paragraphs[index].text
    assert result.bound >= 1 and result.skipped is None
    assert text.replace(NBSP, " ") == before and f"2026.{NBSP}10.{NBSP}1." in text
    assert any(f"2026.{NBSP}10.{NBSP}1." in line for line in _lines(document, index))


def test_a_date_that_does_not_split_keeps_its_ordinary_spaces() -> None:
    document = HwpxDocument.new()
    document.add_paragraph("행사는 2026. 10. 1. 에 연다")
    assert not tidy_lines(document).changed
    assert document.sections[0].paragraphs[-1].text == "행사는 2026. 10. 1. 에 연다"


def test_a_short_last_line_is_pulled_up_and_only_that_paragraph_is_tightened() -> None:
    document, index = _tail_document()
    document.add_paragraph("짧은 문단")
    count = len(_lines(document, index))
    result = tidy_lines(document)
    assert result.pulled == 1
    assert len(_lines(document, index)) == count - 1
    assert all(-5 <= (run.letter_spacing or 0) < 0 for run in document.sections[0].paragraphs[index].runs
               if run.text)
    assert not document.sections[0].paragraphs[-1].runs[0].letter_spacing


def _tail_document() -> tuple[HwpxDocument, int]:
    for length in range(30, 80):
        document = HwpxDocument.new()
        document.add_paragraph("나" * length + " 끝")
        index = len(document.sections[0].paragraphs) - 1
        lines = _lines(document, index)
        if len(lines) == 2 and lines[1].strip() == "끝":
            return document, index
    raise AssertionError("no length leaves one character on the last line")


def test_a_tail_that_does_not_move_keeps_its_spacing(monkeypatch: pytest.MonkeyPatch) -> None:
    document, index = _tail_document()
    paragraph = document.sections[0].paragraphs[index]
    before = [run.char_pr_id_ref for run in paragraph.runs]
    frozen = list(line_tidy._placed(document))
    monkeypatch.setattr(line_tidy, "_placed", lambda _document: iter(frozen))
    assert tidy_lines(document).pulled == 0
    assert [run.char_pr_id_ref for run in paragraph.runs] == before


def test_an_estimate_that_fails_leaves_the_document_and_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_document):
        raise RuntimeError("no estimate")

    document, _index = _tail_document()
    monkeypatch.setattr(line_tidy, "_placed", fail)
    result = tidy_lines(document)
    assert (result.changed, result.skipped) == (False, "no estimate")


@pytest.mark.parametrize("options", [{"max_squeeze": 11}, {"max_squeeze": True}, {"max_tail_chars": 0}])
def test_limits_are_checked(options: dict) -> None:
    with pytest.raises(ValueError):
        tidy_lines(HwpxDocument.new(), **options)


def test_command_writes_a_copy_and_never_the_source(tmp_path: Path) -> None:
    document, _index = _tail_document()
    source, output = tmp_path / "draft.hwpx", tmp_path / "tidy.hwpx"
    document.save(source)
    before = source.read_bytes()
    out = io.StringIO()
    assert hwpx_main(["tidy-lines", str(source), "--out", str(output), "--json"], stdout=out, stderr=io.StringIO()) == 0
    assert json.loads(out.getvalue())["pulled"] == 1
    assert source.read_bytes() == before and HwpxDocument.open(output).validate().ok
    assert main([str(source), "--out", str(output)], stdout=io.StringIO(), stderr=io.StringIO()) == 2  # already there
    assert main([str(tmp_path / "none.hwpx"), "--out", str(tmp_path / "x.hwpx")],
                stdout=io.StringIO(), stderr=io.StringIO()) == 2


def test_a_month_and_its_day_are_one_date() -> None:
    kept = line_tidy._kept("2026년 11월 3일 3시, 12개월 3일")
    assert f"2026년{NBSP}11월{NBSP}3일 3시" in kept and "12개월 3일" in kept
