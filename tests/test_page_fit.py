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
