# SPDX-License-Identifier: Apache-2.0
"""문장 점검(style check): 번역투, 이중 피동, 빈 꾸밈말 같은 어색한 문장을 읽기만 하고 찾는다.

사람이 쓴 글이든 AI가 쓴 초안이든, 내보내기 전에 다시 볼 만한 표현을 위치와 바꿀 말과 함께
돌려준다. 파일은 열어 읽기만 하며 문장을 고치지 않는다.

* ``fix`` 는 맞춤법이나 공문서 표기에 어긋나 고치면 되는 것, ``review`` 는 문맥에 따라 맞을 수도 있어
  사람이 보고 정할 것이다. ``review`` 만 있으면 ``status`` 는 ``review`` 이고 ``ok`` 는 참이다.
* 문서 갈래(``kind``)에 따라 보는 규칙이 다르다: ``report``(보고서·계획서), ``letter``(가정통신문·안내문),
  ``official``(공문).
* 따옴표 안의 인용과 ``exclude`` 로 준 구절은 세지 않는다.
* 누가 썼는지(사람인지 AI인지) 판정하지 않는다.

날짜·금액·항목 기호·붙임·쌍점 띄어쓰기는 공문 표기 검사(``lint_official_text``)가 본다.

    from hwpx_automation.style_check import check_style

    report = check_style("plan.hwpx", kind="report")
    report.status      # "clean" | "review" | "findings"
    report.to_dict()

명령줄: ``hwpx check-style plan.hwpx --kind report --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator, Literal, Mapping, Sequence, TextIO

__all__ = [
    "STYLE_CHECK_SCHEMA_VERSION",
    "STYLE_KINDS",
    "StyleCheckReport",
    "StyleFinding",
    "StyleRule",
    "check_style",
    "default_rules",
    "load_style_rules",
    "main",
]

STYLE_CHECK_SCHEMA_VERSION = "hwpx.style-check.v1"

StyleStatus = Literal["clean", "review", "findings"]
Severity = Literal["fix", "review"]
Scope = Literal["paragraph", "document"]

STYLE_KINDS = ("report", "letter", "official")
#: 이보다 긴 문장(공백 포함 글자 수)은 나눌 수 있는지 보라고 알린다.
DEFAULT_SENTENCE_MAX = 120

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2

_MAX_LOCATIONS = 50
_REPORT_OFFICIAL = frozenset({"report", "official"})
_ALL = frozenset(STYLE_KINDS)


@dataclass(frozen=True, slots=True)
class StyleRule:
    """표현 하나를 찾는 규칙."""

    id: str
    category: str
    pattern: str
    why: str
    suggestion: str
    severity: Severity = "review"
    kinds: frozenset[str] = _ALL
    #: *scope* 안에서 이만큼 나와야 알린다. 1이면 나올 때마다.
    at_least: int = 1
    scope: Scope = "paragraph"
    #: 이 글이 같은 문단에 있을 때만 본다.
    context: str | None = None


_TIME_CONTEXT = r"시간|시각|일시|일정|오전|오후|까지|부터|[(（][월화수목금토일][)）]"

_DEFAULT_RULES = (
    # 이중 피동: 피동이 두 번 겹친 꼴이라 문맥과 상관없이 고친다.
    StyleRule("double-passive", "이중 피동", r"(?:되어|보여|쓰여|잊혀|나뉘어|놓여|믿겨|불리워|짜여|닫혀|묶여)[지진질짐집져졌]",
              "피동이 두 번 겹쳤습니다.", "'된다', '보인다', '쓰인다'처럼 한 번만 씁니다.", "fix"),
    # 번역투
    StyleRule("in-doing", "번역투", r"(?:함|하는 데)에? ?있어서?(?=[ ,])", "외국어를 그대로 옮긴 말투입니다.",
              "'~할 때', '~하는 데'로 씁니다."),
    StyleRule("in-regard", "번역투", r"[가-힣]에 있어서(?=[ ,는의])", "외국어를 그대로 옮긴 말투입니다.", "'~에서', '~은/는'으로 씁니다."),
    StyleRule("in-need-of", "번역투", r"[을를] 필요로 (?:하|한|할|함|합|했)", "외국어를 그대로 옮긴 말투입니다.",
              "'~이/가 필요하다'로 씁니다."),
    StyleRule("possible-to", "번역투", r"하는 것이 가능(?:하|한|할|함|합|했)|할 수 있는 가능성", "뜻이 겹치거나 돌려 말했습니다.",
              "'~할 수 있다'로 씁니다."),
    StyleRule("have", "번역투", r"[을를] (?:가지고|갖고) 있(?:다|습|는|으|음)",
              "외국어를 그대로 옮긴 말투일 수 있습니다.", "'~이/가 있다'로 쓸 수 있는지 봅니다."),
    StyleRule("caused-by", "번역투", r"(?:으로|로) 인(?:해|하여)|에 의(?:해|하여)(?= )", "돌려 말한 피동일 수 있습니다.",
              "'~ 때문에', '~로', 또는 행위자를 주어로 씁니다. 법령을 인용한 말이면 그대로 둡니다."),
    StyleRule("through", "번역투", r"[을를] 통(?:해|하여)", "한 문단에 여러 번 쓰였습니다.", "'~으로', '~해서'로 나눠 씁니다.", at_least=2),
    StyleRule("about", "번역투", r"에 대(?:한|해|하여)", "한 문단에 여러 번 쓰였습니다.", "'~의', '~을/를'로 줄일 수 있는지 봅니다.", at_least=3),
    # 상투적인 끝맺음과 예고
    StyleRule("hedged-ending", "상투적 표현", r"(?:이?라고|다고) (?:할|볼) 수 있(?:다|습니다|음|을 것)|(?:것으로) (?:사료|판단)(?:된다|됩니다|됨)",
              "결론을 돌려 말했습니다.", "근거가 있으면 '~이다', '~한다'로 바로 씁니다."),
    StyleRule("significance", "상투적 표현", r"시사하는 바가 크|주목할 만하|의미가 깊", "무엇이 왜 중요한지 말하지 않습니다.",
              "중요한 내용과 수치를 바로 씁니다."),
    StyleRule("announcing", "상투적 표현", r"(?:핵심은|중요한 (?:것|점)은|주목할 점은|눈여겨볼 (?:것|점)은)", "내용 앞에 예고만 붙였습니다.",
              "예고 없이 내용을 바로 씁니다."),
    StyleRule("not-just", "상투적 표현", r"단순(?:히|한) [^.\n]{1,30}[이가] 아니라|단순한 [^.\n]{1,20}[을를] 넘어|그 이상의 (?:의미|가치)",
              "없는 주장을 부정하며 강조하는 말투입니다.", "하려는 말만 씁니다."),
    StyleRule("connector", "상투적 표현", r"이를 (?:통해|바탕으로|위해)|이에 따라", "문장을 잇는 말이 되풀이됩니다.",
              "앞 문장과 합치거나 뺍니다.", at_least=5, scope="document"),
    # 뜻이 빈 꾸밈말
    StyleRule("empty-modifier", "빈 꾸밈말",
              r"다양한|(?:적극|체계|효과|지속|실질|유기|종합|성공)적(?:인|으로)(?=[ ,])", "여러 번 쓰였지만 어떻게 하는지는 말하지 않습니다.",
              "빼거나 횟수·대상·방법으로 바꿉니다.", at_least=6, scope="document"),
    StyleRule("doubled-comparative", "빈 꾸밈말", r"(?<![가-힣])(?:보다 더|한층 더)(?= )", "견주는 말이 겹쳤거나 견줄 대상이 없습니다.",
              "'더'만 쓰거나 견줄 대상과 수치를 씁니다."),
    StyleRule("ornament", "빈 꾸밈말", r"(?<![가-힣])(?:오롯이|촘촘(?:한|히|하게)|톺아보|살아 숨 ?쉬)", "보고서와 공문에는 어울리지 않는 꾸밈말입니다.",
              "사실을 그대로 씁니다.", kinds=_REPORT_OFFICIAL),
    # 홍보 문구
    StyleRule("promotion", "홍보 말투", r"놓치지 마세요|지금 바로|만나 ?보세요|놀러 오세요|한눈에 보는|숫자로 보는",
              "광고 문구처럼 읽힙니다.", "무엇을 언제 어디서 하는지 씁니다."),
    # 문장 부호
    StyleRule("emoji", "문장 부호", "[\U0001F300-\U0001FAFF\u2728\u2705\u274C\u2757\u2753\u2B50\u26A1\u2764]", "이모지가 들어 있습니다.",
              "빼거나 글로 씁니다. 글꼴에 따라 네모로 찍힐 수 있습니다.", "fix"),
    StyleRule("dash", "문장 부호", r"(?<=[가-힣A-Za-z0-9)\]])\s*[—―]\s*(?=[가-힣A-Za-z(])", "줄표로 문장을 이었습니다.",
              "쉼표나 괄호를 쓰거나 문장을 나눕니다.", kinds=_REPORT_OFFICIAL),
    StyleRule("exclamation", "문장 부호", r"(?<=[가-힣])(?:!|…|\.\.\.)", "느낌표나 말줄임표가 들어 있습니다.", "마침표로 끝냅니다.",
              kinds=_REPORT_OFFICIAL),
    # 공문서 표기: 날짜·쌍점은 공문 표기 검사가 본다.
    StyleRule("time-12h", "표기", r"(?:오전|오후) ?\d{1,2} ?(?:시(?!간)|:)(?: ?\d{1,2} ?분?)?", "공문서의 시각은 24시각제로 씁니다.",
              "'14:00'처럼 씁니다.", "fix", kinds=frozenset({"official"})),
    StyleRule("time-one-digit", "표기", r"(?<![\d:.])\d:[0-5]\d(?![\d:])", "시각의 시는 두 자리로 씁니다.", "'09:00'처럼 씁니다.",
              "fix", kinds=frozenset({"official"}), context=_TIME_CONTEXT),
    StyleRule("range-tilde", "표기", r"(?<=\d\.) *[~∼～] +(?=\d)|(?<=\d\.) +[~∼～] *(?=\d)", "기간의 물결표는 앞뒤를 붙여 씁니다.",
              "'2026. 3. 2.~3. 6.'처럼 씁니다.", "fix", kinds=frozenset({"official"})),
)


# ---------------------------------------------------------------------------
# 결과
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StyleFinding:
    """규칙 하나에 걸린 것들."""

    rule: str
    category: str
    severity: Severity
    why: str
    suggestion: str
    count: int
    #: ``{"found", "excerpt", "where", "section", "paragraph" | "table"·"row"·"column"}`` 들.
    locations: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {"rule": self.rule, "category": self.category, "severity": self.severity, "why": self.why,
                "suggestion": self.suggestion, "count": self.count,
                "locations": [dict(item) for item in self.locations]}


@dataclass(frozen=True, slots=True)
class StyleCheckReport:
    status: StyleStatus
    kind: str
    findings: tuple[StyleFinding, ...] = ()
    paragraphs_read: int = 0
    #: 인용문이나 예외 구간 안이라 세지 않은 횟수.
    excluded: int = 0
    summary: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status != "findings"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": STYLE_CHECK_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "kind": self.kind,
            "summary": dict(self.summary),
            "findings": [item.to_dict() for item in self.findings],
            "excluded": self.excluded,
            "paragraphsRead": self.paragraphs_read,
        }


# ---------------------------------------------------------------------------
# 규칙
# ---------------------------------------------------------------------------


def default_rules(kind: str = "report") -> tuple[StyleRule, ...]:
    """*kind* 문서에서 보는 기본 규칙들."""

    _require_kind(kind)
    return tuple(rule for rule in _DEFAULT_RULES if kind in rule.kinds)


def _require_kind(kind: Any) -> None:
    if kind not in STYLE_KINDS:
        raise ValueError(f"kind must be one of {', '.join(STYLE_KINDS)}; got {kind!r}")


def _strings(value: Any, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, Mapping)) or not isinstance(value, Sequence):
        raise ValueError(f"{name} must be a list of strings")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"{name} must hold non-empty strings")
    return tuple(value)


_RULE_KEYS = {"id", "category", "pattern", "why", "suggestion", "severity", "kinds", "atLeast", "scope"}


def _custom_rule(value: Any) -> StyleRule:
    if isinstance(value, StyleRule):
        rule = value
    else:
        if not isinstance(value, Mapping):
            raise ValueError("each rule must be an object")
        unknown = sorted(set(value) - _RULE_KEYS)
        if unknown:
            raise ValueError(f"unknown keys in a rule: {', '.join(unknown)}")
        for key in ("id", "pattern"):
            if not isinstance(value.get(key), str) or not value[key].strip():
                raise ValueError(f"each rule needs a non-empty {key}")
        rule = StyleRule(
            value["id"], str(value.get("category", "사용자 규칙")), value["pattern"], str(value.get("why", "")),
            str(value.get("suggestion", "")), value.get("severity", "review"),
            frozenset(_strings(value.get("kinds"), "kinds") or STYLE_KINDS), value.get("atLeast", 1),
            value.get("scope", "paragraph"),
        )
    if rule.severity not in ("fix", "review"):
        raise ValueError(f"rule {rule.id!r}: severity must be fix or review")
    if rule.scope not in ("paragraph", "document"):
        raise ValueError(f"rule {rule.id!r}: scope must be paragraph or document")
    if isinstance(rule.at_least, bool) or not isinstance(rule.at_least, int) or rule.at_least < 1:
        raise ValueError(f"rule {rule.id!r}: atLeast must be a whole number of at least 1")
    if not rule.kinds <= _ALL:
        raise ValueError(f"rule {rule.id!r}: kinds must be among {', '.join(STYLE_KINDS)}")
    try:
        re.compile(rule.pattern)
    except re.error as error:
        raise ValueError(f"rule {rule.id!r}: pattern is not a regular expression: {error}") from None
    return rule


def load_style_rules(source: Any) -> dict[str, Any]:
    """규칙 JSON(경로 또는 ``dict``)을 :func:`check_style` 의 인자로 바꾼다.

    ``{"rules": [{"id", "pattern", "why", "suggestion", "severity", "kinds", "atLeast", "scope"}],
    "disable": ["dash"], "exclude": ["고유 명칭"], "sentenceMax": 120}``. 모르는 키가 있으면
    :class:`ValueError`.
    """

    if not isinstance(source, Mapping):
        with open(os.fspath(source), encoding="utf-8") as handle:
            source = json.load(handle)
        if not isinstance(source, Mapping):
            raise ValueError("rules must be a JSON object")
    unknown = sorted(set(source) - {"rules", "disable", "exclude", "sentenceMax"})
    if unknown:
        raise ValueError(f"unknown rule keys: {', '.join(unknown)}")
    rules = source.get("rules", [])
    if isinstance(rules, (str, Mapping)) or not isinstance(rules, Sequence):
        raise ValueError("rules must be a list")
    return {
        "rules": tuple(_custom_rule(item) for item in rules),
        "disable": _strings(source.get("disable"), "disable"),
        "exclude": _strings(source.get("exclude"), "exclude"),
        "sentence_max": source.get("sentenceMax", DEFAULT_SENTENCE_MAX),
    }


# ---------------------------------------------------------------------------
# 문단과 가린 구간
# ---------------------------------------------------------------------------

_QUOTED = re.compile(r"“[^“”\n]*”|‘[^‘’\n]*’|「[^「」\n]*」|『[^『』\n]*』|\"[^\"\n]*\"|https?://\S+")


@dataclass(frozen=True, slots=True)
class _Para:
    text: str
    location: dict[str, Any]
    masks: tuple[tuple[int, int], ...]


def _read(document: Any, exclude: Sequence[str]) -> list[_Para]:
    from .wording_check import iter_located_paragraphs

    phrases = [re.compile(r"\s*".join(re.escape(char) for char in phrase if not char.isspace())) for phrase in exclude]
    result = []
    for place, location in iter_located_paragraphs(document):
        text = str(getattr(place.paragraph, "text", "") or "")
        if text.strip():
            masks = tuple(match.span() for pattern in (_QUOTED, *phrases) for match in pattern.finditer(text))
            result.append(_Para(text, location, masks))
    return result


def _at(para: _Para, start: int, end: int, margin: int = 15) -> dict[str, Any]:
    low, high = max(0, start - margin), min(len(para.text), end + margin)
    excerpt = ("…" if low else "") + para.text[low:high].replace("\n", " ") + ("…" if high < len(para.text) else "")
    return {**para.location, "found": para.text[start:end].strip() or para.text[start:end], "excerpt": excerpt}


def _finding(rule: StyleRule, places: Sequence[dict[str, Any]]) -> StyleFinding:
    return StyleFinding(rule.id, rule.category, rule.severity, rule.why, rule.suggestion, len(places),
                        tuple(places[:_MAX_LOCATIONS]))


def _apply(rule: StyleRule, paragraphs: Sequence[_Para]) -> tuple[StyleFinding | None, int]:
    pattern = re.compile(rule.pattern)
    context = re.compile(rule.context) if rule.context else None
    places: list[dict[str, Any]] = []
    excluded = 0
    for para in paragraphs:
        if context is not None and not context.search(para.text):
            continue
        here = []
        for match in pattern.finditer(para.text):
            start, end = match.span()
            if start == end:
                continue
            if any(low <= start and end <= high for low, high in para.masks):
                excluded += 1
                continue
            here.append(_at(para, start, end))
        if rule.scope == "document" or len(here) >= rule.at_least:
            places.extend(here)
    if not places or (rule.scope == "document" and len(places) < rule.at_least):
        return None, excluded
    return _finding(rule, places), excluded


# ---------------------------------------------------------------------------
# 긴 문장과 섞인 끝맺음
# ---------------------------------------------------------------------------

_LONG = StyleRule("long-sentence", "긴 문장", "", "한 문장이 깁니다.", "두 문장으로 나눌 수 있는지 봅니다.")
_MIXED = StyleRule("mixed-endings", "끝맺음", "", "한 목록이나 표의 한 열에 '~한다.'와 '~함'이 섞였습니다.",
                   "한 가지 끝맺음으로 맞춥니다.")
#: 날짜의 마침표(``2026. 3. 2.``)에서는 나누지 않는다: 한글 뒤의 마침표만 문장 끝이다.
_SENTENCE_END = re.compile(r"(?<=[가-힣)”’\"])[.?!]+(?=\s|$)|\n")
_MARKER = re.compile(r"\s*([-–•·○●◦□■▪*※]|(?:\d{1,2}|[가-하])[.)]|[(](?:\d{1,2}|[가-하])[)]|[①-⑳])\s*")
_VERB_END = re.compile(r"[가-힣]다[.]?\s*$")
_NOUN_END = re.compile(r"(?:[가-힣](?:함|됨|임)|있음|없음|[았었였했됐]음)[.]?\s*$")


def _long_sentences(paragraphs: Sequence[_Para], limit: int) -> StyleFinding | None:
    places = []
    for para in paragraphs:
        start = 0
        ends = [match.end() for match in _SENTENCE_END.finditer(para.text)] + [len(para.text)]
        for end in ends:
            sentence = para.text[start:end].strip()
            if len(sentence) > limit:
                shown = sentence[:40] + "…"
                places.append({**para.location, "found": shown, "excerpt": shown, "length": len(sentence)})
            start = end
    return _finding(_LONG, places) if places else None


def _lists(paragraphs: Sequence[_Para]) -> Iterator[list[_Para]]:
    """끝맺음을 맞출 묶음들: 같은 꼴의 기호로 이어진 본문 문단들과, 표의 한 열."""

    columns: dict[tuple[Any, Any], list[_Para]] = {}
    run: list[_Para] = []
    previous: str | None = None
    for para in paragraphs:
        if "column" in para.location:
            columns.setdefault((para.location.get("table"), para.location["column"]), []).append(para)
            continue
        marker = _MARKER.match(para.text)
        shape = re.sub(r"\d+", "1", re.sub(r"[가-하]", "가", marker.group(1))) if marker else None
        if shape is not None and "①" <= shape <= "⑳":
            shape = "①"
        if shape != previous and run:
            yield run
            run = []
        if shape is not None:
            run.append(para)
        previous = shape
    if run:
        yield run
    yield from (group for (table, _), group in columns.items() if table is not None)


def _mixed_endings(paragraphs: Sequence[_Para]) -> StyleFinding | None:
    places = []
    for group in _lists(paragraphs):
        verbs = [para for para in group if _VERB_END.search(para.text)]
        nouns = [para for para in group if _NOUN_END.search(para.text)]
        if len(verbs) + len(nouns) < 3 or not verbs or not nouns:
            continue
        for para in verbs if len(verbs) <= len(nouns) else nouns:  # 적은 쪽을 짚는다
            text = para.text.rstrip()
            places.append(_at(para, max(0, len(text) - 12), len(text)))
    return _finding(_MIXED, places) if places else None


# ---------------------------------------------------------------------------
# 점검
# ---------------------------------------------------------------------------


def _select_rules(kind: str, rules: Iterable[Any], disable: Iterable[str]) -> tuple[list[StyleRule], set[str]]:
    custom = [_custom_rule(rule) for rule in rules]
    disabled = set(disable)
    known = {rule.id for rule in _DEFAULT_RULES} | {_LONG.id, _MIXED.id} | {rule.id for rule in custom}
    if disabled - known:
        raise ValueError(f"unknown rule ids in disable: {', '.join(sorted(disabled - known))}")
    named = {rule.id for rule in custom}  # 같은 이름의 사용자 규칙이 기본 규칙을 대신한다
    chosen = [rule for rule in _DEFAULT_RULES if rule.id not in named] + custom
    return [rule for rule in chosen if kind in rule.kinds and rule.id not in disabled], disabled


def check_style(
    source: Any,
    *,
    kind: str = "report",
    rules: Sequence[Any] = (),
    disable: Sequence[str] = (),
    exclude: Sequence[str] = (),
    sentence_max: int = DEFAULT_SENTENCE_MAX,
) -> StyleCheckReport:
    """저장된 HWPX(경로) 또는 열린 문서에서 다시 볼 문장 표현을 찾는다. 문서는 바꾸지 않는다.

    *rules* 는 더할 규칙(:class:`StyleRule` 또는 규칙 파일의 ``rules`` 항목), *disable* 은 끌 규칙 이름,
    *exclude* 는 세지 않을 구절이다. 기본 규칙과 같은 이름의 규칙을 주면 그 규칙을 대신한다.
    """

    from hwpx import HwpxDocument

    _require_kind(kind)
    if isinstance(sentence_max, bool) or not isinstance(sentence_max, int) or sentence_max < 20:
        raise ValueError("sentence_max must be a whole number of at least 20")
    chosen, disabled = _select_rules(kind, rules, disable)
    exclusions = _strings(list(exclude), "exclude")

    opened_here = not hasattr(source, "paragraphs")
    document = HwpxDocument.open(os.fspath(source)) if opened_here else source
    try:
        paragraphs = _read(document, exclusions)
    finally:
        if opened_here:
            document.close()

    findings: list[StyleFinding] = []
    excluded = 0
    for rule in chosen:
        found, skipped = _apply(rule, paragraphs)
        excluded += skipped
        if found is not None:
            findings.append(found)
    extra = []
    if _LONG.id not in disabled:
        extra.append(_long_sentences(paragraphs, sentence_max))
    if _MIXED.id not in disabled and kind != "letter":
        extra.append(_mixed_endings(paragraphs))
    findings.extend(item for item in extra if item is not None)
    findings.sort(key=lambda item: item.severity != "fix")

    summary = {name: sum(item.count for item in findings if item.severity == name) for name in ("fix", "review")}
    status: StyleStatus = "findings" if summary["fix"] else "review" if summary["review"] else "clean"
    return StyleCheckReport(status, kind, tuple(findings), len(paragraphs), excluded, summary)


# ---------------------------------------------------------------------------
# 명령줄
# ---------------------------------------------------------------------------


class _Usage(Exception):
    def __init__(self, message: str, usage: str) -> None:
        super().__init__(message)
        self.message = message
        self.usage = usage


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise _Usage(message, self.format_usage())


def build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = _Parser(
        prog=f"{prog} check-style" if prog else "check-style",
        description=(
            "List wording in a saved .hwpx that is worth another look (translationese, doubled passives, empty "
            "modifiers, stock endings, long sentences, mixed list endings), each with its location. Read-only."
        ),
        epilog=(
            "Exit status: 0 nothing to fix (there may be items to review), 1 something to fix, "
            "2 usage error or unreadable input."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx document to read")
    parser.add_argument("--kind", choices=STYLE_KINDS, default="report", help="what the document is (default: report)")
    parser.add_argument("--rules", metavar="JSON", help="rules file: rules, disable, exclude, sentenceMax")
    parser.add_argument("--disable", metavar="RULE", action="append", default=[], help="turn a rule off (repeatable)")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


def _human(report: StyleCheckReport) -> str:
    labels = {"clean": "알릴 것 없음", "review": "살펴볼 것만 있음", "findings": "고칠 것이 있음"}
    lines = [f"문장 점검: {labels[report.status]} (고칠 것 {report.summary['fix']}곳, 살펴볼 것 {report.summary['review']}곳)"]
    for item in report.findings:
        lines.append(f"- [{'고침' if item.severity == 'fix' else '살펴봄'}] {item.category} {item.count}곳: "
                     f"{item.why} {item.suggestion}".rstrip())
        lines.extend(f"    {place['excerpt']}" for place in item.locations[:5])
        if item.count > 5:
            lines.append(f"    … 외 {item.count - 5}곳")
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """``check-style`` 을 돌리고 종료 코드를 돌려준다."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["check-style"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"schemaVersion": STYLE_CHECK_SCHEMA_VERSION, "ok": False, "status": "error",
                                  "error": {"code": code, "message": message}}, ensure_ascii=False) + "\n")
        else:
            err.write(human)
        return EXIT_USAGE

    try:
        args = build_parser(prog).parse_args(arguments)
    except _Usage as usage:
        return fail("usage", usage.message, f"{usage.usage}{usage.message}\n")
    source = os.fspath(args.input)
    if not os.path.isfile(source):
        message = f"no such file: {source}"
        return fail("input_not_found", message, f"check-style: {message}\n")
    try:
        options = load_style_rules(args.rules if args.rules else {})
        options["disable"] = (*options["disable"], *args.disable)
        _select_rules(args.kind, options["rules"], options["disable"])
    except (OSError, ValueError) as error:
        message = f"cannot use the rules: {error}"
        return fail("rules_invalid", message, f"check-style: {message}\n")
    try:
        report = check_style(source, kind=args.kind, **options)
    except ValueError as error:
        if "sentence_max" in str(error):
            return fail("rules_invalid", str(error), f"check-style: {error}\n")
        return fail("input_unreadable", str(error), f"check-style: cannot read {source} as HWPX: {error}\n")
    except Exception as error:  # 열 수 없는 파일: HWPX 가 아니거나 깨졌다
        message = f"cannot read {source} as HWPX: {error}"
        return fail("input_unreadable", message, f"check-style: {message}\n")
    out.write(json.dumps(report.to_dict(), ensure_ascii=False) + "\n" if as_json else _human(report))
    return EXIT_OK if report.ok else EXIT_FINDINGS


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
