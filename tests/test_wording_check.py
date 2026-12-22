# SPDX-License-Identifier: Apache-2.0
"""Read-only check of locked phrases and mixed terms in a saved document (#369)."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.wording_check import check_wording, load_rules, main

LOCKED = "사업비는 150만 원 이내로 지급한다."


def _save(tmp_path: Path, *paragraphs: str, cell: str = "", name: str = "doc.hwpx") -> Path:
    document = HwpxDocument.new()
    for text in paragraphs:
        document.add_paragraph(text)
    if cell:
        table = document.add_table(2, 2)
        table.cell(1, 1).text = cell
    path = tmp_path / name
    document.save(path)
    return path


def test_an_untouched_phrase_is_preserved_with_its_place(tmp_path: Path) -> None:
    path = _save(tmp_path, "1. 지원 내용", f"가. {LOCKED} 초과분은 자부담한다.")
    report = check_wording(path, locked=[LOCKED])
    (item,) = report.locked
    assert report.status == "clean" and report.ok
    assert item.status == "preserved" and not item.whitespace_only
    assert item.locations[0]["where"] == "body" and item.locations[0]["paragraph"] >= 1
    assert LOCKED in item.locations[0]["excerpt"]


def test_a_changed_number_is_a_suspected_change_with_the_difference(tmp_path: Path) -> None:
    path = _save(tmp_path, "1. 지원 내용", "사업비는 100만 원 이내로 지급한다.", "2. 기타 사항은 따로 정한다.")
    report = check_wording(path, locked=[{"id": "budget-cap", "text": LOCKED}])
    (item,) = report.locked
    assert report.status == "findings" and not report.ok
    assert item.status == "changed_suspected" and item.numbers_changed and item.id == "budget-cap"
    assert item.found == "사업비는 100만 원 이내로 지급한다."
    assert list(item.differences) == [{"op": "replace", "expected": "150", "found": "100"}]
    assert item.locations[0]["where"] == "body"
    payload = item.to_dict()
    assert payload["numbersChanged"] is True and payload["similarity"] > 0.8


def test_spacing_and_line_breaks_alone_are_told_apart_from_a_change(tmp_path: Path) -> None:
    path = _save(tmp_path, "사업비는 150만원 이내로  지급한다.")
    (item,) = check_wording(path, locked=[LOCKED]).locked
    assert item.status == "preserved" and item.whitespace_only
    assert item.found == "사업비는 150만원 이내로  지급한다."
    assert item.to_dict()["whitespaceOnly"] is True

    split = _save(tmp_path, "사업비는 150만 원 이내로", "지급한다.", name="split.hwpx")
    (item,) = check_wording(split, locked=[LOCKED]).locked
    assert item.status == "preserved" and item.whitespace_only and len(item.locations) == 2


def test_changed_words_without_numbers_do_not_claim_a_number_change(tmp_path: Path) -> None:
    path = _save(tmp_path, "사업비는 150만 원 범위에서 지급할 수 있다.")
    (item,) = check_wording(path, locked=[LOCKED]).locked
    assert item.status == "changed_suspected" and not item.numbers_changed
    assert item.differences


def test_a_phrase_with_no_near_match_is_missing(tmp_path: Path) -> None:
    path = _save(tmp_path, "참가 신청은 누리집에서 받는다.", "문의는 담당자에게 한다.")
    (item,) = check_wording(path, locked=[LOCKED]).locked
    assert item.status == "missing" and item.locations == () and item.found is None


def test_a_phrase_in_a_table_cell_is_located_by_cell(tmp_path: Path) -> None:
    path = _save(tmp_path, "붙임", cell="사업비는 200만 원 이내로 지급한다.")
    (item,) = check_wording(path, locked=[LOCKED]).locked
    assert item.status == "changed_suspected"
    place = item.locations[0]
    assert (place["where"], place["table"], place["row"], place["column"]) == ("cell", 0, 1, 1)


def test_mixed_terms_are_reported_per_term_with_places(tmp_path: Path) -> None:
    path = _save(tmp_path, "디지털 도우미를 학급마다 둔다.", "디지털 지원단은 매주 모인다.", "디지털도우미 연수는 3월에 한다.")
    report = check_wording(path, term_groups=[["디지털 도우미", "디지털 지원단"]])
    (group,) = report.term_groups
    assert report.status == "findings" and group.mixed
    assert [(entry["term"], entry["count"]) for entry in group.used] == [("디지털 도우미", 2), ("디지털 지원단", 1)]
    assert group.used[1]["locations"][0]["paragraph"] > group.used[0]["locations"][0]["paragraph"]


def test_one_term_used_throughout_is_not_mixed(tmp_path: Path) -> None:
    path = _save(tmp_path, "디지털 도우미를 둔다.", "디지털 도우미는 매주 모인다.")
    report = check_wording(path, term_groups=[{"name": "프로그램 이름", "terms": ["디지털 도우미", "디지털 지원단"]}])
    assert report.status == "clean" and not report.term_groups[0].mixed
    assert report.term_groups[0].to_dict()["name"] == "프로그램 이름"


def test_quotes_and_exception_phrases_are_not_counted(tmp_path: Path) -> None:
    path = _save(
        tmp_path,
        "디지털 도우미를 학급마다 둔다.",
        "작년 계획서에는 “디지털 지원단”이라고 적었다.",
        "근거: 디지털 지원단 운영 규정 제3조",
    )
    groups = [["디지털 도우미", "디지털 지원단"]]
    report = check_wording(path, term_groups=groups, exclude=["디지털 지원단 운영 규정"])
    assert report.status == "clean" and report.term_groups[0].excluded == 2

    assert check_wording(path, term_groups=groups).term_groups[0].mixed  # 규정 이름을 예외로 주지 않으면
    strict = check_wording(path, term_groups=groups, exclude=["디지털 지원단 운영 규정"], ignore_quoted=False)
    assert strict.term_groups[0].mixed


def test_a_longer_term_is_not_also_counted_as_the_shorter_one(tmp_path: Path) -> None:
    path = _save(tmp_path, "방과후학교 강사를 뽑는다.", "방과후 강사 수당은 따로 정한다.")
    (group,) = check_wording(path, term_groups=[["방과후", "방과후학교"]]).term_groups
    assert {entry["term"]: entry["count"] for entry in group.used} == {"방과후": 1, "방과후학교": 1}


def test_required_terms_give_places_and_never_a_verdict(tmp_path: Path) -> None:
    path = _save(tmp_path, "1. 추진 목적", "학생의 디지털 역량을 기른다.")
    required = [{"criterion": "사업 타당성", "terms": ["목적", "필요성"]}]
    report = check_wording(path, required_terms=required)
    assert report.status == "nothing_to_check" and report.ok  # 필수어는 판정에 들어가지 않는다
    (entry,) = report.required_terms
    assert [(term["term"], term["count"]) for term in entry.terms] == [("목적", 1), ("필요성", 0)]
    assert entry.terms[0]["locations"][0]["excerpt"].startswith("1. 추진 목적")
    payload = report.to_dict()
    assert "충족했다는 뜻은 아닙니다" in payload["requiredTermsNote"]
    assert "status" not in payload["requiredTerms"][0] and "ok" not in payload["requiredTerms"][0]

    missing_only = check_wording(path, locked=["학생의 디지털 역량을 기른다."], required_terms={"효과": ["기대 효과"]})
    assert missing_only.status == "clean"


def test_the_document_is_not_changed(tmp_path: Path) -> None:
    path = _save(tmp_path, "사업비는 100만 원 이내로 지급한다.")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    check_wording(path, locked=[LOCKED], term_groups=[["가", "나"]])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before

    document = HwpxDocument.open(path)
    assert check_wording(document, locked=[LOCKED]).status == "findings"
    assert document.paragraphs  # 넘겨받은 문서는 닫지 않는다


@pytest.mark.parametrize(
    "rules",
    [
        {"termGroups": [["하나"]]},
        {"locked": [""]},
        {"locked": "문구"},
        {"requiredTerms": [{"terms": ["목적"]}]},
        {"lockd": []},
        {"ignoreQuoted": "yes"},
    ],
)
def test_bad_rules_are_refused(rules: dict) -> None:
    with pytest.raises(ValueError):
        load_rules(rules)


def test_cli_reads_rules_and_sets_the_exit_status(tmp_path: Path) -> None:
    path = _save(tmp_path, "사업비는 100만 원 이내로 지급한다.", "디지털 도우미와 디지털 지원단")
    rules = tmp_path / "rules.json"
    rules.write_text(json.dumps({"locked": [LOCKED], "termGroups": [["디지털 도우미", "디지털 지원단"]],
                                 "requiredTerms": [{"criterion": "예산", "terms": ["사업비"]}]}, ensure_ascii=False),
                     encoding="utf-8")
    out = io.StringIO()
    assert main(["check-wording", str(path), "--rules", str(rules), "--json"], stdout=out) == 1
    payload = json.loads(out.getvalue())
    assert payload["schemaVersion"] == "hwpx.wording-check.v1" and payload["status"] == "findings"
    assert payload["summary"] == {"preserved": 0, "changedSuspected": 1, "missing": 0, "mixedTermGroups": 1}
    assert payload["requiredTerms"][0]["terms"][0]["count"] == 1

    out = io.StringIO()
    assert main([str(path), "--locked", "사업비는 100만 원 이내로 지급한다."], stdout=out) == 0
    assert "[그대로]" in out.getvalue()

    out = io.StringIO()
    assert main([str(path), "--same-terms", "디지털 도우미,디지털 지원단"], stdout=out) == 1
    assert "[혼용]" in out.getvalue()


def test_cli_errors_are_exit_2(tmp_path: Path) -> None:
    path = _save(tmp_path, "글")
    out, err = io.StringIO(), io.StringIO()
    assert main([str(tmp_path / "none.hwpx"), "--json"], stdout=out, stderr=err) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "input_not_found"

    bad = tmp_path / "rules.json"
    bad.write_text('{"termGroups": [["하나"]]}', encoding="utf-8")
    out = io.StringIO()
    assert main([str(path), "--rules", str(bad), "--json"], stdout=out, stderr=err) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "rules_invalid"

    broken = tmp_path / "broken.hwpx"
    broken.write_bytes(b"not a zip")
    out = io.StringIO()
    assert main([str(broken), "--json"], stdout=out, stderr=err) == 2
    assert json.loads(out.getvalue())["error"]["code"] == "input_unreadable"

    assert main([], stdout=out, stderr=err) == 2


def test_hwpx_command_delegates_check_wording(tmp_path: Path) -> None:
    from hwpx_automation.office.agent.cli import main as hwpx_main

    path = _save(tmp_path, LOCKED)
    out = io.StringIO()
    assert hwpx_main(["check-wording", str(path), "--locked", LOCKED, "--json"], stdout=out) == 0
    assert json.loads(out.getvalue())["locked"][0]["status"] == "preserved"
