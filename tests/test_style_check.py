# SPDX-License-Identifier: Apache-2.0
"""Read-only check for wording worth another look."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation.style_check import StyleRule, check_style, default_rules, load_style_rules, main


def _save(tmp_path: Path, *paragraphs: str, name: str = "doc.hwpx") -> Path:
    document = HwpxDocument.new()
    for text in paragraphs:
        document.add_paragraph(text)
    path = tmp_path / name
    document.save(path)
    return path


def _rules(path: Path, **options) -> dict[str, int]:
    return {item.rule: item.count for item in check_style(path, **options).findings}


@pytest.mark.parametrize("text, rule", [
    ("참여율이 높은 것으로 보여진다.", "double-passive"),
    ("과제를 수행함에 있어 자료를 활용한다.", "in-doing"),
    ("수업에 있어서 질문은 중요하다.", "in-regard"),
    ("추가 인력을 필요로 한다.", "in-need-of"),
    ("원격으로 참여하는 것이 가능하다.", "possible-to"),
    ("기기를 가지고 있는 학생이 많다.", "have"),
    ("비로 인해 행사를 미루었다.", "caused-by"),
    ("설문을 통해 확인하고 면담을 통해 보완한다.", "through"),
    ("성공적이라고 할 수 있다.", "hedged-ending"),
    ("이 결과는 시사하는 바가 크다.", "significance"),
    ("핵심은 참여이다.", "announcing"),
    ("단순한 행사가 아니라 배움의 과정이다.", "not-just"),
    ("보다 더 나은 환경을 만든다.", "doubled-comparative"),
    ("지금 바로 신청하세요.", "promotion"),
    ("신청하세요 🎉", "emoji"),
    ("운영 결과 — 참여 학생이 늘었다.", "dash"),
    ("많은 참여 바랍니다!", "exclamation"),
])
def test_each_rule_finds_its_wording(tmp_path: Path, text: str, rule: str) -> None:
    assert rule in _rules(_save(tmp_path, text))


@pytest.mark.parametrize("text", [
    "결과를 보여 준다. 된 것으로 보인다. 잘 쓰인다.",
    "설문을 통해 확인한다. 학생에 대한 지원을 늘린다.",
    "교실에 있는 기기를 쓴다. 우천 시 강당에서 한다.",
    "이번 달에는 지난달보다 더 많은 학생이 왔다.",
    "담당자는 “지금 바로 할 수 있다”라고 답했다.",
    "— 3 —",
    "3—5쪽을 읽는다.",
])
def test_ordinary_wording_is_left_alone(tmp_path: Path, text: str) -> None:
    report = check_style(_save(tmp_path, text))
    assert report.status == "clean", report.to_dict()


def test_a_place_and_the_quoted_count_are_given_and_the_file_is_untouched(tmp_path: Path) -> None:
    path = _save(tmp_path, "첫 문단이다.", "효과가 있는 것으로 보여진다.", "그는 “그렇게 보여진다”라고 썼다.")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    report = check_style(path)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    (item,) = report.findings
    assert (report.status, report.ok, report.excluded) == ("findings", False, 1)
    assert item.severity == "fix" and item.count == 1 and "보인다" in item.suggestion
    (place,) = item.locations
    assert place["found"] == "보여진" and place["where"] == "body" and "보여진다" in place["excerpt"]


def test_only_things_to_review_do_not_fail_the_check(tmp_path: Path) -> None:
    report = check_style(_save(tmp_path, "비로 인해 행사를 미루었다."))
    assert (report.status, report.ok, report.summary) == ("review", True, {"fix": 0, "review": 1})


def test_repeated_words_are_reported_only_past_their_count(tmp_path: Path) -> None:
    few = _save(tmp_path, *["다양한 자료를 쓴다."] * 5, name="few.hwpx")
    many = _save(tmp_path, *["다양한 자료를 쓴다."] * 6, name="many.hwpx")
    assert "empty-modifier" not in _rules(few) and _rules(many)["empty-modifier"] == 6


def test_official_notation_is_checked_only_in_official_documents(tmp_path: Path) -> None:
    path = _save(tmp_path, "일시: 2026. 3. 2.(월) 9:00", "마감: 오후 5시 30분", "기간: 2026. 3. 2. ~ 3. 6.", "혼합 비율은 1:20이다.",
                 "수업은 오전 2시간이다.")
    assert _rules(path, kind="official") == {"time-12h": 1, "time-one-digit": 1, "range-tilde": 1}
    assert _rules(path, kind="report") == {} == _rules(path, kind="letter")
    right = _save(tmp_path, "일시: 2026. 3. 2.(월) 09:00~17:30", "기간: 2026. 3. 2.~3. 6.", name="right.hwpx")
    assert _rules(right, kind="official") == {}


def test_long_sentences_ignore_the_periods_of_dates(tmp_path: Path) -> None:
    long = "학교는 2026. 3. 2.부터 " + "자료를 모으고 " * 20 + "정리한다."
    short = "학교는 자료를 모은다. " * 20
    report = check_style(_save(tmp_path, long, short))
    (item,) = report.findings
    assert item.rule == "long-sentence" and item.count == 1 and item.locations[0]["length"] == len(long)


def test_mixed_endings_point_at_the_fewer_ones(tmp_path: Path) -> None:
    path = _save(tmp_path, "- 자료를 수집함", "- 결과를 분석함", "- 계획에 반영한다.", "본문은 이렇게 끝난다.")
    (item,) = check_style(path).findings
    assert item.rule == "mixed-endings" and item.count == 1 and "반영한다" in item.locations[0]["excerpt"]
    assert "mixed-endings" not in _rules(path, kind="letter")
    apart = _save(tmp_path, "- 자료를 수집함", "본문이다.", "- 계획에 반영한다.", "- 결과를 알린다.", name="apart.hwpx")
    assert "mixed-endings" not in _rules(apart)


def test_mixed_endings_are_seen_down_a_table_column(tmp_path: Path) -> None:
    document = HwpxDocument.new()
    table = document.add_table(3, 2)
    for row, text in enumerate(["자료를 수집함", "결과를 분석한다.", "계획에 반영함"]):
        table.cell(row, 0).text = f"{row + 1}단계"
        table.cell(row, 1).text = text
    document.save(tmp_path / "table.hwpx")
    (item,) = check_style(tmp_path / "table.hwpx").findings
    assert item.locations[0]["row"] == 1 and item.locations[0]["column"] == 1


def test_rules_can_be_added_replaced_and_turned_off(tmp_path: Path) -> None:
    path = _save(tmp_path, "학생들이 참여한다!", "다양한 가족 지원 사업으로 인해 바뀐다.")
    options = load_style_rules({
        "rules": [{"id": "our-term", "pattern": "학생들", "severity": "fix"}], "disable": ["exclamation"],
        "exclude": ["다양한 가족 지원 사업으로 인해"], "sentenceMax": 100})
    report = check_style(path, **options)
    assert [item.rule for item in report.findings] == ["our-term"] and report.excluded == 2
    replaced = check_style(path, rules=[StyleRule("exclamation", "부호", "없는말", "", "")])
    assert "exclamation" not in [item.rule for item in replaced.findings]


@pytest.mark.parametrize("rules", [
    {"nope": 1}, {"rules": [{"id": "a"}]}, {"rules": [{"id": "a", "pattern": "("}]},
    {"rules": [{"id": "a", "pattern": "a", "severity": "bad"}]}, {"rules": [{"id": "a", "pattern": "a", "atLeast": 0}]},
    {"rules": [{"id": "a", "pattern": "a", "kinds": ["novel"]}]}, {"exclude": "하나"},
])
def test_bad_rules_are_refused(rules: dict) -> None:
    with pytest.raises(ValueError):
        load_style_rules(rules)


def test_bad_options_are_refused(tmp_path: Path) -> None:
    path = _save(tmp_path, "본문")
    for options in ({"kind": "novel"}, {"disable": ["no-such-rule"]}, {"sentence_max": 5}):
        with pytest.raises(ValueError):
            check_style(path, **options)
    assert len({rule.id for rule in default_rules("official")}) == len(default_rules("official"))


def _run(*arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(["check-style", *arguments], prog="hwpx", stdout=out, stderr=err), out.getvalue(), err.getvalue()


def test_the_command_reports_and_sets_its_exit_status(tmp_path: Path) -> None:
    bad, fine = _save(tmp_path, "그렇게 보여진다."), _save(tmp_path, "그렇게 보인다.", name="fine.hwpx")
    code, text, _ = _run(str(bad), "--json")
    payload = json.loads(text)
    assert code == 1 and payload["schemaVersion"] == "hwpx.style-check.v1" and payload["findings"][0]["rule"] == "double-passive"
    assert _run(str(fine))[0] == 0
    assert "이중 피동 1곳" in _run(str(bad))[1]
    assert _run(str(bad), "--disable", "double-passive")[0] == 0


def test_the_command_explains_what_it_cannot_use(tmp_path: Path) -> None:
    path = _save(tmp_path, "본문")
    broken, rules = tmp_path / "broken.hwpx", tmp_path / "rules.json"
    broken.write_bytes(b"not a package")
    rules.write_text('{"sentenceMax": 3}', encoding="utf-8")
    for arguments, expected in (
        ((str(tmp_path / "none.hwpx"),), "input_not_found"), ((str(broken),), "input_unreadable"),
        ((str(path), "--disable", "nope"), "rules_invalid"), ((str(path), "--rules", str(rules)), "rules_invalid"),
        ((str(path), "--kind", "novel"), "usage"),
    ):
        code, text, _ = _run(*arguments, "--json")
        assert code == 2 and json.loads(text)["error"]["code"] == expected


def test_the_hwpx_command_reaches_the_check(tmp_path: Path) -> None:
    from hwpx_automation.office.agent.cli import main as hwpx_main

    out = io.StringIO()
    assert hwpx_main(["check-style", str(_save(tmp_path, "그렇게 보여진다."))], stdout=out, stderr=io.StringIO()) == 1
    assert "문장 점검" in out.getvalue()
