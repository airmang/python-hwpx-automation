# SPDX-License-Identifier: Apache-2.0
"""Citations in the text against the list of references. Every author here is made up."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.citation_check import check_citations, main

REFERENCES = (
    "참고문헌", "김가람·이나라(2024). 가상 수업 연구. 가상학회지, 3(1), 1-20.", "- 박다온(2023a). 가상 평가 보고서.",
    "예시교육원(2025). 가상 통계 자료집.", "Rivers, J., & Stone, K. (2020). An imaginary study.",
)


def _save(tmp_path: Path, *paragraphs: str, name: str = "doc.hwpx") -> Path:
    document = HwpxDocument.new()
    for text in paragraphs:
        document.add_paragraph(text)
    path = tmp_path / name
    document.save(path)
    return path


def _found(path: Path) -> list[tuple[str, str]]:
    return [(item.code, item.text) for item in check_citations(path).findings]


def test_matching_citations_are_clean_and_the_file_is_untouched(tmp_path: Path) -> None:
    path = _save(tmp_path, "차례", "참고문헌", "질문이 늘었다(김가람 외, 2024; 박다온, 2023a).", "예시교육원(2025)은 다르게 보았다.",
                 "비슷한 연구도 있다(Rivers & Stone, 2020, p. 12).", *REFERENCES)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    report = check_citations(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    assert (report.status, report.ok, report.citations) == ("clean", True, 4), report.to_dict()
    assert [(item.author, item.year, item.cited) for item in report.references] == [
        ("김가람", "2024", True), ("박다온", "2023a", True), ("예시교육원", "2025", True), ("Rivers", "2020", True)]


def test_each_mismatch_is_named_with_its_place(tmp_path: Path) -> None:
    path = _save(tmp_path, "늘었다(최라온, 2022).", "김가람과 이나라(2023)는 줄었다고 했다.", "박다온(2023a)의 정의를 따른다.",
                 "비슷하다(Rivers, 2020).", *REFERENCES)
    report = check_citations(path)
    assert [(item.code, item.text) for item in report.findings] == [
        ("missing_reference", "(최라온, 2022)"), ("year_mismatch", "김가람과 이나라(2023)"),
        ("uncited_reference", "예시교육원(2025). 가상 통계 자료집.")]
    assert report.findings[1].listed_years == ("2024",)
    assert report.findings[0].location["where"] == "body"
    assert report.summary == {"missing_reference": 1, "year_mismatch": 1, "uncited_reference": 1, "unconfirmed": 0}


def test_an_explanation_before_the_author_does_not_hide_it(tmp_path: Path) -> None:
    path = _save(tmp_path, "어렵다는 답이 많았다(38%가 어려워함, 김가람 외, 2024).", *REFERENCES[:2])
    assert _found(path) == []


@pytest.mark.parametrize("text", [
    "규정은 개정(2022)되었다.", "행사는 (2025. 3. 2.) 열렸다.", "참여는 (1학년, 24명)이었다.", "행사(3. 2., 2025)를 했다.",
])
def test_years_that_cite_nothing_are_left_alone(tmp_path: Path, text: str) -> None:
    assert _found(_save(tmp_path, text, "김가람(2024)을 따른다.", *REFERENCES[:2])) == []


def test_marks_left_to_fill_in_are_found(tmp_path: Path) -> None:
    path = _save(tmp_path, "김가람(2024)을 따른다.", *REFERENCES[:2], "박다온(2023). 제목 [출처 확인]", "○○(2021). 제목")
    codes = [code for code, _ in _found(path)]
    assert codes.count("unconfirmed") == 2


def test_the_list_ends_at_an_appendix_and_unread_lines_are_listed(tmp_path: Path) -> None:
    path = _save(tmp_path, "김가람(2024)을 따른다.", "Ⅴ. 참고문헌", REFERENCES[1], "가상 누리집 https://example.org", "부록 1", "학교(2025) 설문지")
    report = check_citations(path)
    assert [item.author for item in report.references] == ["김가람"]
    assert [item["text"] for item in report.unread_references] == ["가상 누리집 https://example.org"]


def test_the_plain_entry_form_is_read(tmp_path: Path) -> None:
    path = _save(tmp_path, "근거가 있다(김가람, 2024).", "참고 문헌", "1. 김가람, 가상 수업의 이해, 가상출판사, 2024.")
    assert check_citations(path).status == "clean"


def test_a_missing_list_and_an_empty_document_are_told_apart(tmp_path: Path) -> None:
    without = check_citations(_save(tmp_path, "늘었다(최라온, 2022)."))
    assert (without.status, without.has_reference_list) == ("findings", False)
    assert check_citations(_save(tmp_path, "본문", name="none.hwpx")).status == "nothing_to_check"


def _run(*arguments: str) -> tuple[int, str]:
    out = io.StringIO()
    return main(["check-citations", *arguments], prog="hwpx", stdout=out, stderr=io.StringIO()), out.getvalue()


def test_the_command_reports_and_sets_its_exit_status(tmp_path: Path) -> None:
    from hwpx_automation.office.agent.cli import main as hwpx_main

    bad = _save(tmp_path, "김가람(2021)을 따른다.", *REFERENCES[:2])
    code, text = _run(str(bad), "--json")
    assert code == 1 and json.loads(text)["findings"][0]["listedYears"] == ["2024"]
    assert "목록에는 2024년" in _run(str(bad))[1]
    good = _save(tmp_path, "김가람(2024)을 따른다.", *REFERENCES[:2], name="good.hwpx")
    assert hwpx_main(["check-citations", str(good)], stdout=io.StringIO(), stderr=io.StringIO()) == 0
    broken = tmp_path / "broken.hwpx"
    broken.write_bytes(b"not a package")
    for arguments, expected in (((str(tmp_path / "x.hwpx"),), "input_not_found"), ((str(broken),), "input_unreadable"), ((), "usage")):
        code, text = _run(*arguments, "--json")
        assert code == 2 and json.loads(text)["error"]["code"] == expected
