# SPDX-License-Identifier: Apache-2.0
"""Read-only check of stated totals, head counts and percentages in a saved document (#362)."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.number_check import check_numbers, main


def _save(tmp_path: Path, rows: list[list[str]] | None = None, text: str = "", *,
          merge: str | None = None, name: str = "doc.hwpx") -> Path:
    document = HwpxDocument.new()
    if text:
        document.add_paragraph(text)
    if rows:
        table = document.add_table(len(rows), len(rows[0]))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if value is not None:
                    table.cell(r, c).text = value
        if merge:
            document.tables.merge_cells(table, merge)
    path = tmp_path / name
    document.save(path)
    return path


BUDGET = [["항목", "금액"], ["교재", "3,500"], ["재료", "4,000"], ["인쇄", "2,500"]]


def test_a_correct_table_and_sentence_are_consistent(tmp_path: Path) -> None:
    path = _save(tmp_path, BUDGET + [["합계", "10,000"]], "응답자 20명 중 15명(75%) 참여")
    report = check_numbers(path)
    assert report.status == "consistent" and report.ok
    assert report.checked == {"totals": 1, "ratios": 1}
    assert report.findings == () and report.held == ()


def test_the_issue_example_reports_both_errors_and_leaves_the_file_alone(tmp_path: Path) -> None:
    path = _save(tmp_path, BUDGET + [["합계", "10,500"]], "응답자 20명 중 15명(80%) 참여")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    report = check_numbers(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert report.status == "mismatch" and not report.ok
    total, ratio = report.findings
    assert total.code == "total_mismatch"
    assert total.location["table"] == 0 and total.location["cell"] == "B5"
    assert (total.location["row"], total.location["column"]) == (4, 1)
    assert (total.stated, total.expected) == ("10,500", "10,000")
    assert [item["cell"] for item in total.basis] == ["B2", "B3", "B4"]
    assert ratio.code == "ratio_mismatch" and ratio.location["paragraph"] == 0
    assert (ratio.stated, ratio.expected) == ("80%", "75%")
    data = report.to_dict()
    assert data["modifiesDocument"] is False and data["schemaVersion"] == "hwpx.number-check.v1"
    json.dumps(data, ensure_ascii=False)


def test_a_blank_cell_in_the_total_row_does_not_hide_the_wrong_total(tmp_path: Path) -> None:
    rows = [["항목", "금액", "비고"], ["교재", "3,500", "1학기"], ["재료", "4,000", ""], ["인쇄", "2,500", "외주"],
            ["합계", "10,500", ""]]
    report = check_numbers(_save(tmp_path, rows))
    assert [(f.location["cell"], f.expected) for f in report.findings] == [("B5", "10,000")]


def test_a_grand_total_after_subtotals_does_not_count_them_twice(tmp_path: Path) -> None:
    rows = [["항목", "금액"], ["교재", "100"], ["재료", "200"], ["소계", "300"],
            ["인쇄", "50"], ["운반", "70"], ["소계", "120"], ["총계", "420"]]
    good = check_numbers(_save(tmp_path, rows))
    assert good.status == "consistent" and good.checked["totals"] == 3
    rows[6][1] = "130"   # the second subtotal is wrong; the grand total still adds the plain rows
    wrong = check_numbers(_save(tmp_path, rows, name="wrong.hwpx"))
    assert [(f.location["cell"], f.stated, f.expected) for f in wrong.findings] == [("B7", "130", "120")]
    rows[6][1], rows[7][1] = "120", "840"   # a grand total that added the subtotals in as well
    doubled = check_numbers(_save(tmp_path, rows, name="doubled.hwpx"))
    assert [(f.location["cell"], f.expected) for f in doubled.findings] == [("B8", "420")]


def test_totals_written_above_their_rows_are_read_downwards(tmp_path: Path) -> None:
    rows = [["구분", "인원"], ["계", "60명"], ["1학년", "20명"], ["2학년", "25명"], ["3학년", "15명"]]
    assert check_numbers(_save(tmp_path, rows)).status == "consistent"
    rows[1][1] = "65명"
    report = check_numbers(_save(tmp_path, rows, name="wrong.hwpx"))
    assert [(f.location["cell"], f.expected) for f in report.findings] == [("B2", "60")]


def test_merged_cells_keep_their_real_coordinates(tmp_path: Path) -> None:
    rows = [["분야", "항목", "금액"], ["수업", "교재", "100"], ["", "재료", "200"], ["합계", "", "350"]]
    path = _save(tmp_path, rows)
    document = HwpxDocument.open(path)
    table = document.tables[0]
    document.tables.merge_cells(table, "A2:A3")
    document.tables.merge_cells(table, "A4:B4")
    document.save(path)
    report = check_numbers(path)
    assert [(f.location["cell"], f.stated, f.expected) for f in report.findings] == [("C4", "350", "300")]


@pytest.mark.parametrize("rows, code", [
    ([["항목", "금액"], ["교재", "3,500원"], ["재료", "4천원"], ["합계", "7,500원"]], "mixed_units"),
    ([["항목", "금액"], ["교재", "3,500"], ["재료", "약 4,000"], ["합계", "7,500"]], "non_numeric_in_range"),
    ([["항목", "금액"], ["교재", "미정"], ["재료", "4,000"], ["합계", "7,500"]], "non_numeric_in_range"),
    ([["항목", "금액"], ["합계", "7,500"]], "range_unknown"),
])
def test_what_cannot_be_judged_is_held_with_a_reason(tmp_path: Path, rows: list, code: str) -> None:
    report = check_numbers(_save(tmp_path, rows))
    assert report.status == "unverified" and report.ok and not report.findings
    assert [hold.code for hold in report.held] == [code]
    assert report.held[0].location["cell"] == f"B{len(rows)}"


def test_independent_rates_are_not_added_up(tmp_path: Path) -> None:
    rows = [["사업", "예산", "집행액", "집행률"], ["가", "100", "50", "50%"], ["나", "300", "270", "90%"],
            ["합계", "400", "320", "80%"]]
    report = check_numbers(_save(tmp_path, rows))
    assert report.status == "consistent" and report.checked["totals"] == 2
    rows[3][2] = "330"
    assert [f.location["cell"] for f in check_numbers(_save(tmp_path, rows, name="w.hwpx")).findings] == ["C4"]


def test_shares_shown_rounded_are_accepted_within_rounding(tmp_path: Path) -> None:
    rows = [["구분", "구성비"], ["가", "33.3%"], ["나", "33.3%"], ["다", "33.3%"], ["계", "100%"]]
    assert check_numbers(_save(tmp_path, rows)).status == "consistent"
    rows[4][1] = "110%"
    assert check_numbers(_save(tmp_path, rows, name="w.hwpx")).status == "mismatch"


def test_a_total_column_is_checked_where_the_rows_agree_on_its_range(tmp_path: Path) -> None:
    rows = [["순번", "학급", "남", "여", "계"], ["1", "1반", "12", "13", "25"], ["2", "2반", "11", "14", "25"],
            ["3", "3반", "10", "15", "26"]]
    report = check_numbers(_save(tmp_path, rows))
    assert [(f.location["cell"], f.stated, f.expected) for f in report.findings] == [("E4", "26", "25")]
    # A "계" column no row confirms is held, not reported as wrong.
    odd = [["품목", "단위", "수량", "계"], ["가", "3", "4", "12"], ["나", "2", "5", "10"]]
    held = check_numbers(_save(tmp_path, odd, name="odd.hwpx"))
    assert held.status == "unverified" and held.held[0].code == "range_unknown"


@pytest.mark.parametrize("text, status, expected", [
    ("3명 중 1명(33.3%)이 응답", "consistent", None),
    ("3명 중 1명(33%)이 응답", "consistent", None),
    ("3명 중 1명(34.3%)이 응답", "mismatch", "33.3%"),
    ("전체 1,200명 가운데 300명(25%)이 참여", "consistent", None),
    ("20명 중 25명(125%)이 참여", "mismatch", "20 이하"),
    ("응답자 8,256명 중 43.2%가 찬성", "nothing_to_check", None),
])
def test_stated_ratios(tmp_path: Path, text: str, status: str, expected: str | None) -> None:
    report = check_numbers(_save(tmp_path, text=text))
    assert report.status == status
    if expected is not None:
        assert report.findings[0].expected == expected and report.findings[0].location["text"] in text


def test_a_ratio_without_its_denominator_is_held(tmp_path: Path) -> None:
    report = check_numbers(_save(tmp_path, text="만족한다는 응답이 15명(80%)이었다."))
    assert report.status == "unverified"
    assert report.held[0].code == "denominator_missing" and report.held[0].location == {
        "paragraph": 0, "text": "15명(80%)"}
    # The whole stated elsewhere in the paragraph is used when it agrees.
    stated = check_numbers(_save(tmp_path, text="응답자는 모두 20명이다. 만족은 15명(75%)이었다.", name="s.hwpx"))
    assert stated.status == "consistent"


def test_ratios_inside_cells_carry_the_cell(tmp_path: Path) -> None:
    report = check_numbers(_save(tmp_path, [["구분", "결과"], ["참여", "20명 중 15명(80%)"]]))
    assert report.findings[0].location["cell"] == "B2" and report.findings[0].location["table"] == 0


def test_a_document_with_nothing_to_check_says_so(tmp_path: Path) -> None:
    report = check_numbers(_save(tmp_path, [["이름", "설계 단계"], ["가", "통계 3건"]], "본문"))
    assert report.status == "nothing_to_check" and report.ok


def test_command_line_exit_codes_and_json(tmp_path: Path) -> None:
    from hwpx_automation.office.agent.cli import main as hwpx_main

    good = _save(tmp_path, BUDGET + [["합계", "10,000"]], name="good.hwpx")
    bad = _save(tmp_path, BUDGET + [["합계", "10,500"]], name="bad.hwpx")
    held = _save(tmp_path, text="15명(80%)", name="held.hwpx")
    out = io.StringIO()
    assert main([str(good), "--json"], stdout=out) == 0
    assert json.loads(out.getvalue())["status"] == "consistent"
    out = io.StringIO()
    assert main(["check-numbers", str(bad)], stdout=out) == 1
    assert "B5" in out.getvalue() and "10,000" in out.getvalue()
    assert main([str(held)], stdout=io.StringIO()) == 3
    out = io.StringIO()
    assert main([str(tmp_path / "none.hwpx"), "--json"], stdout=out) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "input_not_found"
    out = io.StringIO()
    assert hwpx_main(["check-numbers", str(bad), "--json"], stdout=out) == 1
    assert json.loads(out.getvalue())["findings"][0]["expected"] == "10,000"


def test_a_two_row_merged_header_is_not_added(tmp_path: Path) -> None:
    rows = [["구분", "학생 수", "", "계"], ["", "남", "여", ""], ["1반", "12", "13", "25"], ["2반", "11", "14", "25"],
            ["3반", "10", "15", "25"], ["합계", "33", "42", "75"]]
    path = _save(tmp_path, rows)
    document = HwpxDocument.open(path)
    table = document.tables[0]
    for cells in ("A1:A2", "B1:C1", "D1:D2"):
        document.tables.merge_cells(table, cells)
    document.save(path)
    report = check_numbers(path)
    assert report.status == "consistent", report.to_dict()
    assert report.checked["totals"] == 3 + 4


def test_real_table_shapes_do_not_raise_false_alarms(tmp_path: Path) -> None:
    # Month labels in the header read as numbers, the total sits on top, and blanks are dashes.
    months = [["구분", "계", "1월", "2월", "3월"], ["합계", "60", "10", "20", "30"], ["풍랑", "36", "6", "12", "18"],
              ["강풍", "24", "4", "8", "12"], ["대설", "-", "-", "-", "-"]]
    report = check_numbers(_save(tmp_path, months))
    assert report.status == "consistent", report.to_dict()
    assert report.checked["totals"] == 4 + 3
    # Amounts in 억원 are shown rounded: a sum off by the rounding is not an error.
    rounded = [["연도", "재산피해(억원)"], ["2011", "2,668"], ["2012", "2,565"], ["2013", "2,895"], ["합계", "8,129"]]
    assert check_numbers(_save(tmp_path, rounded, name="r.hwpx")).status == "consistent"
    # A total row no column of which agrees adds other rows than the ones read: held once, not N findings.
    nested = [["구분", "가", "나", "다"], ["합계", "10", "20", "30"], ["발생", "10", "20", "30"],
              ["사망", "1", "2", "3"], ["부상", "4", "5", "6"]]
    held = check_numbers(_save(tmp_path, nested, name="n.hwpx"))
    assert held.status == "unverified" and [hold.code for hold in held.held] == ["range_unknown"]
    # A row of whole-number shares need not add to exactly 100.
    shares = [["구분", "계", "저인망", "유자망", "기타"], ["2014", "341", "226", "83", "32"], ["2013", "487", "305", "141", "41"],
              ["비율", "100", "61", "29", "9"]]
    assert check_numbers(_save(tmp_path, shares, name="s.hwpx")).status == "consistent"
    # Rounded averages: the row adds up only within the rounding.
    means = [["구분", "계", "교통", "화재"], ["11월", "125,694", "99,572", "26,122"], ["12월", "118,507", "92,137", "26,370"],
             ["5년 평균", "25,139", "19,914", "5,224"]]
    assert check_numbers(_save(tmp_path, means, name="m.hwpx")).status == "consistent"
