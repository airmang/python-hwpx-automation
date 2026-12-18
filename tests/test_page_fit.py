# SPDX-License-Identifier: Apache-2.0
"""쪽 맞춤 점검(#339): 조판 추정 위의 쪽 수·짜투리·표/개체 경계 판정.

문서는 모두 여기서 만든 합성 문서다. 기본 문서(A4, 10pt, 줄 간격 160%)는 한 줄짜리 문단
41개가 한 쪽에 들어가고 42번째가 다음 쪽으로 넘어간다 — 그 경계가 짜투리 판정의 기준점이다.
"""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation import page_fit
from hwpx_automation.office.agent import cli as hwpx_cli
from hwpx_automation.page_fit import PAGE_FIT_IS_ESTIMATE, check_page_fit

FULL_PAGE = 41  # 기본 문서의 한 쪽에 들어가는 한 줄 문단 수
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _document(paragraphs: int) -> HwpxDocument:
    document = HwpxDocument.new()
    for index in range(paragraphs):
        document.add_paragraph(f"문단 {index}")
    return document


def _codes(report: page_fit.PageFitReport) -> list[str]:
    return [finding.code for finding in report.findings]


def _flowing_table(document: HwpxDocument, rows: int):
    return document.add_table(rows, 2, treat_as_char=False, page_split="CELL")


# --- 쪽 수 ---------------------------------------------------------------


def test_a_document_inside_its_page_limit_fits() -> None:
    report = check_page_fit(_document(FULL_PAGE), max_pages=1)

    assert report.status == "fit" and report.ok
    assert report.page_count == 1
    assert report.basis == "layout_estimate"
    assert report.unverified == () and report.approximate == ()
    # 꽉 찬 한 쪽은 통과지만, 한/글에서 넘어갈 수 있다는 것은 알린다.
    assert _codes(report) == ["last_page_nearly_full"]
    assert report.findings[0].severity == "info"


def test_more_pages_than_the_limit_is_overflow_and_names_where_the_excess_starts() -> None:
    report = check_page_fit(_document(60), max_pages=1)

    assert report.status == "overflow" and not report.ok
    finding = report.findings[0]
    assert (finding.code, finding.severity, finding.page) == ("page_count_over", "error", 2)
    assert (finding.section, finding.paragraph) == (0, FULL_PAGE)
    assert finding.detail == {"pageCount": 2, "limit": 1, "excessPages": 1}


def test_expected_pages_is_exact() -> None:
    over = check_page_fit(_document(60), expected_pages=1)
    under = check_page_fit(_document(20), expected_pages=2)

    assert over.status == "overflow"
    assert under.status == "underflow"
    assert _codes(under) == ["page_count_under"]
    assert check_page_fit(_document(60), expected_pages=2).status == "fit"


def test_without_a_limit_the_page_count_is_only_reported() -> None:
    report = check_page_fit(_document(60))

    assert report.status == "fit"
    assert report.page_count == 2
    assert report.findings == ()


# --- 마지막 쪽 짜투리 ------------------------------------------------------


@pytest.mark.parametrize("spilled", [1, 2, 3])
def test_a_few_lines_spilled_onto_the_last_page_are_an_orphan_tail(spilled: int) -> None:
    report = check_page_fit(_document(FULL_PAGE + spilled))

    assert report.status == "orphan_tail"
    assert report.page_count == 2
    assert report.last_page_lines == spilled
    finding = report.findings[0]
    assert (finding.code, finding.page, finding.paragraph) == ("orphan_tail", 2, FULL_PAGE)
    assert finding.detail["lines"] == spilled and finding.detail["blank"] is False
    assert finding.detail["spillMm"] > 0 and "1쪽" in (finding.hint or "")


def test_the_tail_thresholds_decide_what_counts_as_a_tail() -> None:
    document = _document(FULL_PAGE + 3)

    assert check_page_fit(document, tail_lines=2, tail_ratio=0).status == "fit"
    assert check_page_fit(document, tail_lines=0, tail_ratio=0.5).status == "orphan_tail"
    assert check_page_fit(_document(FULL_PAGE + 20)).status == "fit"


def test_a_last_page_of_empty_paragraphs_is_a_blank_tail() -> None:
    document = _document(FULL_PAGE)
    document.add_paragraph("")
    document.add_paragraph("")

    report = check_page_fit(document)

    assert report.status == "orphan_tail"
    assert report.findings[0].detail["blank"] is True
    assert "빈 문단" in report.findings[0].message


def test_a_one_page_document_has_no_tail() -> None:
    report = check_page_fit(_document(1))

    assert report.status == "fit"
    assert report.last_page_lines == 1
    assert 0 < (report.last_page_fill_ratio or 0) < 0.1


# --- 표 -------------------------------------------------------------------


def test_a_long_table_going_on_between_rows_is_not_a_problem() -> None:
    document = _document(30)
    _flowing_table(document, 30)

    report = check_page_fit(document)

    assert report.page_count == 2
    assert report.status == "fit" and report.findings == ()


def test_a_table_leaving_one_row_on_either_side_of_the_page_end_is_a_split_risk() -> None:
    last_alone = _document(38)
    _flowing_table(last_alone, 4)
    first_alone = _document(40)
    _flowing_table(first_alone, 4)

    last_report = check_page_fit(last_alone)
    first_report = check_page_fit(first_alone)

    assert last_report.status == first_report.status == "split_risk"
    last = next(f for f in last_report.findings if f.code == "table_stranded_row")
    first = next(f for f in first_report.findings if f.code == "table_stranded_row")
    assert (last.page, last.row, last.detail["edge"]) == (2, 3, "last")
    assert (first.page, first.row, first.detail["edge"]) == (1, 0, "first")
    assert (last.section, last.paragraph, last.table) == (0, 38, 0)


def test_a_row_cut_with_a_sliver_left_on_one_page_is_a_split_risk() -> None:
    document = _document(40)
    table = _flowing_table(document, 2)
    table.cell(0, 0).text = "가나다라마바사 " * 40

    report = check_page_fit(document)

    assert report.status == "split_risk"
    finding = next(f for f in report.findings if f.code == "table_row_split")
    assert (finding.page, finding.row) == (2, 0)
    assert finding.detail["smallestPieceMm"] <= 10


def test_a_tall_row_going_on_over_the_page_end_is_not_a_problem() -> None:
    document = _document(30)
    table = _flowing_table(document, 2)
    table.cell(0, 0).text = "가나다라마바사 " * 40

    report = check_page_fit(document)

    assert report.page_count == 2
    assert "table_row_split" not in _codes(report)


def test_a_table_set_as_a_character_and_taller_than_the_page_is_clipped() -> None:
    document = _document(5)
    table = document.add_table(4, 2)
    for row in range(4):
        table.cell(row, 1).text = "가나다라 " * 60

    report = check_page_fit(document)

    assert report.status == "clipped"
    finding = next(f for f in report.findings if f.code == "table_past_page_bottom")
    assert finding.severity == "error"
    assert finding.detail["overhangMm"] > 0 and finding.detail["pastPaperEdge"] is True


def test_a_table_wider_than_the_body_is_clipped() -> None:
    document = _document(2)
    document.add_table(2, 2, width=60000)  # 본문 폭은 42520

    report = check_page_fit(document)

    assert report.status == "clipped"
    finding = next(f for f in report.findings if f.code == "table_wider_than_column")
    assert finding.detail["side"] == "right"
    assert finding.detail["overhangMm"] == pytest.approx((60000 - 42520) / 7200 * 25.4, abs=1.5)


# --- 개체 -----------------------------------------------------------------


def test_a_picture_wider_than_the_body_is_clipped() -> None:
    document = _document(2)
    document.add_picture(PNG, "png", width_mm=190, height_mm=30)  # 본문 폭은 150 mm

    report = check_page_fit(document)

    assert report.status == "clipped"
    finding = next(f for f in report.findings if f.code.startswith("object_"))
    assert finding.code in {"object_wider_than_body", "object_off_paper"}
    assert finding.detail["kind"] == "pic" and finding.object == 0


def test_a_picture_inside_the_body_fits() -> None:
    document = _document(2)
    document.add_picture(PNG, "png", width_mm=80, height_mm=40)

    report = check_page_fit(document)

    assert report.status == "fit" and report.findings == ()


# --- 추정이 못 따라가는 문서 -------------------------------------------------


def test_a_document_the_estimate_does_not_follow_is_unverified_never_fit(monkeypatch) -> None:
    from hwpx import experimental

    document = _document(3)
    real = experimental.estimate_layout(document)
    declined = type(real)(type(real.estimate)(None, (), ("section 0: not followed",)), (), ())
    monkeypatch.setattr(experimental, "estimate_layout", lambda _: declined)

    report = check_page_fit(document, max_pages=1)

    assert report.status == "unverified" and not report.ok
    assert report.page_count is None
    assert report.unverified == ("section 0: not followed",)
    assert report.to_dict()["pageCount"] is None


def test_a_real_unsupported_document_is_unverified() -> None:
    document = _document(3)
    header = document.parts.headers[0].element
    compatible = next(node for node in header.iter() if node.tag.endswith("compatibleDocument"))
    compatible.set("targetProgram", "MS_WORD")

    report = check_page_fit(document)

    assert report.status == "unverified"
    assert any("MS Word" in reason for reason in report.unverified)


def test_what_the_estimate_did_not_follow_is_named_as_approximate(monkeypatch) -> None:
    from dataclasses import replace

    from hwpx import experimental

    document = _document(2)
    document.add_table(2, 2)
    real = experimental.estimate_layout(document)
    table = replace(real.tables[0], rows=(), unavailable=("inline table origin not measured",))
    partial = replace(
        real,
        estimate=replace(real.estimate, warnings=("1 text box(es) hold text the estimate does not lay out",)),
        tables=(table,),
    )
    monkeypatch.setattr(experimental, "estimate_layout", lambda _: partial)

    report = check_page_fit(document)

    assert report.status == "fit"
    assert report.approximate == (
        "1 text box(es) hold text the estimate does not lay out",
        "table (section 0, paragraph 2, #0): inline table origin not measured",
    )
    assert report.to_dict()["approximate"] == list(report.approximate)


# --- 결과 모양 ---------------------------------------------------------------


def test_the_dictionary_carries_the_estimate_caveat_and_no_document_text() -> None:
    payload = check_page_fit(_document(FULL_PAGE + 1), max_pages=1).to_dict()

    assert payload["schemaVersion"] == "hwpx.page-fit.v1"
    assert payload["ok"] is False and payload["status"] == "overflow"
    assert payload["basis"] == "layout_estimate" and payload["pageCountAuthority"] == "estimate"
    assert payload["pageCount"] == 2 and payload["maxPages"] == 1 and payload["expectedPages"] is None
    assert payload["lastPageLines"] == 1 and 0 < payload["lastPageFillRatio"] < 0.1
    assert [finding["code"] for finding in payload["findings"]] == ["page_count_over", "orphan_tail"]
    assert payload["warnings"] == [PAGE_FIT_IS_ESTIMATE]
    assert "문단 41" not in json.dumps(payload, ensure_ascii=False)


@pytest.mark.parametrize(
    "arguments",
    [{"max_pages": 0}, {"expected_pages": -1}, {"max_pages": True}, {"tail_lines": -1}, {"tail_ratio": 1.0}],
)
def test_bad_arguments_are_refused(arguments: dict) -> None:
    with pytest.raises(ValueError):
        check_page_fit(_document(1), **arguments)


# --- 명령줄 ----------------------------------------------------------------


def _run(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = hwpx_cli.main(["check-page-fit", *arguments], stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def _saved(tmp_path: Path, paragraphs: int) -> str:
    path = tmp_path / f"doc{paragraphs}.hwpx"
    _document(paragraphs).save(path)
    return str(path)


def test_cli_exit_codes_follow_the_status(tmp_path: Path) -> None:
    fits = _saved(tmp_path, 10)
    spills = _saved(tmp_path, FULL_PAGE + 1)

    assert _run(fits, "--max-pages", "1")[0] == page_fit.EXIT_FIT
    assert _run(spills, "--max-pages", "1")[0] == page_fit.EXIT_NOT_FIT
    assert _run(spills, "--tail-lines", "0", "--tail-ratio", "0")[0] == page_fit.EXIT_FIT


def test_cli_json_is_one_line_of_the_report(tmp_path: Path) -> None:
    code, out, err = _run(_saved(tmp_path, FULL_PAGE + 1), "--max-pages", "1", "--json")

    assert code == page_fit.EXIT_NOT_FIT and err == ""
    assert out.count("\n") == 1
    payload = json.loads(out)
    assert payload["status"] == "overflow" and payload["pageCount"] == 2


def test_cli_human_output_names_the_status_and_the_caveat(tmp_path: Path) -> None:
    code, out, _ = _run(_saved(tmp_path, FULL_PAGE + 1))

    assert code == page_fit.EXIT_NOT_FIT
    assert "orphan_tail" in out and "추정 쪽 수: 2쪽" in out
    assert "hwpx render-pdf" in out


def test_cli_unverified_has_its_own_exit_code(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        page_fit, "check_page_fit",
        lambda *_, **__: page_fit.PageFitReport("unverified", None, unverified=("not followed",)),
    )

    code, out, _ = _run(_saved(tmp_path, 2), "--json")

    assert code == page_fit.EXIT_UNVERIFIED
    assert json.loads(out)["unverified"] == ["not followed"]


def test_cli_input_and_usage_errors_exit_2(tmp_path: Path) -> None:
    missing = _run(str(tmp_path / "none.hwpx"), "--json")
    garbage = tmp_path / "garbage.hwpx"
    garbage.write_bytes(b"not a zip")
    unreadable = _run(str(garbage))
    usage = _run("--max-pages", "0", str(garbage))

    assert missing[0] == unreadable[0] == usage[0] == page_fit.EXIT_USAGE
    assert json.loads(missing[1])["error"]["code"] == "input_not_found"
    assert "cannot read" in unreadable[2]
    assert "usage:" in usage[2] and "hwpx check-page-fit" in usage[2]


# --- 한/글 실측 (가짜 백엔드: 한/글은 띄우지 않는다) ---------------------------

BODY_TOP_PT, BODY_BOTTOM_PT = 99.2, 756.82  # 기본 문서 본문(9920, 65762 HWPUNIT)의 위·아래
LINE_PT = 16.0


class _FakeHancom:
    """쪽마다 본문 글 줄 수를 정해 PDF 를 내는 렌더 백엔드."""

    timeout = 5.0

    def __init__(self, *line_counts: int, reachable: bool = True, renders: bool = True,
                 footer: bool = False, box_on_last: float | None = None,
                 margin_decoration: bool = False, box_x: tuple[float, float] = (85, 500),
                 on_last=None) -> None:
        self.line_counts = line_counts
        self.reachable = reachable
        self.renders = renders
        self.footer = footer
        self.box_on_last = box_on_last
        self.margin_decoration = margin_decoration
        self.box_x = box_x
        self.on_last = on_last
        self.sources: list[str] = []

    def available(self) -> bool:
        return self.reachable

    def render_pdf(self, hwpx_path: str, out_pdf: str | None = None) -> str | None:
        pymupdf = pytest.importorskip("pymupdf")
        self.sources.append(hwpx_path)
        assert Path(hwpx_path).is_file()
        if not self.renders or out_pdf is None:
            return None
        document = pymupdf.open()
        for number, count in enumerate(self.line_counts):
            page = document.new_page(width=595.28, height=841.86)
            for line in range(count):
                page.insert_text((85, BODY_TOP_PT + 12 + line * LINE_PT), f"line {line}", fontsize=10)
            if self.footer:
                page.insert_text((290, 800), f"- {number + 1} -", fontsize=9)  # 꼬리말: 본문 밖
                page.draw_rect(pymupdf.Rect(20, 20, 575, 822))  # 쪽 테두리: 본문 밖으로 나간다
            if self.box_on_last is not None and number == len(self.line_counts) - 1:
                page.draw_rect(pymupdf.Rect(self.box_x[0], BODY_TOP_PT + 5, self.box_x[1],
                                            BODY_TOP_PT + 5 + self.box_on_last))
            if self.margin_decoration:  # 좌우 여백에만 놓인 것: 본문 높이를 다 차지하는 도형, 글, 그림
                page.draw_rect(pymupdf.Rect(5, BODY_TOP_PT + 2, 75.04, BODY_BOTTOM_PT - 5))
                page.draw_rect(pymupdf.Rect(520, BODY_TOP_PT + 2, 590, BODY_BOTTOM_PT - 5))
                page.insert_text((10, 600), "margin", fontsize=8)
                page.insert_image(pymupdf.Rect(530, 300, 580, 700), stream=PNG, keep_proportion=False)
            if self.on_last is not None and number == len(self.line_counts) - 1:
                self.on_last(page)
        document.save(out_pdf)
        document.close()
        return out_pdf


@pytest.fixture
def saved(tmp_path: Path):
    def save(paragraphs: int) -> str:
        return _saved(tmp_path, paragraphs)

    return save


def test_hancom_page_count_replaces_the_estimate(saved) -> None:
    pytest.importorskip("pymupdf")
    backend = _FakeHancom(40, 1)  # 추정은 한 쪽인데 한/글은 한 줄을 넘긴다

    report = check_page_fit(saved(10), max_pages=1, oracle=backend)

    assert report.basis == "hancom_oracle"
    assert (report.page_count, report.estimated_page_count) == (2, 1)
    assert report.status == "overflow"
    over, tail = report.findings
    assert (over.code, over.basis, over.page) == ("page_count_over", "hancom_oracle", 2)
    assert over.paragraph is None, "the estimate's page breaks cannot name where Hancom's excess starts"
    assert "한/글이 조판한 쪽 수가 2쪽" in over.message
    assert (tail.code, tail.basis, tail.detail["lines"]) == ("orphan_tail", "hancom_oracle", 1)
    assert report.last_page_lines == 1 and 0 < (report.last_page_fill_ratio or 0) < 0.05
    assert any("estimate gives 1 page(s) where Hancom gives 2" in reason for reason in report.approximate)
    assert report.oracle == page_fit.OracleUse("required", True, "_FakeHancom", None)


def test_when_hancom_and_the_estimate_agree_the_excess_is_located(saved) -> None:
    pytest.importorskip("pymupdf")

    report = check_page_fit(saved(60), max_pages=1, oracle=_FakeHancom(41, 19))

    assert report.status == "overflow" and report.estimated_page_count == 2
    assert (report.findings[0].section, report.findings[0].paragraph) == (0, FULL_PAGE)
    assert report.approximate == ()
    assert check_page_fit(saved(60), max_pages=2, oracle=_FakeHancom(41, 19)).status == "fit"


def test_an_estimated_tail_hancom_does_not_have_is_not_reported(saved) -> None:
    pytest.importorskip("pymupdf")
    path = saved(FULL_PAGE + 1)
    assert check_page_fit(path).status == "orphan_tail"

    report = check_page_fit(path, max_pages=1, oracle=_FakeHancom(41))  # 한/글에서는 한 쪽에 들어간다

    assert report.status == "fit"
    assert (report.page_count, report.estimated_page_count) == (1, 2)
    assert [finding.code for finding in report.findings] == ["last_page_nearly_full"]


def test_headers_footers_and_page_borders_are_not_last_page_content(saved) -> None:
    pytest.importorskip("pymupdf")

    blank = check_page_fit(saved(10), oracle=_FakeHancom(30, 0, footer=True))
    two_lines = check_page_fit(saved(10), oracle=_FakeHancom(30, 2, footer=True))

    assert blank.status == "orphan_tail"
    assert blank.findings[0].detail == {"lines": 0, "fillRatio": 0.0, "blank": True}
    assert "빈 쪽" in blank.findings[0].message
    assert two_lines.last_page_lines == 2 and (two_lines.last_page_fill_ratio or 0) < 0.1


def test_decoration_in_the_side_margins_does_not_change_the_last_page_verdict(saved) -> None:
    pytest.importorskip("pymupdf")
    path = saved(10)

    plain = check_page_fit(path, oracle=_FakeHancom(30, 1))
    decorated = check_page_fit(path, oracle=_FakeHancom(30, 1, margin_decoration=True))

    assert plain.status == decorated.status == "orphan_tail"
    assert decorated.last_page_fill_ratio == plain.last_page_fill_ratio
    assert decorated.last_page_lines == plain.last_page_lines == 1
    assert decorated.findings[0].detail == plain.findings[0].detail
    assert "글 1줄" in decorated.findings[0].message  # 여백의 도형·그림이 줄 수 기준을 끄지 않는다


BODY_LEFT_PT, BODY_RIGHT_PT = 85.04, 510.24  # 기본 문서 본문(8504, 42520 HWPUNIT)의 왼쪽·오른쪽


def _rule(x: float, width: float = 0.75):
    def draw(page) -> None:
        page.draw_line((x, BODY_TOP_PT + 5), (x, BODY_BOTTOM_PT - 20), width=width)

    return draw


@pytest.mark.parametrize("inset", [0.0, 0.25, 1.0, 1.9, 4.0])
@pytest.mark.parametrize("side", ["left", "right"])
def test_a_rule_just_inside_the_body_edge_is_content(saved, side: str, inset: float) -> None:
    pytest.importorskip("pymupdf")
    x = BODY_LEFT_PT + inset if side == "left" else BODY_RIGHT_PT - inset

    report = check_page_fit(saved(10), oracle=_FakeHancom(30, 0, on_last=_rule(x)))

    assert report.status == "fit"  # 본문 경계에서 얼마나 안쪽인지가 판정을 바꾸지 않는다
    assert report.last_page_fill_ratio == pytest.approx(0.97, abs=0.01)


@pytest.mark.parametrize("x", [BODY_LEFT_PT - 1.0, BODY_RIGHT_PT + 1.0])
def test_a_rule_just_outside_the_body_edge_is_not_content(saved, x: float) -> None:
    pytest.importorskip("pymupdf")

    report = check_page_fit(saved(10), oracle=_FakeHancom(30, 0, on_last=_rule(x)))

    assert report.status == "orphan_tail"
    assert report.findings[0].detail["blank"] is True


def test_one_narrow_letter_at_the_body_edge_is_a_line(saved) -> None:
    pytest.importorskip("pymupdf")

    def letter(page) -> None:
        page.insert_text((BODY_LEFT_PT + 0.25, BODY_TOP_PT + 12), "I", fontsize=6)

    report = check_page_fit(saved(10), oracle=_FakeHancom(30, 0, on_last=letter))

    assert report.last_page_lines == 1
    assert report.findings[0].detail["blank"] is False


def test_a_figure_reaching_from_the_body_into_the_margin_still_counts(saved) -> None:
    pytest.importorskip("pymupdf")

    report = check_page_fit(saved(10), oracle=_FakeHancom(30, 1, box_on_last=300, box_x=(60, 560)))

    assert report.status == "fit"  # 본문보다 넓은 표·그림은 본문에 걸쳐 있다
    assert report.last_page_fill_ratio == pytest.approx(305 / (BODY_BOTTOM_PT - BODY_TOP_PT), abs=0.01)


def test_a_tall_figure_on_the_last_page_is_not_a_tail_of_lines(saved) -> None:
    pytest.importorskip("pymupdf")

    report = check_page_fit(saved(10), oracle=_FakeHancom(30, 1, box_on_last=300))

    assert report.status == "fit"
    assert report.last_page_fill_ratio == pytest.approx(305 / (BODY_BOTTOM_PT - BODY_TOP_PT), abs=0.01)
    assert check_page_fit(saved(10), oracle=_FakeHancom(30, 1, box_on_last=300), tail_ratio=0.6).status == "orphan_tail"


def test_an_empty_table_row_alone_on_the_last_page_is_a_tail_but_not_a_blank_page(saved) -> None:
    # 한/글 2024 실측(2026-12-10): 빈 표의 마지막 행(약 4.5 mm)만 넘어간 쪽에는 글 줄이 없고 테두리만 있다.
    pytest.importorskip("pymupdf")

    report = check_page_fit(saved(10), oracle=_FakeHancom(30, 0, box_on_last=12.8))

    finding = report.findings[0]
    assert finding.code == "orphan_tail" and finding.detail["blank"] is False
    assert finding.detail["lines"] == 0 and finding.detail["spillMm"] > 0
    assert "본문 높이의" in finding.message and "빈 쪽" not in finding.message


def test_table_findings_stay_and_say_they_are_estimates(tmp_path: Path) -> None:
    pytest.importorskip("pymupdf")
    document = _document(2)
    document.add_table(2, 2, width=60000)
    path = tmp_path / "wide.hwpx"
    document.save(path)

    report = check_page_fit(str(path), oracle=_FakeHancom(5))
    payload = report.to_dict()

    assert report.status == "clipped" and report.basis == "hancom_oracle"
    assert [(f["code"], f["basis"]) for f in payload["findings"]] == [("table_wider_than_column", "layout_estimate")]
    assert payload["pageCountAuthority"] == "hancom" and payload["estimatedPageCount"] == 1
    assert payload["warnings"] == [page_fit.PAGE_FIT_ORACLE_SCOPE]
    assert payload["oracle"] == {"mode": "required", "used": True, "backend": "_FakeHancom", "reason": None}


def test_a_document_object_cannot_be_rendered_and_says_so() -> None:
    with pytest.raises(ValueError, match="save it first"):
        check_page_fit(_document(2), oracle="auto")
    with pytest.raises(ValueError, match="save it first"):
        check_page_fit(b"PK", oracle="required")
    with pytest.raises(ValueError, match="oracle must be"):
        check_page_fit(_document(2), oracle="always")


def test_auto_keeps_the_estimate_when_no_hancom_is_reachable(saved, monkeypatch) -> None:
    pytest.importorskip("pymupdf")
    from hwpx_automation.office import rendering

    monkeypatch.setattr(rendering, "resolve_hancom_oracle", lambda **_: _FakeHancom(reachable=False))
    path = saved(FULL_PAGE + 1)

    auto = check_page_fit(path, oracle="auto")
    required = check_page_fit(path, oracle="required")

    assert auto.basis == "layout_estimate" and auto.status == "orphan_tail" and auto.page_count == 2
    assert auto.oracle == page_fit.OracleUse("auto", False, None, "no Hancom reachable")
    assert auto.to_dict()["warnings"] == [PAGE_FIT_IS_ESTIMATE]
    assert required.status == "unverified" and required.page_count is None
    assert required.unverified == ("Hancom render: no Hancom reachable",)
    assert required.estimated_page_count == 2


def test_a_render_that_produces_nothing_is_unverified_when_required(saved) -> None:
    pytest.importorskip("pymupdf")

    report = check_page_fit(saved(5), oracle=_FakeHancom(1, renders=False))

    assert report.status == "unverified"
    assert report.oracle.reason == "Hancom produced no PDF" and report.oracle.backend == "_FakeHancom"


def test_a_backend_that_raises_is_a_result_not_a_traceback(saved) -> None:
    pytest.importorskip("pymupdf")

    class _Broken(_FakeHancom):
        def render_pdf(self, hwpx_path: str, out_pdf: str | None = None) -> str | None:
            raise RuntimeError("COM gone")

    report = check_page_fit(saved(5), oracle=_Broken(1))

    assert report.status == "unverified"
    assert report.oracle.reason == "the render failed (RuntimeError: COM gone)"


def test_hancom_measures_the_page_count_of_a_document_the_estimate_declines(saved, monkeypatch) -> None:
    pytest.importorskip("pymupdf")
    from hwpx import experimental

    path = saved(3)
    real = experimental.estimate_layout(path)
    declined = type(real)(type(real.estimate)(None, (), ("section 0: not followed",)), (), ())
    monkeypatch.setattr(experimental, "estimate_layout", lambda _: declined)

    report = check_page_fit(path, max_pages=1, oracle=_FakeHancom(20, 2))

    assert report.basis == "hancom_oracle" and report.status == "overflow"
    assert report.page_count == 2 and report.estimated_page_count is None
    assert report.last_page_fill_ratio is None and report.last_page_lines is None
    assert report.approximate == (
        "layout estimate: section 0: not followed",
        "tables and objects were not checked: the layout estimate does not follow the document",
        "the last page was not measured: the layout estimate gives no page body to measure in",
    )


def test_cli_oracle_modes(saved, monkeypatch) -> None:
    pytest.importorskip("pymupdf")
    from hwpx_automation.office import rendering

    path = saved(10)
    monkeypatch.setattr(rendering, "resolve_hancom_oracle", lambda **_: _FakeHancom(40, 1))
    code, out, _ = _run(path, "--max-pages", "1", "--oracle", "required")
    assert code == page_fit.EXIT_NOT_FIT
    assert "한/글 실측, _FakeHancom" in out and "한/글 쪽 수: 2쪽 / 목표 1쪽 (추정은 1쪽)" in out

    monkeypatch.setattr(rendering, "resolve_hancom_oracle", lambda **_: _FakeHancom(reachable=False))
    code, out, _ = _run(path, "--max-pages", "1", "--oracle", "required", "--json")
    assert code == page_fit.EXIT_UNVERIFIED and json.loads(out)["oracle"]["used"] is False
    code, out, _ = _run(path, "--max-pages", "1", "--oracle", "auto")
    assert code == page_fit.EXIT_FIT and "한/글 실측 안 함: no Hancom reachable" in out


# --- 쪽 끝에 남은 제목 ------------------------------------------------------


def _with_heading(fillers: int, *, keep: bool = False, spacer: bool = False, follower: str = "text",
                  break_before: bool = False) -> tuple[HwpxDocument, int]:
    """한 줄 문단 *fillers* 개 뒤에 제목과 뒤따르는 내용. (문서, 제목 문단 번호)."""

    document = _document(fillers)
    heading = document.add_paragraph("제목")
    heading.outline_level = 1
    heading.keep_with_next = keep
    if spacer:
        document.add_paragraph("")
    if follower == "heading":
        second = document.add_paragraph("작은 제목")
        second.outline_level = 2
        second.keep_with_next = keep
        document.add_paragraph("본문")
    elif follower == "table":
        _flowing_table(document, 3)
    else:
        body = document.add_paragraph("본문")
        if break_before:
            body.page_break = True
    return document, fillers


def _stranded(report: page_fit.PageFitReport) -> list[page_fit.PageFitFinding]:
    return [finding for finding in report.findings if finding.code == "stranded_heading"]


def test_a_heading_left_alone_at_the_page_end_is_a_split_risk() -> None:
    document, heading = _with_heading(FULL_PAGE - 1)
    report = check_page_fit(document)

    (finding,) = _stranded(report)
    assert report.status == "split_risk"
    assert (finding.severity, finding.page, finding.section, finding.paragraph) == ("warning", 1, 0, heading)
    assert finding.detail["nextPage"] == 2 and finding.detail["nextParagraph"] == heading + 1
    assert finding.basis == "layout_estimate"


@pytest.mark.parametrize("fillers", [FULL_PAGE - 3, FULL_PAGE])
def test_a_heading_on_the_page_of_what_follows_it_is_not_stranded(fillers: int) -> None:
    document, _ = _with_heading(fillers)
    assert _stranded(check_page_fit(document)) == []


def test_keep_with_next_moves_the_heading_so_nothing_is_stranded() -> None:
    document, _ = _with_heading(FULL_PAGE - 1, keep=True)
    assert _stranded(check_page_fit(document)) == []


def test_an_empty_spacer_between_does_not_hide_a_stranded_heading() -> None:
    document, heading = _with_heading(FULL_PAGE - 2, spacer=True)
    (finding,) = _stranded(check_page_fit(document))
    assert finding.paragraph == heading and finding.detail["nextParagraph"] == heading + 2


def test_a_table_starting_on_the_next_page_strands_the_heading() -> None:
    document, heading = _with_heading(FULL_PAGE - 1, follower="table")
    (finding,) = _stranded(check_page_fit(document))
    assert finding.paragraph == heading


def test_of_two_headings_apart_the_first_is_the_stranded_one() -> None:
    document, heading = _with_heading(FULL_PAGE - 1, follower="heading")
    (finding,) = _stranded(check_page_fit(document))
    assert finding.paragraph == heading


def test_a_break_made_on_purpose_is_not_a_stranded_heading() -> None:
    document, _ = _with_heading(FULL_PAGE - 10, break_before=True)
    report = check_page_fit(document)
    assert report.page_count == 2
    assert _stranded(report) == []


def test_keep_with_next_alone_does_not_make_a_paragraph_a_heading() -> None:
    document = _document(FULL_PAGE - 1)
    document.add_paragraph("그냥 문단").keep_with_next = False
    document.paragraphs[-1].outline_level = 0
    document.add_paragraph("본문")
    assert _stranded(check_page_fit(document)) == []


def test_keep_with_next_on_the_heading_does_not_reach_past_an_empty_spacer() -> None:
    # 한/글 2024 실측(2026-12-18): 켠 제목은 바로 다음 문단(빈 문단)과만 묶여, 본문이 넘어가도 남는다.
    document, heading = _with_heading(FULL_PAGE - 2, keep=True, spacer=True)
    (finding,) = _stranded(check_page_fit(document))
    assert finding.paragraph == heading and finding.detail["nextPage"] == 2
