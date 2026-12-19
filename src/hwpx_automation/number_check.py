# SPDX-License-Identifier: Apache-2.0
"""숫자 대조(number check): 저장된 문서에 적힌 합계와 인원·비율을 읽기만 하고 검산한다.

받은 보고서의 표에서 ``합계``·``소계``·``총계`` 행(과 ``계`` 열)이 그 위 값의 합과 맞는지, 본문에
적힌 "20명 중 15명(75%)" 같은 비율이 두 수와 맞는지를 본다. 파일은 열어 읽기만 한다. 계산한 값을
넣는 것은 :func:`hwpx_automation.office.utilities.table_compute` 의 일이고 그 동작은 그대로다.

판정은 세 가지다. 맞지 않으면 ``findings``, 판정할 수 없으면 사유와 함께 ``held``(판정 보류)로
돌려준다: 단위가 섞였거나, 숫자가 아닌 칸이 범위에 있거나, 어느 줄까지 더한 값인지 알 수 없거나,
분모가 적혀 있지 않은 경우다. 집행률 같은 독립 비율은 더하지 않는다.

    from hwpx_automation.number_check import check_numbers

    report = check_numbers("report.hwpx")
    report.status      # "consistent" | "mismatch" | "unverified" | "nothing_to_check"
    report.to_dict()   # 구조화된 JSON

명령줄: ``hwpx check-numbers report.hwpx --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal, Sequence, TextIO

__all__ = [
    "NUMBER_CHECK_SCHEMA_VERSION",
    "NumberCheckReport",
    "NumberFinding",
    "NumberHold",
    "check_numbers",
    "main",
]

NUMBER_CHECK_SCHEMA_VERSION = "hwpx.number-check.v1"

NumberCheckStatus = Literal["consistent", "mismatch", "unverified", "nothing_to_check"]

EXIT_CONSISTENT = 0
EXIT_MISMATCH = 1
EXIT_USAGE = 2
EXIT_UNVERIFIED = 3


@dataclass(frozen=True, slots=True)
class NumberFinding:
    """적힌 값이 계산한 값과 다른 자리 하나."""

    code: str  # "total_mismatch" | "ratio_mismatch" | "part_exceeds_whole"
    message: str
    location: dict[str, Any]
    stated: str
    expected: str
    #: 기대값을 낸 근거: 더한 칸들(``cell``·``value``) 또는 나눈 두 수.
    basis: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "location": dict(self.location),
                "stated": self.stated, "expected": self.expected, "basis": [dict(item) for item in self.basis]}


@dataclass(frozen=True, slots=True)
class NumberHold:
    """판정을 보류한 자리 하나와 그 사유."""

    code: str
    reason: str
    location: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "reason": self.reason, "location": dict(self.location)}


@dataclass(frozen=True, slots=True)
class NumberCheckReport:
    """:func:`check_numbers` 의 결과."""

    status: NumberCheckStatus
    findings: tuple[NumberFinding, ...] = ()
    held: tuple[NumberHold, ...] = ()
    #: 계산과 맞은 자리 수.
    checked: dict[str, int] = field(default_factory=dict)
    tables_read: int = 0

    @property
    def ok(self) -> bool:
        """맞지 않는 값이 없다. 보류가 남았으면 ``status`` 는 ``unverified`` 다."""
        return not self.findings

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": NUMBER_CHECK_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "findings": [item.to_dict() for item in self.findings],
            "held": [item.to_dict() for item in self.held],
            "checked": dict(self.checked),
            "tablesRead": self.tables_read,
            "modifiesDocument": False,
        }


# ---------------------------------------------------------------------------
# 값 읽기
# ---------------------------------------------------------------------------

_UNITS = ("천원", "만원", "백만원", "억원", "원", "명", "개", "건", "회", "점", "시간", "일", "개월", "년", "월",
          "차시", "학급", "권", "부", "대", "쪽", "교", "팀", "곳", "%", "％", "퍼센트")
_NUMBER = re.compile(
    r"(?P<neg>[-−–△▲▽▼]|\()?\s*(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*\)?\s*"
    r"(?P<unit>" + "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True)) + r")?\s*\)?"
)
_BLANK = {"", "-", "–", "—", "−", "·", "해당없음", "해당 없음", "없음"}


@dataclass(frozen=True, slots=True)
class _Value:
    number: Decimal
    unit: str
    decimals: int
    text: str


def _parse(text: str) -> _Value | None:
    """A cell that is one number with an optional unit; anything else is not a number."""
    stripped = text.strip()
    match = _NUMBER.fullmatch(stripped)
    if match is None:
        return None
    digits = match.group("num").replace(",", "")
    try:
        number = Decimal(digits)
    except InvalidOperation:  # pragma: no cover - the pattern only admits digits
        return None
    sign = match.group("neg")
    if sign in {"-", "−", "–", "△", "▽", "▼"} or (sign == "(" and stripped.endswith(")")):
        number = -number
    unit = (match.group("unit") or "").replace("％", "%").replace("퍼센트", "%")
    decimals = len(digits.partition(".")[2])
    return _Value(number, unit, decimals, stripped)


def _show(number: Decimal) -> str:
    text = f"{number:,f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _cell_ref(row: int, column: int) -> str:
    letters = ""
    index = column
    while True:
        letters = chr(ord("A") + index % 26) + letters
        index = index // 26 - 1
        if index < 0:
            break
    return f"{letters}{row + 1}"


# ---------------------------------------------------------------------------
# 표: 합계·소계·총계
# ---------------------------------------------------------------------------

#: 낮은 단계부터. 같은 표에 둘 이상 있으면 뒤의 것이 앞의 것을 묶는다.
_TOTAL_LEVELS = (("소계", 1), ("중계", 1), ("총합계", 4), ("총계", 4), ("총액", 4), ("합계", 3), ("계", 2))
_AVERAGE = re.compile(r"평균")
#: 더해서 뜻이 없는 독립 비율(집행률, 참여율, 달성률, 증감률 …).
_RATE_HEADER = re.compile(r"(?<!비)[률율]\s*(?:\(|$)|증감|대비")
#: 더하면 100 이 되는 구성 비율.
_SHARE_HEADER = re.compile(r"구성비|비중|비율|점유율")
#: 합계 열이 더하지 않는 열(번호, 연도 따위).
_NOT_AN_ADDEND = re.compile(r"순번|연번|번호|^no\.?$|학년|^반$|연도|년도|차시|코드|단가", re.IGNORECASE)


def _total_level(text: str) -> int:
    """How high a total a label names (0: not a total)."""
    compact = re.sub(r"\s+", "", text)
    compact = re.sub(r"\(.*?\)|\[.*?\]", "", compact).strip(":：.")
    if not compact or len(compact) > 14:
        return 0
    if compact == "계" or re.search(r"\s계$", text.strip()):
        return 2
    for word, level in _TOTAL_LEVELS:
        if word == "계":
            continue
        if compact == word or compact.endswith(word):
            return level
        if compact.startswith(word) and not re.match(r"[가-힣]", compact[len(word):]):
            return level
    return 0


@dataclass(slots=True)
class _Grid:
    index: int
    rows: int
    columns: int
    text: list[list[str | None]]  # None: a position a merged cell covers
    anchor: list[list[tuple[int, int]]]

    def value(self, row: int, column: int) -> _Value | None:
        text = self.text[row][column]
        return None if text is None else _parse(text)

    def where(self, row: int, column: int) -> dict[str, Any]:
        return {"table": self.index, "row": row, "column": column, "cell": _cell_ref(row, column)}


def _read_grid(table: Any, index: int) -> _Grid | None:
    try:
        rows, columns = int(table.row_count), int(table.column_count)
        text: list[list[str | None]] = [[None] * columns for _ in range(rows)]
        anchor = [[(r, c) for c in range(columns)] for r in range(rows)]
        for position in table.iter_grid():
            anchor[position.row][position.column] = tuple(position.anchor)
            if position.is_anchor:
                text[position.row][position.column] = str(position.cell.text or "")
    except Exception:  # a grid the engine cannot resolve is reported, not guessed
        return None
    return _Grid(index, rows, columns, text, anchor)


def _row_label_level(grid: _Grid, row: int) -> tuple[int, bool]:
    """(total level, is an average row) from the row's text cells, merged labels included."""
    level, average = 0, False
    for column in range(grid.columns):
        anchor_row, anchor_column = grid.anchor[row][column]
        text = grid.text[anchor_row][anchor_column]
        if not text or _parse(text) is not None:
            continue
        if (anchor_row, anchor_column) != (row, column) and anchor_row != row:
            # A label merged down from an earlier row (a group name) does not name this row a total.
            continue
        level = max(level, _total_level(text))
        average = average or bool(_AVERAGE.search(text))
    return level, average


_LABEL_UNITS = {"월", "년", "일", "회", "차시"}


def _is_data(value: _Value | None) -> bool:
    """A number that is a value, not a column label such as ``3월``, ``2026`` or ``1회``."""
    if value is None or value.unit in _LABEL_UNITS:
        return False
    bare_year = not value.unit and "," not in value.text and value.decimals == 0 and 1900 <= value.number <= 2100
    return not bare_year


def _header_rows(grid: _Grid) -> int:
    """Leading rows without any value: the column headers.

    The first row may hold labels that read as numbers (``1월`` … ``12월``, years) next to text.
    Past the first row, a row is a header only as part of a merged header (a cell merged down into
    it, or a cell merged across above it); a body row whose cells happen to hold no number is not.
    """
    count = 0
    for row in range(grid.rows):
        values = [grid.value(row, column) for column in range(grid.columns)]
        if row == 0:
            has_text = any(text and _parse(text) is None for text in grid.text[row])
            if any(_is_data(value) for value in values) or not has_text:
                break
        elif any(value is not None for value in values):
            break
        else:
            merged_down = any(grid.anchor[row][column][0] < row for column in range(grid.columns))
            merged_across = any(grid.anchor[row - 1][column] == grid.anchor[row - 1][column + 1]
                                for column in range(grid.columns - 1))
            if not (merged_down or merged_across):
                break
        count += 1
    return count


def _column_header(grid: _Grid, column: int, header_rows: int) -> str:
    parts: list[str] = []
    for row in range(header_rows):
        anchor_row, anchor_column = grid.anchor[row][column]
        text = (grid.text[anchor_row][anchor_column] or "").strip()
        if text and text not in parts:
            parts.append(text)
    return " ".join(parts)


#: Amounts in thousands, millions … (and shares, averages) are shown rounded, so their sums may be
#: off by the rounding.
_SCALED = re.compile(r"(?:천|만|백만|억|조)\s*(?:원|명|불|달러|톤|개|건)|[%％]|ha|㎢|㎡|km")


def _tolerance(addends: Sequence[_Value], total: _Value, header: str = "") -> Decimal:
    """Slack for values shown rounded: half a last digit per addend and for the total."""
    decimals = [value.decimals for value in addends]
    compact = re.sub(r"\s+", "", header)
    scaled = (_SCALED.search(header) or _SHARE_HEADER.search(compact) or _AVERAGE.search(compact)
              or any(_SCALED.search(value.unit) for value in (*addends, total) if value.unit))
    if not any(decimals) and not total.decimals and not scaled:
        return Decimal(0)
    step = Decimal(1).scaleb(-min(decimals + [total.decimals]))
    return step / 2 * (len(addends) + 1)


class _Collector:
    def __init__(self) -> None:
        self.findings: list[NumberFinding] = []
        self.held: list[NumberHold] = []
        self.checked = {"totals": 0, "ratios": 0}

    def hold(self, code: str, reason: str, location: dict[str, Any]) -> None:
        self.held.append(NumberHold(code, reason, location))


@dataclass(frozen=True, slots=True)
class _Outcome:
    kind: str  # "ok" | "skip" | "hold" | "mismatch"
    code: str = ""
    reason: str = ""
    total: _Value | None = None
    expected: Decimal = Decimal(0)
    basis: tuple[dict[str, Any], ...] = ()


def _evaluate(grid: _Grid, target: tuple[int, int], addends: Sequence[tuple[int, int]], header: str,
              alternative: Sequence[tuple[int, int]] = ()) -> _Outcome:
    """Compare one stated total with its addends, without recording anything."""
    total = grid.value(*target)
    if total is None:
        return _Outcome("skip")  # an empty or text cell in the total row states nothing to check
    values: list[tuple[tuple[int, int], _Value]] = []
    blanks = 0
    for cell in addends:
        text = grid.text[cell[0]][cell[1]]
        if text is None:
            continue  # covered by a merged cell that is counted once at its anchor
        if text.strip() in _BLANK:
            blanks += 1
            continue
        value = _parse(text)
        if value is None:
            return _Outcome("hold", "non_numeric_in_range",
                            f"{_cell_ref(*cell)} 칸이 숫자가 아니어서({text.strip()[:20]!r}) 합계를 검산하지 못했습니다.")
        values.append((cell, value))
    if not values and not (blanks and total.number == 0):
        return _Outcome("hold", "range_unknown", "합계가 더한 줄을 찾지 못했습니다.")
    units = {value.unit for _, value in values if value.unit} | ({total.unit} if total.unit else set())
    if len(units) > 1:
        return _Outcome("hold", "mixed_units", f"단위가 섞여 있어({', '.join(sorted(units))}) 합계를 검산하지 못했습니다.")
    share = _SHARE_HEADER.search(header) is not None
    if _RATE_HEADER.search(header) and not share:
        return _Outcome("skip")  # an independent rate: its rows are not added up
    percent = units == {"%"} or "%" in header or share
    expected = sum((value.number for _, value in values), Decimal(0))
    slack = _tolerance([value for _, value in values], total, header)
    if abs(expected - total.number) <= slack:
        return _Outcome("ok")
    other = [grid.value(*cell) for cell in alternative]
    known = [value for value in other if value is not None]
    if known and len(known) == len(other):
        if abs(sum((value.number for value in known), Decimal(0)) - total.number) <= _tolerance(known, total, header):
            return _Outcome("ok")
    if percent and not share:
        return _Outcome("hold", "ratio_column", "비율 열이 더해지는 값인지 알 수 없어 합계를 검산하지 못했습니다.")
    if slack and abs(expected - total.number) <= slack * 2:
        return _Outcome("hold", "rounding",
                        f"반올림 범위 안팎이라 판정하지 못했습니다(계산값 {_show(expected)}, 기재값 {total.text}).")
    return _Outcome("mismatch", total=total, expected=expected,
                    basis=tuple({"cell": _cell_ref(*cell), "value": value.text} for cell, value in values))


def _check_total_rows(out: _Collector, grid: _Grid, header_rows: int) -> None:
    kinds = {row: _row_label_level(grid, row) for row in range(header_rows, grid.rows)}
    totals = [row for row, (level, _) in kinds.items() if level]
    if not totals:
        return
    plain = [row for row, (level, average) in kinds.items() if not level and not average]
    # Totals written above their rows ("계" first) are read bottom-up.
    top_first = not any(row < totals[0] for row in plain)
    order = list(range(grid.rows - 1, header_rows - 1, -1)) if top_first else list(range(header_rows, grid.rows))
    for position, row in enumerate(order):
        level = kinds[row][0]
        if not level:
            continue
        span: list[int] = []
        same_level: list[int] = []
        lower: list[int] = []
        for earlier in reversed(order[:position]):
            earlier_level, average = kinds[earlier]
            if earlier_level > level:
                break
            if earlier_level == level:
                if span:
                    break
                same_level.append(earlier)  # "계, 계, 계" closing on a last "계": it adds the others
            elif earlier_level:
                lower.append(earlier)
            elif not average:
                span.append(earlier)
        rows = sorted(span) if span else sorted(same_level)
        label = next((text.strip() for text in (grid.text[row][c] for c in range(grid.columns))
                      if text and _total_level(text)), "합계")
        outcomes: list[tuple[int, str, _Outcome]] = []
        for column in range(grid.columns):
            if grid.anchor[row][column] != (row, column) or grid.value(row, column) is None:
                continue
            covered = [c for c in range(grid.columns) if grid.anchor[row][c] == (row, column)]
            tried: list[tuple[str, _Outcome]] = []
            for candidate in covered:
                header = _column_header(grid, candidate, header_rows)
                if _NOT_AN_ADDEND.search(header) and len(covered) == 1:
                    continue
                tried.append((header, _evaluate(grid, (row, column), [(r, candidate) for r in rows], header,
                                                [(r, candidate) for r in sorted(lower)] if span else ())))
            if not tried:
                continue
            best = next((item for item in tried if item[1].kind == "ok"), None)
            if best is None and len(covered) > 1:
                # A total cell merged across several columns: which one it totals is not stated.
                best = ("", _Outcome("hold", "range_unknown", "합계 칸이 여러 열에 걸쳐 있어 어느 열의 합인지 확인하지 못했습니다."))
            outcomes.append((column, *(best or tried[0])))
        judged = [item for item in outcomes if item[2].kind in {"ok", "mismatch"}]
        # Many columns and not one agrees: the rows this total adds are not the ones read here.
        unsure = len(judged) >= 3 and not any(item[2].kind == "ok" for item in judged)
        if unsure:
            out.hold("range_unknown", f"'{label}' 행이 어느 줄을 더한 값인지 확인하지 못했습니다.",
                     {"table": grid.index, "row": row, "label": label})
        for column, header, outcome in outcomes:
            where = grid.where(row, column) | {"label": label, "header": header}
            if outcome.kind == "ok":
                out.checked["totals"] += 1
            elif outcome.kind == "hold":
                out.hold(outcome.code, outcome.reason, where)
            elif outcome.kind == "mismatch" and not unsure and outcome.total is not None:
                out.findings.append(NumberFinding(
                    "total_mismatch",
                    f"표 {grid.index + 1}의 {_cell_ref(row, column)} 칸({label}{', ' + header if header else ''})에 "
                    f"{outcome.total.text}로 적혀 있으나 더한 값은 {_show(outcome.expected)}입니다.",
                    where, outcome.total.text, _show(outcome.expected), outcome.basis,
                ))


def _check_total_columns(out: _Collector, grid: _Grid, header_rows: int) -> None:
    if not header_rows:
        return
    levels = [_total_level(_column_header(grid, column, header_rows).split(" ")[-1]) for column in range(grid.columns)]
    for column, level in enumerate(levels):
        if not level:
            continue
        def addable(candidate: int) -> bool:
            return (not levels[candidate]
                    and not _NOT_AN_ADDEND.search(_column_header(grid, candidate, header_rows))
                    and any(_is_data(grid.value(row, candidate)) for row in range(header_rows, grid.rows)))

        start = max((c + 1 for c in range(column) if levels[c] >= level), default=0)
        addend_columns = [c for c in range(start, column) if addable(c)]
        if not addend_columns:  # a "계" column written before the columns it adds
            end = min((c for c in range(column + 1, grid.columns) if levels[c] >= level), default=grid.columns)
            addend_columns = [c for c in range(column + 1, end) if addable(c)]
        header = _column_header(grid, column, header_rows)

        def slack(item: tuple[int, Decimal, _Value, list[tuple[int, _Value]]]) -> Decimal:
            labels = {grid.text[r][c] or "" for r, c in grid.anchor[item[0]]}  # merged-down group names too
            row_label = " ".join(sorted(text for text in labels if text and _parse(text) is None))
            return _tolerance([value for _, value in item[3]], item[2], f"{header} {row_label}")

        results: list[tuple[int, Decimal, _Value, list[tuple[int, _Value]]]] = []
        undecided = False
        for row in range(header_rows, grid.rows):
            total = grid.value(row, column)
            if total is None:
                continue
            values = [(c, grid.value(row, c)) for c in addend_columns]
            numbers = [(c, value) for c, value in values if value is not None]
            if not numbers:
                continue
            units = {value.unit for _, value in numbers if value.unit} | ({total.unit} if total.unit else set())
            if len(units) > 1 or "%" in units:
                undecided = True
                continue
            results.append((row, sum((value.number for _, value in numbers), Decimal(0)), total, numbers))
        matched = [item for item in results if abs(item[1] - item[2].number) <= slack(item)]
        wrong = [item for item in results if item not in matched]
        # A "계" column is only trusted where most rows confirm which columns it adds.
        if wrong and (len(matched) < 2 or len(matched) < len(wrong)):
            out.hold("range_unknown", f"'{header}' 열이 어느 열을 더한 값인지 확인하지 못했습니다.",
                     {"table": grid.index, "column": column, "header": header})
            continue
        if undecided:
            out.hold("mixed_units", f"'{header}' 열의 일부 행은 단위가 섞여 검산하지 못했습니다.",
                     {"table": grid.index, "column": column, "header": header})
        out.checked["totals"] += len(matched)
        for row, expected, total, numbers in wrong:
            out.findings.append(NumberFinding(
                "total_mismatch",
                f"표 {grid.index + 1}의 {_cell_ref(row, column)} 칸({header})에 {total.text}로 적혀 있으나 "
                f"같은 행을 더한 값은 {_show(expected)}입니다.",
                grid.where(row, column) | {"label": header, "header": header}, total.text, _show(expected),
                tuple({"cell": _cell_ref(row, c), "value": value.text} for c, value in numbers),
            ))


# ---------------------------------------------------------------------------
# 글: "20명 중 15명(75%)"
# ---------------------------------------------------------------------------

_COUNT_UNIT = r"(?:명|개교|개소|개|건|곳|교|팀|학급|가구|권|회|문항|표|사람|인)"
_INT = r"\d{1,3}(?:,\d{3})+|\d+"
_PART_OF_WHOLE = re.compile(
    rf"(?<![\d.,])(?P<whole>{_INT})\s*(?P<unit>{_COUNT_UNIT})?\s*(?:중에서|가운데|중)\s*(?:약\s*)?"
    rf"(?P<part>{_INT})(?![\d.,]*\d)\s*(?:(?P<unit2>{_COUNT_UNIT})\s*[\(（,]?|[\(（,])\s*(?:약\s*)?"
    rf"(?P<percent>\d+(?:\.\d+)?)\s*(?:%|％|퍼센트)"
)
_PART_ONLY = re.compile(
    rf"(?<![\d.,])(?P<part>{_INT})\s*(?P<unit>{_COUNT_UNIT})\s*[\(（]\s*(?:약\s*)?(?P<percent>\d+(?:\.\d+)?)\s*(?:%|％|퍼센트)\s*[\)）]"
)
_ANY_COUNT = re.compile(rf"(?P<number>{_INT})\s*(?P<unit>{_COUNT_UNIT})")


def _ratio_agrees(part: Decimal, whole: Decimal, percent: Decimal, decimals: int) -> bool:
    actual = part * 100 / whole
    step = Decimal(1).scaleb(-decimals)
    return percent in {actual.quantize(step, ROUND_HALF_UP), actual.quantize(step, ROUND_DOWN)}


def _whole(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def _check_ratios(out: _Collector, text: str, location: dict[str, Any]) -> None:
    taken: list[tuple[int, int]] = []
    for match in _PART_OF_WHOLE.finditer(text):
        taken.append(match.span())
        whole, part = _whole(match.group("whole")), _whole(match.group("part"))
        percent_text = match.group("percent")
        percent, decimals = Decimal(percent_text), len(percent_text.partition(".")[2])
        where = location | {"text": match.group(0)}
        units = {match.group("unit"), match.group("unit2")} - {None}
        if len(units) > 1:
            out.hold("mixed_units", f"'{match.group(0)}'의 두 수는 단위가 달라 비율을 검산하지 못했습니다.", where)
            continue
        if whole == 0:
            out.hold("denominator_zero", f"'{match.group(0)}'의 전체가 0이라 비율을 검산하지 못했습니다.", where)
            continue
        basis = ({"role": "whole", "value": match.group("whole")}, {"role": "part", "value": match.group("part")})
        if part > whole:
            out.findings.append(NumberFinding(
                "part_exceeds_whole", f"'{match.group(0)}': 부분({_show(part)})이 전체({_show(whole)})보다 큽니다.",
                where, match.group("part"), f"{_show(whole)} 이하", basis))
            continue
        if _ratio_agrees(part, whole, percent, decimals):
            out.checked["ratios"] += 1
            continue
        expected = (part * 100 / whole).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
        out.findings.append(NumberFinding(
            "ratio_mismatch",
            f"'{match.group(0)}': {_show(whole)} 중 {_show(part)}은 {expected}%인데 {percent_text}%로 적혀 있습니다.",
            where, f"{percent_text}%", f"{expected}%", basis))
    for match in _PART_ONLY.finditer(text):
        if any(start <= match.start() < end for start, end in taken):
            continue
        part = _whole(match.group("part"))
        percent_text = match.group("percent")
        percent, decimals = Decimal(percent_text), len(percent_text.partition(".")[2])
        candidates = [_whole(other.group("number")) for other in _ANY_COUNT.finditer(text)
                      if other.group("unit") == match.group("unit") and other.start() != match.start()]
        if any(whole >= part and whole > 0 and _ratio_agrees(part, whole, percent, decimals) for whole in candidates):
            out.checked["ratios"] += 1
            continue
        out.hold("denominator_missing",
                 f"'{match.group(0)}'의 전체(분모)가 같은 문단에 적혀 있지 않아 비율을 검산하지 못했습니다.",
                 location | {"text": match.group(0)})


# ---------------------------------------------------------------------------
# 문서
# ---------------------------------------------------------------------------


def check_numbers(source: Any) -> NumberCheckReport:
    """저장된 HWPX(경로) 또는 열린 문서의 합계와 인원·비율을 검산한다. 문서는 바꾸지 않는다."""

    from hwpx import HwpxDocument

    opened_here = not hasattr(source, "paragraphs")
    document = HwpxDocument.open(os.fspath(source)) if opened_here else source
    try:
        out = _Collector()
        tables = tuple(document.tables.with_nested)
        for index, table in enumerate(tables):
            grid = _read_grid(table, index)
            if grid is None:
                out.hold("table_unreadable", "표의 병합 구조를 읽지 못해 검산하지 못했습니다.", {"table": index})
                continue
            header_rows = _header_rows(grid)
            _check_total_rows(out, grid, header_rows)
            _check_total_columns(out, grid, header_rows)
            for row in range(grid.rows):
                for column in range(grid.columns):
                    text = grid.text[row][column]
                    if text:
                        _check_ratios(out, text, grid.where(row, column))
        for index, paragraph in enumerate(document.paragraphs):
            text = str(getattr(paragraph, "text", "") or "")
            if text:
                _check_ratios(out, text, {"paragraph": index})
    finally:
        if opened_here:
            close = getattr(document, "close", None)
            if callable(close):
                close()
    done = sum(out.checked.values())
    status: NumberCheckStatus
    if out.findings:
        status = "mismatch"
    elif out.held:
        status = "unverified"
    elif done:
        status = "consistent"
    else:
        status = "nothing_to_check"
    return NumberCheckReport(status, tuple(out.findings), tuple(out.held), dict(out.checked), len(tables))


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
        raise _Usage(f"{self.prog}: error: {message}", self.format_usage())


def build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = _Parser(
        prog=f"{prog} check-numbers" if prog else "python -m hwpx_automation.number_check",
        description=(
            "Recompute the totals and the stated head counts and percentages of a saved HWPX document, "
            "read-only. Exit codes: 0 consistent or nothing to check, 1 a stated value differs, 2 usage or "
            "input error, 3 unverified (something could not be judged and nothing differs)."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx to check")
    parser.add_argument("--json", action="store_true", help="print one JSON result line")
    return parser


_STATUS_TEXT = {
    "consistent": "맞음",
    "mismatch": "맞지 않는 값 있음",
    "unverified": "판정 보류",
    "nothing_to_check": "검산할 합계·비율 없음",
}


def _human(report: NumberCheckReport) -> str:
    lines = [f"숫자 대조: {_STATUS_TEXT[report.status]} ({report.status})",
             f"  맞은 합계 {report.checked.get('totals', 0)}곳, 맞은 비율 {report.checked.get('ratios', 0)}곳"]
    for finding in report.findings:
        lines.append(f"  [mismatch] {finding.code}: {finding.message}")
    for hold in report.held:
        lines.append(f"  [held] {hold.code}: {hold.reason}")
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """``check-numbers`` 를 돌리고 종료 코드를 돌려준다."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["check-numbers"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"schemaVersion": NUMBER_CHECK_SCHEMA_VERSION, "ok": False, "status": "error",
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
        return fail("input_not_found", message, f"check-numbers: {message}\n")
    try:
        report = check_numbers(source)
    except Exception as error:  # 열 수 없는 파일: HWPX 가 아니거나 깨졌다
        message = f"cannot read {source} as HWPX: {error}"
        return fail("input_unreadable", message, f"check-numbers: {message}\n")
    if as_json:
        out.write(json.dumps(report.to_dict(), ensure_ascii=False) + "\n")
    else:
        out.write(_human(report))
    if report.status == "unverified":
        return EXIT_UNVERIFIED
    return EXIT_CONSISTENT if report.ok else EXIT_MISMATCH


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
