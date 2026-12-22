# SPDX-License-Identifier: Apache-2.0
"""새로 만든 문서의 쪽 맞춤 후보 비교: 허용한 범위 안에서만 줄이고, 다시 재고, 나아질 때만 고른다.

:func:`hwpx_automation.page_fit.check_page_fit` 가 "두 쪽 요청인데 세 번째 쪽에 한 줄이 넘어갔다"고
알릴 때, 사용자가 허용한 **줄 간격·문단 간격의 아래 한도**까지 몇 단계로 줄인 후보를 만들어 하나씩 다시
점검한다. 문제가 풀리고 새 문제가 생기지 않은 가장 덜 줄인 후보만 고른다. 그런 후보가 없거나 판정할 수
없으면 원본을 그대로 둔다.

* 원본 파일은 바꾸지 않는다. 고른 후보는 *output* 에 따로 쓴다.
* 글·숫자와 지정한 쪽 나눔은 건드리지 않고, 후보마다 그대로인지 확인한다.
* 후보와 원본은 같은 방식으로 잰 것끼리만 비교한다. 추정끼리 비교한 결과는 한/글 실측이 아니다
  (``measurement == "layout_estimate"``).
* 방금 만든 문서를 위한 것이다. 어떤 저장 경로에도 자동으로 걸려 있지 않으며, 받은 기관 양식에는 쓰지
  않는다(줄 간격과 문단 간격이 그 양식의 규격일 수 있다).

문단의 꼬리 줄(마지막 줄에 한두 글자만 남는 것)은 쪽 문제와 따로 :func:`find_short_tail_lines` 가 알린다.

    from hwpx_automation.page_fit_candidates import fit_new_document

    result = fit_new_document("plan.hwpx", "plan.fitted.hwpx", max_pages=2,
                              line_spacing_floor=150, paragraph_spacing_floor=0.5)
    result.status      # "adjusted" | "already_fit" | "kept_original" | "not_applicable" | "not_attempted" | "unverified"
    result.to_dict()

명령줄: ``hwpx fit-new-document plan.hwpx --out plan.fitted.hwpx --max-pages 2 --line-spacing-floor 150 --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Any, Literal, Sequence, TextIO

from .page_fit import (
    PAGE_FIT_IS_ESTIMATE,
    PAGE_FIT_ORACLE_SCOPE,
    PageFitReport,
    check_page_fit,
)
from .workspace import publish_document_file

__all__ = [
    "PAGE_FIT_CANDIDATES_SCHEMA_VERSION",
    "FitCandidate",
    "PageFitAdjustment",
    "find_short_tail_lines",
    "fit_new_document",
    "main",
]

PAGE_FIT_CANDIDATES_SCHEMA_VERSION = "hwpx.page-fit-candidates.v1"

AdjustmentStatus = Literal[
    "adjusted", "already_fit", "kept_original", "not_applicable", "not_attempted", "unverified",
]

EXIT_OK = 0
EXIT_KEPT = 1
EXIT_USAGE = 2
EXIT_UNVERIFIED = 3

MAX_STEPS = 8
#: 간격을 줄여서 풀 수 있는 문제: 쪽 수 초과와 마지막 쪽 짜투리.
_GOAL_CODES = frozenset({"page_count_over", "orphan_tail"})
_ADJUSTED_PLACES = ("body", "cell")


@dataclass(frozen=True, slots=True)
class FitCandidate:
    """후보 하나와 그것을 다시 잰 결과."""

    index: int
    #: 줄 간격·문단 간격을 아래 한도 쪽으로 얼마나 갔는지(0 원본 ~ 1 한도).
    strength: float
    paragraphs_changed: int
    summary: dict[str, Any]
    #: 원본에 없던 문제(새 잘림·남은 제목 등).
    new_findings: tuple[dict[str, Any], ...] = ()
    accepted: bool = False
    rejected_because: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index, "strength": self.strength, "paragraphsChanged": self.paragraphs_changed,
            **self.summary, "newFindings": [dict(item) for item in self.new_findings],
            "accepted": self.accepted, "rejectedBecause": self.rejected_because,
        }


@dataclass(frozen=True, slots=True)
class PageFitAdjustment:
    status: AdjustmentStatus
    reason: str
    original: dict[str, Any]
    candidates: tuple[FitCandidate, ...] = ()
    chosen: int | None = None
    #: 고른 후보를 쓴 경로. 고르지 않았거나 *output* 을 주지 않았으면 ``None``.
    output: str | None = None
    measurement: str = "layout_estimate"
    limits: dict[str, Any] = field(default_factory=dict)
    #: 원본 문단의 꼬리 줄 진단(쪽 판정과 별개).
    tail_lines: tuple[dict[str, Any], ...] = ()

    @property
    def ok(self) -> bool:
        return self.status in ("adjusted", "already_fit")

    def to_dict(self) -> dict[str, Any]:
        measured = self.measurement == "hancom_oracle"
        return {
            "schemaVersion": PAGE_FIT_CANDIDATES_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "reason": self.reason,
            "measurement": self.measurement,
            "hancomMeasured": measured,
            "original": dict(self.original),
            "candidates": [item.to_dict() for item in self.candidates],
            "chosen": self.chosen,
            "output": self.output,
            "sourceModified": False,
            "limits": dict(self.limits),
            "tailLines": [dict(item) for item in self.tail_lines],
            "warnings": [PAGE_FIT_ORACLE_SCOPE if measured else PAGE_FIT_IS_ESTIMATE],
        }


# ---------------------------------------------------------------------------
# 비교
# ---------------------------------------------------------------------------


def _summary(report: PageFitReport) -> dict[str, Any]:
    return {
        "status": report.status,
        "basis": report.basis,
        "pageCount": report.page_count,
        "lastPageFillRatio": report.last_page_fill_ratio,
        "lastPageLines": report.last_page_lines,
        "strandedHeadings": sum(1 for finding in report.findings if finding.code == "stranded_heading"),
        "findingCodes": sorted({finding.code for finding in report.findings}),
        "unverified": list(report.unverified),
    }


def _problem_key(finding: Any) -> tuple[Any, ...]:
    return finding.code, finding.section, finding.paragraph, finding.table, finding.row, finding.object


def _problems(report: PageFitReport) -> dict[tuple[Any, ...], Any]:
    return {_problem_key(finding): finding for finding in report.findings
            if finding.severity in ("error", "warning") and finding.code not in _GOAL_CODES}


def _goals(report: PageFitReport) -> set[str]:
    return {finding.code for finding in report.findings if finding.code in _GOAL_CODES}


# ---------------------------------------------------------------------------
# 후보 만들기
# ---------------------------------------------------------------------------


def _fingerprint(document: Any) -> tuple[Any, ...]:
    """후보가 지켜야 하는 것: 글 전체(숫자 포함)와 일부러 넣은 쪽·단 나눔."""

    breaks = tuple(
        (bool(paragraph.page_break), bool(paragraph.page_break_before), paragraph.element.get("columnBreak") == "1")
        for section in document.sections for paragraph in section.paragraphs
    )
    return document.text.plain(), breaks, len(document.tables.with_nested)


def _is_percent(spacing: Any) -> bool:
    kind = getattr(spacing, "type", None)
    return str(getattr(kind, "value", kind)).upper() == "PERCENT"


def _shrink(document: Any, strength: float, line_floor: float | None, paragraph_floor: float | None) -> int:
    """본문과 표 칸의 문단 간격을 한도 쪽으로 *strength* 만큼 줄이고, 바뀐 문단 수를 돌려준다."""

    changed = 0
    for place in document.text.iter_paragraphs(where=_ADJUSTED_PLACES):
        paragraph = place.paragraph
        touched = False
        if line_floor is not None:
            spacing = paragraph.line_spacing
            if spacing is not None and _is_percent(spacing) and spacing.value > line_floor:
                target = round(spacing.value - (spacing.value - line_floor) * strength)
                if target != spacing.value:
                    paragraph.line_spacing = target
                    touched = True
        if paragraph_floor is not None:
            scale = 1 - (1 - paragraph_floor) * strength
            for name in ("spacing_before_pt", "spacing_after_pt"):
                value = getattr(paragraph, name)
                if value and value > 0:
                    target = round(value * scale, 1)
                    if target != value:
                        setattr(paragraph, name, target)
                        touched = True
        changed += touched
    return changed


def _make_candidate(source: str, target: str, strength: float, line_floor: float | None,
                    paragraph_floor: float | None, expected: tuple[Any, ...]) -> tuple[int, bool]:
    """후보를 *target* 에 쓰고 (바뀐 문단 수, 글·쪽 나눔이 그대로인가) 를 돌려준다."""

    from hwpx import HwpxDocument

    document = HwpxDocument.open(source)
    try:
        changed = _shrink(document, strength, line_floor, paragraph_floor)
        if changed:
            document.save(target)
    finally:
        document.close()
    if not changed:
        return 0, True
    saved = HwpxDocument.open(target)
    try:
        return changed, _fingerprint(saved) == expected
    finally:
        saved.close()


# ---------------------------------------------------------------------------
# 꼬리 줄
# ---------------------------------------------------------------------------


def find_short_tail_lines(document: Any, *, max_chars: int = 2) -> tuple[dict[str, Any], ...]:
    """본문 문단 가운데 마지막 줄에 *max_chars* 글자 이하만 남는 것(조판 추정 기준).

    쪽 맞춤과는 별개의 진단이다. 한 줄짜리 문단(짧은 제목), 제목 문단, 글머리표·번호 목록, 일부러
    줄을 바꿔 생긴 마지막 줄은 뺀다. 표 칸 안의 문단은 보지 않는다.
    """

    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise ValueError("max_chars must be a positive integer")
    from hwpx.experimental import estimate_layout

    from .page_fit import _paragraph_marks

    layout = estimate_layout(document)
    marks = _paragraph_marks(document)
    found: list[dict[str, Any]] = []
    for placed in layout.paragraphs:
        lines = [line for line in placed.lines if not line.hidden and line.text is not None]
        if len(lines) < 2 or any(line.label is not None for line in lines):
            continue
        if not isinstance(marks, str) and marks.get((placed.section, placed.paragraph), (False, False))[0]:
            continue
        tail = lines[-1].text.strip()
        if not tail or len(tail) > max_chars or lines[-2].text.endswith(("\n", "\r", "\u2028")):
            continue
        found.append({
            "code": "short_tail_line", "basis": "layout_estimate",
            "section": placed.section, "paragraph": placed.paragraph, "page": lines[-1].position.page + 1,
            "lines": len(lines), "tailText": tail, "tailChars": len(tail),
            "message": f"문단의 마지막 줄에 '{tail}' {len(tail)}글자만 남습니다.",
        })
    return tuple(found)


# ---------------------------------------------------------------------------
# 맞추기
# ---------------------------------------------------------------------------


def _validated(max_pages: Any, expected_pages: Any, line_floor: Any, paragraph_floor: Any, steps: Any) -> None:
    if max_pages is None and expected_pages is None:
        raise ValueError("give max_pages or expected_pages: there is nothing to fit without a page goal")
    if line_floor is not None and (isinstance(line_floor, bool) or not isinstance(line_floor, (int, float))
                                   or not 50 <= line_floor <= 500):
        raise ValueError("line_spacing_floor must be a percent line spacing from 50 to 500")
    if paragraph_floor is not None and (isinstance(paragraph_floor, bool)
                                        or not isinstance(paragraph_floor, (int, float))
                                        or not 0 <= paragraph_floor <= 1):
        raise ValueError("paragraph_spacing_floor must be a scale from 0 to 1")
    if isinstance(steps, bool) or not isinstance(steps, int) or not 1 <= steps <= MAX_STEPS:
        raise ValueError(f"steps must be an integer from 1 to {MAX_STEPS}")


def _judge(original: PageFitReport, report: PageFitReport, preserved: bool,
           ) -> tuple[bool, str | None, tuple[dict[str, Any], ...]]:
    known = _problems(original)
    new = tuple(finding.to_dict() for key, finding in _problems(report).items() if key not in known)
    if not preserved:
        return False, "글이나 지정한 쪽 나눔이 원본과 달라졌습니다.", new
    if report.status == "unverified":
        return False, "후보를 판정하지 못했습니다.", new
    if report.basis != original.basis:
        return False, "원본과 같은 방식으로 재지 못해 비교할 수 없습니다.", new
    if new:
        return False, "원본에 없던 문제가 생겼습니다: " + ", ".join(sorted({item["code"] for item in new})), new
    left = _goals(report)
    if left:
        return False, "문제가 남아 있습니다: " + ", ".join(sorted(left)), new
    return True, None, new


def fit_new_document(
    source: str | os.PathLike[str],
    output: str | os.PathLike[str] | None = None,
    *,
    max_pages: int | None = None,
    expected_pages: int | None = None,
    line_spacing_floor: float | None = None,
    paragraph_spacing_floor: float | None = None,
    steps: int = 4,
    tail_lines: int = 3,
    tail_ratio: float = 0.1,
    oracle: Any = "off",
) -> PageFitAdjustment:
    """방금 만든 문서 *source* 가 쪽 목표에 들어오도록 허용한 범위 안에서 간격을 줄인 후보를 비교한다.

    *line_spacing_floor* 는 줄 간격(글자에 따라, %)을 이 값까지만 줄여도 된다는 허락이고,
    *paragraph_spacing_floor* 는 문단 위·아래 간격을 원래의 이 비율(0~1)까지만 줄여도 된다는 허락이다.
    둘 다 없으면 아무것도 하지 않는다(``not_attempted``). 후보는 *steps* 개(최대 8)이고, 약한 것부터 재서
    쪽 수 초과·마지막 쪽 짜투리가 사라지고 새 문제가 없는 첫 후보를 고른다. 고른 후보는 *output* 에
    쓴다(*output* 이 없으면 비교만 한다). *source* 는 바꾸지 않는다.

    *max_pages*, *expected_pages*, *tail_lines*, *tail_ratio*, *oracle* 은
    :func:`~hwpx_automation.page_fit.check_page_fit` 의 것과 같다.
    """

    _validated(max_pages, expected_pages, line_spacing_floor, paragraph_spacing_floor, steps)
    source = os.fspath(source)
    if output is not None:
        output = os.fspath(output)
        if os.path.abspath(output) == os.path.abspath(source):
            raise ValueError("output must not be the source file: the first output is kept as it is")
    check = {"max_pages": max_pages, "expected_pages": expected_pages, "tail_lines": tail_lines,
             "tail_ratio": tail_ratio, "oracle": oracle}
    limits = {"maxPages": max_pages, "expectedPages": expected_pages, "lineSpacingFloor": line_spacing_floor,
              "paragraphSpacingFloor": paragraph_spacing_floor, "steps": steps}

    original = check_page_fit(source, **check)
    try:
        tails = find_short_tail_lines(source)
    except Exception:  # 진단일 뿐이다: 추정이 문서를 따라가지 못하면 비워 둔다
        tails = ()

    def done(status: AdjustmentStatus, reason: str, candidates: Sequence[FitCandidate] = (),
             chosen: int | None = None, written: str | None = None) -> PageFitAdjustment:
        return PageFitAdjustment(status, reason, _summary(original), tuple(candidates), chosen, written,
                                 original.basis, limits, tails)

    if original.status == "unverified":
        return done("unverified", "원본의 쪽 맞춤을 판정하지 못해 원본을 그대로 둡니다.")
    if original.ok:
        return done("already_fit", "원본이 이미 쪽 목표에 맞습니다.")
    if not _goals(original):
        return done("not_applicable", "간격을 줄여 풀 수 있는 문제(쪽 수 초과, 마지막 쪽 짜투리)가 아닙니다.")
    if line_spacing_floor is None and paragraph_spacing_floor is None:
        return done("not_attempted", "줄 간격·문단 간격을 줄여도 된다는 범위를 주지 않아 후보를 만들지 않았습니다.")

    from hwpx import HwpxDocument

    opened = HwpxDocument.open(source)
    try:
        expected = _fingerprint(opened)
    finally:
        opened.close()

    candidates: list[FitCandidate] = []
    with tempfile.TemporaryDirectory(prefix="hwpx-fit-") as scratch:
        for index in range(1, steps + 1):
            strength = round(index / steps, 3)
            target = os.path.join(scratch, f"candidate-{index}.hwpx")
            changed, preserved = _make_candidate(source, target, strength, line_spacing_floor,
                                                 paragraph_spacing_floor, expected)
            if not changed:
                continue  # 이 세기에서는 바뀌는 문단이 없다(이미 한도이거나 줄일 간격이 없다)
            report = check_page_fit(target, **check)
            accepted, why, new = _judge(original, report, preserved)
            candidates.append(FitCandidate(index, strength, changed, _summary(report), new, accepted, why))
            if accepted:
                if output is not None:
                    publish_document_file(output, target)
                return done("adjusted", f"후보 {index}(세기 {strength:g})에서 문제가 사라지고 새 문제가 없습니다.",
                            candidates, index, output)
    if not candidates:
        return done("kept_original", "허용한 범위 안에서 줄일 수 있는 줄 간격·문단 간격이 없어 원본을 그대로 둡니다.")
    return done("kept_original", "허용한 범위 안의 후보로는 문제가 풀리지 않아 원본을 그대로 둡니다.", candidates)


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
        prog=f"{prog} fit-new-document" if prog else "fit-new-document",
        description=(
            "For a document you just generated: try a few candidates with line and paragraph spacing reduced "
            "within the range you allow, re-check each, and write the least-changed one that meets the page "
            "goal without a new problem. The input is never changed; with no such candidate nothing is written. "
            "Not for forms received from an institution."
        ),
        epilog=(
            "Exit status: 0 adjusted or already fits, 1 the original is kept (no candidate qualified or none "
            "was allowed), 2 usage error or unreadable input, 3 the page fit could not be judged."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the newly generated .hwpx (kept as it is)")
    parser.add_argument("--out", metavar="FILE", help="where to write the chosen candidate (omit to compare only)")
    parser.add_argument("--max-pages", type=int, metavar="N", help="the document must not run past N pages")
    parser.add_argument("--expected-pages", type=int, metavar="N", help="the document must be exactly N pages")
    parser.add_argument("--line-spacing-floor", type=float, metavar="PERCENT",
                        help="lowest percent line spacing you allow (for example 150)")
    parser.add_argument("--paragraph-spacing-floor", type=float, metavar="SCALE",
                        help="lowest scale of paragraph spacing you allow, 0 to 1 (for example 0.5)")
    parser.add_argument("--steps", type=int, default=4, metavar="N", help=f"candidates to try, 1 to {MAX_STEPS}")
    parser.add_argument("--oracle", choices=("off", "auto", "required"), default="off",
                        help="measure page count and last page with Hancom, as check-page-fit does")
    parser.add_argument("--json", action="store_true", help="print one JSON object instead of text")
    return parser


def _human(result: PageFitAdjustment) -> str:
    lines = [f"쪽 맞춤 후보: {result.status}", result.reason,
             f"- 원본: {result.original['pageCount']}쪽, 마지막 쪽 채움 {result.original['lastPageFillRatio']}"]
    for item in result.candidates:
        mark = "선택" if item.accepted else f"제외({item.rejected_because})"
        lines.append(f"- 후보 {item.index}: {item.summary['pageCount']}쪽, 마지막 쪽 채움 "
                     f"{item.summary['lastPageFillRatio']}, 바뀐 문단 {item.paragraphs_changed}개, {mark}")
    if result.output:
        lines.append(f"쓴 파일: {result.output}")
    lines.extend(f"- [꼬리 줄] {item['message']}" for item in result.tail_lines)
    lines.append(PAGE_FIT_ORACLE_SCOPE if result.measurement == "hancom_oracle" else PAGE_FIT_IS_ESTIMATE)
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """``fit-new-document`` 를 돌리고 종료 코드를 돌려준다."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["fit-new-document"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"schemaVersion": PAGE_FIT_CANDIDATES_SCHEMA_VERSION, "ok": False,
                                  "status": "error", "error": {"code": code, "message": message}},
                                 ensure_ascii=False) + "\n")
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
        return fail("input_not_found", message, f"fit-new-document: {message}\n")
    try:
        result = fit_new_document(
            source, args.out, max_pages=args.max_pages, expected_pages=args.expected_pages,
            line_spacing_floor=args.line_spacing_floor, paragraph_spacing_floor=args.paragraph_spacing_floor,
            steps=args.steps, oracle=args.oracle,
        )
    except ValueError as error:
        return fail("usage", str(error), f"fit-new-document: {error}\n")
    except Exception as error:  # 열 수 없는 파일: HWPX 가 아니거나 깨졌다
        message = f"cannot read {source} as HWPX: {error}"
        return fail("input_unreadable", message, f"fit-new-document: {message}\n")
    out.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n" if as_json else _human(result))
    if result.status == "unverified":
        return EXIT_UNVERIFIED
    return EXIT_OK if result.ok else EXIT_KEPT


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
