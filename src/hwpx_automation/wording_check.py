# SPDX-License-Identifier: Apache-2.0
"""문구 점검(wording check): 확정 문구가 그대로인지, 같은 것을 다른 말로 섞어 썼는지 읽기만 하고 본다.

기안문이나 계획서를 고친 뒤, 손대면 안 되는 문장(금액·기한·근거 조항 등)이 그대로 남았는지와
사용자가 "같은 말"이라고 알려 준 용어들이 한 문서에 섞여 있는지를 위치와 함께 돌려준다. 파일은
열어 읽기만 한다.

* 확정 문구(``locked``)는 ``preserved``(그대로), ``changed_suspected``(비슷한 문장은 있으나 다르다),
  ``missing``(비슷한 문장도 없다)으로 나눈다. 공백·줄바꿈만 다른 경우는 ``preserved`` 이고
  ``whitespaceOnly`` 로 따로 알린다. 숫자가 달라졌으면 ``numbersChanged`` 다.
* 용어 묶음(``term_groups``)은 사용자가 지정한 묶음만 본다. 따옴표 안의 인용과 ``exclude`` 로 준
  예외 구간은 세지 않는다.
* 심사 항목별 필수어(``required_terms``)는 **발견 위치만** 돌려준다. 단어가 있다고 그 항목을
  충족했다고 판정하지 않으며, 결과의 ``status`` 에도 들어가지 않는다.

    from hwpx_automation.wording_check import check_wording

    report = check_wording(
        "plan.hwpx",
        locked=["사업비는 150만 원 이내로 지급한다."],
        term_groups=[["디지털 도우미", "디지털 지원단"]],
    )
    report.status      # "clean" | "findings" | "nothing_to_check"
    report.to_dict()

명령줄: ``hwpx check-wording plan.hwpx --rules rules.json --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Iterable, Iterator, Literal, Mapping, Sequence, TextIO

__all__ = [
    "WORDING_CHECK_SCHEMA_VERSION",
    "LockedPhraseResult",
    "RequiredTermResult",
    "TermGroupResult",
    "WordingCheckReport",
    "check_wording",
    "load_rules",
    "main",
]

WORDING_CHECK_SCHEMA_VERSION = "hwpx.wording-check.v1"

WordingStatus = Literal["clean", "findings", "nothing_to_check"]
LockedStatus = Literal["preserved", "changed_suspected", "missing"]

EXIT_CLEAN = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2

#: 이 값 이상 닮은 문장이 있으면 "변경 의심", 없으면 "누락"으로 본다.
SIMILARITY_FLOOR = 0.6
_MAX_LOCATIONS = 50

_REQUIRED_NOTE = (
    "필수어는 발견 위치만 보고합니다. 단어가 있다는 것이 심사 기준을 충족했다는 뜻은 아닙니다."
)

_QUOTES = (("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ('"', '"'), ("'", "'"))
_QUOTE_RE = re.compile("|".join(f"{re.escape(a)}[^{re.escape(a + b)}\n]*{re.escape(b)}" for a, b in _QUOTES))
_TOKEN_RE = re.compile(r"\d[\d,.]*\d|\d|.", re.S)
_DIGITS_RE = re.compile(r"\d[\d,.]*\d|\d")


# ---------------------------------------------------------------------------
# 결과
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LockedPhraseResult:
    """확정 문구 하나의 판정."""

    text: str
    status: LockedStatus
    id: str | None = None
    #: 공백·줄바꿈만 다르게 남아 있다(``status`` 는 ``preserved``).
    whitespace_only: bool = False
    #: 문구 안의 숫자가 달라졌다(``status`` 는 ``changed_suspected``).
    numbers_changed: bool = False
    similarity: float | None = None
    #: 문서에서 찾은 글(그대로이거나 가장 닮은 자리).
    found: str | None = None
    locations: tuple[dict[str, Any], ...] = ()
    #: 달라진 조각들: ``{"op", "expected", "found"}``.
    differences: tuple[dict[str, str], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"text": self.text, "status": self.status}
        if self.id is not None:
            payload["id"] = self.id
        if self.status == "preserved":
            payload["whitespaceOnly"] = self.whitespace_only
        if self.status == "changed_suspected":
            payload["numbersChanged"] = self.numbers_changed
            payload["similarity"] = self.similarity
            payload["differences"] = [dict(item) for item in self.differences]
        if self.found is not None:
            payload["found"] = self.found
        payload["locations"] = [dict(item) for item in self.locations]
        return payload


@dataclass(frozen=True, slots=True)
class TermGroupResult:
    """같은 말로 지정한 용어 묶음 하나에서 실제로 쓰인 것들."""

    terms: tuple[str, ...]
    name: str | None
    #: 묶음에서 둘 이상이 쓰였다.
    mixed: bool
    #: 쓰인 용어마다 ``{"term", "count", "locations"}``.
    used: tuple[dict[str, Any], ...]
    #: 인용문이나 예외 구간 안이라 세지 않은 횟수.
    excluded: int = 0

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"terms": list(self.terms), "mixed": self.mixed,
                                   "used": [dict(item) for item in self.used], "excluded": self.excluded}
        if self.name is not None:
            payload["name"] = self.name
        return payload


@dataclass(frozen=True, slots=True)
class RequiredTermResult:
    """심사 항목 하나의 필수어가 나온 자리. 판정이 아니다."""

    criterion: str
    #: 필수어마다 ``{"term", "count", "locations"}``. 없으면 ``count`` 가 0 이다.
    terms: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {"criterion": self.criterion, "terms": [dict(item) for item in self.terms]}


@dataclass(frozen=True, slots=True)
class WordingCheckReport:
    status: WordingStatus
    locked: tuple[LockedPhraseResult, ...] = ()
    term_groups: tuple[TermGroupResult, ...] = ()
    required_terms: tuple[RequiredTermResult, ...] = ()
    paragraphs_read: int = 0
    summary: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status != "findings"

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schemaVersion": WORDING_CHECK_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "summary": dict(self.summary),
            "locked": [item.to_dict() for item in self.locked],
            "termGroups": [item.to_dict() for item in self.term_groups],
            "requiredTerms": [item.to_dict() for item in self.required_terms],
            "paragraphsRead": self.paragraphs_read,
        }
        if self.required_terms:
            payload["requiredTermsNote"] = _REQUIRED_NOTE
        return payload


# ---------------------------------------------------------------------------
# 문서 읽기
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Para:
    text: str
    location: dict[str, Any]
    #: 공백을 뺀 글과, 그 글자마다 원래 글에서의 자리.
    squashed: str
    offsets: tuple[int, ...]


def _squash(text: str) -> tuple[str, tuple[int, ...]]:
    kept = [(char, index) for index, char in enumerate(text) if not char.isspace()]
    return "".join(char for char, _ in kept), tuple(index for _, index in kept)


def _identity(item: Any) -> Any:
    # 요소 자체를 열쇠로 쓴다: 사전이 쥐고 있어야 같은 요소가 같은 객체로 남는다.
    return getattr(item, "element", item)


def iter_located_paragraphs(document: Any) -> Iterator[tuple[Any, dict[str, Any]]]:
    """문서의 모든 문단(``ParagraphPlace``)과 그 자리.

    자리는 ``where``(``body``, ``cell``, ``header`` ...), ``section``, 본문이면 ``paragraph``, 표 안이면
    ``table``(중첩 표를 포함한 순서)·``row``·``column`` 이다. 모두 0부터 센다.
    """

    body = {_identity(paragraph): index for index, paragraph in enumerate(document.paragraphs)}
    tables = {_identity(table): index for index, table in enumerate(document.tables.with_nested)}
    sections = {_identity(section): index for index, section in enumerate(document.sections)}
    for place in document.text.iter_paragraphs():
        location: dict[str, Any] = {"where": place.where}
        if place.section is not None and _identity(place.section) in sections:
            location["section"] = sections[_identity(place.section)]
        if place.table is not None:
            if _identity(place.table) in tables:
                location["table"] = tables[_identity(place.table)]
            location["row"] = place.row
            location["column"] = place.col
        elif place.where == "body" and _identity(place.paragraph) in body:
            location["paragraph"] = body[_identity(place.paragraph)]
        yield place, location


def _read_paragraphs(document: Any) -> list[_Para]:
    result: list[_Para] = []
    for place, location in iter_located_paragraphs(document):
        text = str(getattr(place.paragraph, "text", "") or "")
        if not text.strip():
            continue
        squashed, offsets = _squash(text)
        result.append(_Para(text, location, squashed, offsets))
    return result


def _excerpt(text: str, start: int, end: int, margin: int = 15) -> str:
    left = max(0, start - margin)
    right = min(len(text), end + margin)
    return ("…" if left else "") + text[left:right].replace("\n", " ") + ("…" if right < len(text) else "")


def _place(para: _Para, start: int, end: int) -> dict[str, Any]:
    return {**para.location, "excerpt": _excerpt(para.text, start, end)}


# ---------------------------------------------------------------------------
# 확정 문구
# ---------------------------------------------------------------------------


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text)


def _differences(expected: str, found: str) -> tuple[dict[str, str], ...]:
    """숫자는 통째로 한 조각으로 보고 달라진 곳을 낸다(``150`` → ``100``)."""

    left, right = _tokens(expected), _tokens(found)
    result = []
    for op, a0, a1, b0, b1 in SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if op != "equal":
            result.append({"op": op, "expected": "".join(left[a0:a1]), "found": "".join(right[b0:b1])})
    return tuple(result)


def _bigrams(text: str) -> Counter[str]:
    return Counter(text[index:index + 2] for index in range(len(text) - 1))


def _align(phrase: str, text: str) -> tuple[int, int, float] | None:
    """*text* 안에서 *phrase* 와 가장 닮은 구간 ``(start, end, ratio)``. 둘 다 공백을 뺀 글이다."""

    size = len(phrase)
    anchor = SequenceMatcher(None, phrase, text, autojunk=False).find_longest_match(0, size, 0, len(text))
    if anchor.size < min(2, size):
        return None
    slack = max(2, size // 4)
    low = max(0, anchor.b - anchor.a - slack)
    window = text[low:anchor.b - anchor.a + size + slack]
    blocks = [block for block in SequenceMatcher(None, phrase, window, autojunk=False).get_matching_blocks()
              if block.size >= 2]
    if not blocks:
        return None
    first, last = blocks[0], blocks[-1]
    # 문구의 첫머리나 끝이 바뀌었어도 그 길이만큼은 비교 구간에 넣는다.
    start = max(0, first.b - min(first.a, slack))
    end = min(len(window), last.b + last.size + min(size - last.a - last.size, slack))
    candidates = {(start, end), (first.b, last.b + last.size)}
    best = max(candidates, key=lambda span: SequenceMatcher(None, phrase, window[span[0]:span[1]],
                                                            autojunk=False).ratio())
    ratio = SequenceMatcher(None, phrase, window[best[0]:best[1]], autojunk=False).ratio()
    return low + best[0], low + best[1], ratio


class _Text:
    """문서 전체를 공백 없이 이어 붙인 글과, 그 글자가 어느 문단의 어디였는지."""

    def __init__(self, paragraphs: Sequence[_Para]) -> None:
        self.paragraphs = paragraphs
        self.joined = "".join(para.squashed for para in paragraphs)
        self.starts: list[int] = []
        position = 0
        for para in paragraphs:
            self.starts.append(position)
            position += len(para.squashed)

    def _owner(self, position: int) -> int:
        from bisect import bisect_right

        return max(0, bisect_right(self.starts, position) - 1)

    def raw(self, start: int, end: int) -> tuple[str, list[dict[str, Any]]]:
        """이어 붙인 글의 ``[start, end)`` 가 원래 문단들에서 어떤 글이었는지와 그 자리들."""

        pieces: list[str] = []
        places: list[dict[str, Any]] = []
        index = self._owner(start)
        while index < len(self.paragraphs) and self.starts[index] < end:
            para = self.paragraphs[index]
            low = max(start - self.starts[index], 0)
            high = min(end - self.starts[index], len(para.squashed))
            if high > low:
                raw_low, raw_high = para.offsets[low], para.offsets[high - 1] + 1
                pieces.append(para.text[raw_low:raw_high])
                places.append(_place(para, raw_low, raw_high))
            index += 1
        return "\n".join(pieces), places

    def find_all(self, phrase: str) -> list[int]:
        found, position = [], self.joined.find(phrase)
        while position >= 0 and len(found) < _MAX_LOCATIONS:
            found.append(position)
            position = self.joined.find(phrase, position + len(phrase))
        return found

    def closest(self, phrase: str) -> tuple[int, int, float] | None:
        """닮은 문단 몇 개를 골라 그 안(과 바로 다음 문단까지)에서 가장 닮은 구간을 찾는다."""

        wanted = _bigrams(phrase)
        scored = sorted(
            ((sum((wanted & _bigrams(para.squashed)).values()), -index) for index, para in enumerate(self.paragraphs)),
            reverse=True,
        )
        best: tuple[int, int, float] | None = None
        for score, negative in scored[:3]:
            if score <= 0:
                break
            index = -negative
            start = self.starts[index]
            end = self.starts[index + 2] if index + 2 < len(self.starts) else len(self.joined)
            aligned = _align(phrase, self.joined[start:end])
            if aligned is not None and (best is None or aligned[2] > best[2]):
                best = (start + aligned[0], start + aligned[1], aligned[2])
        return best


def _check_locked(text: _Text, phrase: str, identifier: str | None) -> LockedPhraseResult:
    squashed, _ = _squash(phrase)
    if not squashed:
        return LockedPhraseResult(phrase, "missing", identifier)
    exact = text.find_all(squashed)
    if exact:
        found, locations, same = "", [], False
        for position in exact:
            raw, places = text.raw(position, position + len(squashed))
            locations.extend(places)
            same = same or raw == phrase
            found = found or raw
        return LockedPhraseResult(phrase, "preserved", identifier, whitespace_only=not same,
                                  found=phrase if same else found, locations=tuple(locations[:_MAX_LOCATIONS]))
    closest = text.closest(squashed)
    if closest is None or closest[2] < SIMILARITY_FLOOR:
        return LockedPhraseResult(phrase, "missing", identifier)
    start, end, ratio = closest
    raw, places = text.raw(start, end)
    return LockedPhraseResult(
        phrase, "changed_suspected", identifier,
        numbers_changed=_DIGITS_RE.findall(squashed) != _DIGITS_RE.findall(text.joined[start:end]),
        similarity=round(ratio, 3), found=raw, locations=tuple(places),
        differences=_differences(squashed, text.joined[start:end]),
    )


# ---------------------------------------------------------------------------
# 용어
# ---------------------------------------------------------------------------


def _term_pattern(term: str) -> re.Pattern[str] | None:
    """띄어쓰기가 달라도 같은 용어로 본다(``디지털 도우미`` = ``디지털도우미``)."""

    chars = [char for char in term if not char.isspace()]
    return re.compile(r"\s*".join(re.escape(char) for char in chars)) if chars else None


def _spans(pattern: re.Pattern[str], text: str) -> list[tuple[int, int]]:
    return [match.span() for match in pattern.finditer(text) if match.end() > match.start()]


def _masked(text: str, exclusions: Sequence[re.Pattern[str]], ignore_quoted: bool) -> list[tuple[int, int]]:
    spans = [span for pattern in exclusions for span in _spans(pattern, text)]
    if ignore_quoted:
        spans.extend(_spans(_QUOTE_RE, text))
    return spans


def _inside(span: tuple[int, int], masks: Iterable[tuple[int, int]]) -> bool:
    return any(low <= span[0] and span[1] <= high for low, high in masks)


def _occurrences(paragraphs: Sequence[_Para], terms: Sequence[str], masks: Sequence[list[tuple[int, int]]],
                 ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int], int]:
    """용어마다 나온 자리와 횟수, 그리고 예외 구간이라 세지 않은 횟수. 긴 용어가 먼저 자리를 차지한다."""

    patterns = [(term, pattern) for term in sorted(dict.fromkeys(terms), key=len, reverse=True)
                if (pattern := _term_pattern(term)) is not None]
    locations: dict[str, list[dict[str, Any]]] = {term: [] for term in terms}
    counts: dict[str, int] = {term: 0 for term in terms}
    excluded = 0
    for para, mask in zip(paragraphs, masks):
        taken: list[tuple[int, int]] = []
        for term, pattern in patterns:
            for span in _spans(pattern, para.text):
                if any(span[0] < high and low < span[1] for low, high in taken):
                    continue
                taken.append(span)
                if _inside(span, mask):
                    excluded += 1
                    continue
                counts[term] += 1
                if len(locations[term]) < _MAX_LOCATIONS:
                    locations[term].append(_place(para, *span))
    return locations, counts, excluded


def _used(terms: Sequence[str], locations: Mapping[str, list[dict[str, Any]]], counts: Mapping[str, int],
          *, keep_absent: bool) -> tuple[dict[str, Any], ...]:
    return tuple({"term": term, "count": counts[term], "locations": locations[term]}
                 for term in dict.fromkeys(terms) if keep_absent or counts[term])


# ---------------------------------------------------------------------------
# 규칙
# ---------------------------------------------------------------------------


def _strings(value: Any, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise ValueError(f"{name} must be a list of strings")
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"{name} must hold non-empty strings")
    return tuple(value)


def _locked_rules(value: Any) -> tuple[tuple[str, str | None], ...]:
    if value is None:
        return ()
    if isinstance(value, (str, Mapping)) or not isinstance(value, Sequence):
        raise ValueError("locked must be a list")
    result = []
    for item in value:
        if isinstance(item, Mapping):
            text, identifier = item.get("text"), item.get("id")
        else:
            text, identifier = item, None
        if not isinstance(text, str) or not text.strip():
            raise ValueError("each locked phrase needs non-empty text")
        result.append((text, None if identifier is None else str(identifier)))
    return tuple(result)


def _group_rules(value: Any) -> tuple[tuple[tuple[str, ...], str | None], ...]:
    if value is None:
        return ()
    if isinstance(value, (str, Mapping)) or not isinstance(value, Sequence):
        raise ValueError("termGroups must be a list")
    result = []
    for item in value:
        name = None
        if isinstance(item, Mapping):
            name = None if item.get("name") is None else str(item.get("name"))
            item = item.get("terms")
        terms = _strings(item, "a term group")
        if len(set(terms)) < 2:
            raise ValueError("a term group needs at least two different terms")
        result.append((terms, name))
    return tuple(result)


def _required_rules(value: Any) -> tuple[tuple[str, tuple[str, ...]], ...]:
    if value is None:
        return ()
    if isinstance(value, Mapping):  # {"항목": ["필수어", ...]}
        value = [{"criterion": key, "terms": terms} for key, terms in value.items()]
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise ValueError("requiredTerms must be a list")
    result = []
    for item in value:
        if not isinstance(item, Mapping) or not str(item.get("criterion") or "").strip():
            raise ValueError("each requiredTerms entry needs a criterion and terms")
        terms = _strings(item.get("terms"), "requiredTerms terms")
        if not terms:
            raise ValueError("each requiredTerms entry needs a criterion and terms")
        result.append((str(item["criterion"]), terms))
    return tuple(result)


def load_rules(source: Any) -> dict[str, Any]:
    """규칙 JSON(경로 또는 ``dict``)을 :func:`check_wording` 의 인자로 바꾼다.

    ``{"locked": [...], "termGroups": [[...]], "requiredTerms": [{"criterion", "terms"}],
    "exclude": [...], "ignoreQuoted": true}``. 모르는 키가 있으면 :class:`ValueError`.
    """

    if not isinstance(source, Mapping):
        with open(os.fspath(source), encoding="utf-8") as handle:
            source = json.load(handle)
        if not isinstance(source, Mapping):
            raise ValueError("rules must be a JSON object")
    unknown = sorted(set(source) - {"locked", "termGroups", "requiredTerms", "exclude", "ignoreQuoted"})
    if unknown:
        raise ValueError(f"unknown rule keys: {', '.join(unknown)}")
    ignore_quoted = source.get("ignoreQuoted", True)
    if not isinstance(ignore_quoted, bool):
        raise ValueError("ignoreQuoted must be true or false")
    return {
        "locked": tuple({"id": identifier, "text": text} for text, identifier in _locked_rules(source.get("locked"))),
        "term_groups": tuple({"name": name, "terms": list(terms)}
                             for terms, name in _group_rules(source.get("termGroups"))),
        "required_terms": tuple({"criterion": criterion, "terms": list(terms)}
                                for criterion, terms in _required_rules(source.get("requiredTerms"))),
        "exclude": _strings(source.get("exclude"), "exclude"),
        "ignore_quoted": ignore_quoted,
    }


# ---------------------------------------------------------------------------
# 점검
# ---------------------------------------------------------------------------


def check_wording(
    source: Any,
    *,
    locked: Sequence[Any] = (),
    term_groups: Sequence[Any] = (),
    required_terms: Any = (),
    exclude: Sequence[str] = (),
    ignore_quoted: bool = True,
) -> WordingCheckReport:
    """저장된 HWPX(경로) 또는 열린 문서의 확정 문구와 용어 혼용을 본다. 문서는 바꾸지 않는다.

    *locked* 는 문구(또는 ``{"id", "text"}``)들, *term_groups* 는 같은 말로 볼 용어 묶음들(목록 또는
    ``{"name", "terms"}``), *required_terms* 는 ``{"criterion", "terms"}`` 들이다. *exclude* 에 적은
    구절 안에 든 용어와, *ignore_quoted* 가 참이면 따옴표 안의 용어는 혼용으로 세지 않는다.
    """

    from hwpx import HwpxDocument

    locked_rules = _locked_rules(list(locked) or None)
    group_rules = _group_rules(list(term_groups) or None)
    required_rules = _required_rules(required_terms or None)
    exclusions = [pattern for phrase in _strings(list(exclude) or None, "exclude")
                  if (pattern := _term_pattern(phrase)) is not None]

    opened_here = not hasattr(source, "paragraphs")
    document = HwpxDocument.open(os.fspath(source)) if opened_here else source
    try:
        paragraphs = _read_paragraphs(document)
    finally:
        if opened_here:
            close = getattr(document, "close", None)
            if callable(close):
                close()

    text = _Text(paragraphs)
    locked_results = tuple(_check_locked(text, phrase, identifier) for phrase, identifier in locked_rules)

    masks = [_masked(para.text, exclusions, ignore_quoted) for para in paragraphs]
    group_results = []
    for terms, name in group_rules:
        locations, counts, excluded = _occurrences(paragraphs, terms, masks)
        used = _used(terms, locations, counts, keep_absent=False)
        group_results.append(TermGroupResult(terms, name, len(used) > 1, used, excluded))

    no_masks: list[list[tuple[int, int]]] = [[] for _ in paragraphs]
    required_results = []
    for criterion, terms in required_rules:
        locations, counts, _ = _occurrences(paragraphs, terms, no_masks)
        required_results.append(RequiredTermResult(criterion, _used(terms, locations, counts, keep_absent=True)))

    summary = {
        "preserved": sum(item.status == "preserved" for item in locked_results),
        "changedSuspected": sum(item.status == "changed_suspected" for item in locked_results),
        "missing": sum(item.status == "missing" for item in locked_results),
        "mixedTermGroups": sum(item.mixed for item in group_results),
    }
    status: WordingStatus
    if summary["changedSuspected"] or summary["missing"] or summary["mixedTermGroups"]:
        status = "findings"
    elif locked_results or group_results:
        status = "clean"
    else:
        status = "nothing_to_check"
    return WordingCheckReport(status, locked_results, tuple(group_results), tuple(required_results),
                              len(paragraphs), summary)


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
        prog=f"{prog} check-wording" if prog else "check-wording",
        description=(
            "Report whether locked phrases are still in a saved .hwpx (preserved, suspected change, missing) "
            "and whether terms you declared as the same are mixed, each with its location. Read-only."
        ),
        epilog=(
            "Exit status: 0 nothing to report, 1 a locked phrase changed or is missing or a term group is "
            "mixed, 2 usage error or unreadable input. Required terms are listed with where they appear "
            "and never change the exit status."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx document to read")
    parser.add_argument("--rules", metavar="JSON", help="rules file: locked, termGroups, requiredTerms, exclude")
    parser.add_argument("--locked", metavar="TEXT", action="append", default=[],
                        help="a phrase that must stay as written (repeatable)")
    parser.add_argument("--same-terms", metavar="A,B", action="append", default=[],
                        help="comma-separated terms that mean the same thing (repeatable)")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


def _human(report: WordingCheckReport) -> str:
    labels = {"preserved": "그대로", "changed_suspected": "변경 의심", "missing": "누락"}
    lines = [f"문구 점검: {report.status}"]
    for item in report.locked:
        extra = " (공백만 다름)" if item.whitespace_only else " (숫자 바뀜)" if item.numbers_changed else ""
        lines.append(f"- [{labels[item.status]}{extra}] {item.text}")
        if item.status == "changed_suspected":
            lines.append(f"    찾은 글: {item.found}")
            lines.extend(f"    {diff['expected'] or '∅'} → {diff['found'] or '∅'}" for diff in item.differences)
    for group in report.term_groups:
        used = ", ".join(f"{entry['term']} {entry['count']}회" for entry in group.used) or "쓰이지 않음"
        lines.append(f"- [{'혼용' if group.mixed else '한 가지'}] {used}")
    for required in report.required_terms:
        found = ", ".join(f"{entry['term']} {entry['count']}곳" for entry in required.terms)
        lines.append(f"- [필수어 위치] {required.criterion}: {found}")
    if report.required_terms:
        lines.append(_REQUIRED_NOTE)
    return "\n".join(lines) + "\n"


def _rules_from_args(args: argparse.Namespace) -> dict[str, Any]:
    rules = load_rules(args.rules) if args.rules else load_rules({})
    rules["locked"] = (*rules["locked"], *args.locked)
    groups = [[term.strip() for term in value.split(",") if term.strip()] for value in args.same_terms]
    rules["term_groups"] = (*rules["term_groups"], *groups)
    _locked_rules(list(rules["locked"]) or None)
    _group_rules(list(rules["term_groups"]) or None)
    return rules


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """``check-wording`` 을 돌리고 종료 코드를 돌려준다."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["check-wording"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"schemaVersion": WORDING_CHECK_SCHEMA_VERSION, "ok": False, "status": "error",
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
        return fail("input_not_found", message, f"check-wording: {message}\n")
    try:
        rules = _rules_from_args(args)
    except (OSError, ValueError) as error:
        message = f"cannot use the rules: {error}"
        return fail("rules_invalid", message, f"check-wording: {message}\n")
    try:
        report = check_wording(source, **rules)
    except Exception as error:  # 열 수 없는 파일: HWPX 가 아니거나 깨졌다
        message = f"cannot read {source} as HWPX: {error}"
        return fail("input_unreadable", message, f"check-wording: {message}\n")
    out.write(json.dumps(report.to_dict(), ensure_ascii=False) + "\n" if as_json else _human(report))
    return EXIT_CLEAN if report.ok else EXIT_FINDINGS


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
