# SPDX-License-Identifier: Apache-2.0
"""쪽 맞춤(page-fit) 점검: 한/글 없이, 조판 추정으로.

만든 문서가 의도한 쪽 수 안에 들어오는지, 마지막 쪽에 짜투리만 넘어갔는지, 표·개체가
쪽 경계에서 잘리거나 본문 폭을 넘는지를 :func:`hwpx.experimental.estimate_layout` 의 추정
위에서 판정한다. 판정은 한/글의 조판이 아니라 **추정**이다(``basis == "layout_estimate"``):
추정이 문서를 따라가지 못하면 통과가 아니라 ``unverified`` 를, 일부만 근사했으면
``approximate`` 사유를 돌려준다.

``oracle="auto"`` (또는 ``"required"``)를 주면 닿는 한/글로 렌더해 **쪽 수와 마지막 쪽 채움**을
실측으로 바꾼다(``basis == "hancom_oracle"``). 표·개체 경계 판정은 그때도 추정에서 온다(발견
항목마다 ``basis`` 가 붙는다).

    from hwpx_automation.page_fit import check_page_fit

    report = check_page_fit("out.hwpx", max_pages=2)
    report.status      # "fit" | "overflow" | "clipped" | "split_risk" | "orphan_tail" | "underflow" | "unverified"
    report.to_dict()   # 구조화된 JSON

명령줄: ``hwpx check-page-fit out.hwpx --max-pages 2 --oracle auto --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field, replace
from typing import Any, Literal, Sequence, TextIO

__all__ = [
    "PAGE_FIT_IS_ESTIMATE",
    "PAGE_FIT_ORACLE_SCOPE",
    "PAGE_FIT_SCHEMA_VERSION",
    "OracleUse",
    "PageFitFinding",
    "PageFitReport",
    "check_page_fit",
    "main",
]

PAGE_FIT_SCHEMA_VERSION = "hwpx.page-fit.v1"

#: 모든 추정 기반 결과에 붙는 말. 추정 쪽 수는 한/글과 한 쪽 이상 다를 수 있다
#: (:data:`hwpx_automation.preview_output_models.PAGE_COUNT_IS_ESTIMATE` 와 같은 근거).
PAGE_FIT_IS_ESTIMATE = (
    "쪽 수와 쪽 나눔은 한/글의 조판이 아니라 엔진의 추정입니다. 한 쪽 이상 다를 수 있으니, 쪽 수나 "
    "\"N쪽 이내\"를 확언하기 전에 한/글로 렌더해 확인하세요 (`hwpx render-pdf in.hwpx out.pdf --json`, "
    "python-hwpx-automation[oracle])."
)

#: 한/글로 잰 결과에 붙는 말: 잰 것은 쪽 수와 마지막 쪽뿐이다.
PAGE_FIT_ORACLE_SCOPE = (
    "쪽 수와 마지막 쪽 채움은 한/글 렌더로 잰 값입니다. 표·개체가 쪽 경계에서 잘리는지는 한/글 렌더가 아니라 "
    "엔진의 추정으로 본 것입니다 (findings 의 basis)."
)

PageFitStatus = Literal["fit", "overflow", "clipped", "split_risk", "orphan_tail", "underflow", "unverified"]
FindingSeverity = Literal["error", "warning", "info"]
PageFitBasis = Literal["layout_estimate", "hancom_oracle"]
OracleMode = Literal["off", "auto", "required"]

EXIT_FIT = 0
EXIT_NOT_FIT = 1
EXIT_USAGE = 2
EXIT_UNVERIFIED = 3

_HWPUNIT_PER_MM = 7200 / 25.4
#: 쪽·용지 끝을 넘었다고 보는 여유(약 0.35 mm): 추정의 반올림을 넘침으로 읽지 않는다.
_EDGE_TOLERANCE = 100
#: 표·개체가 단 폭을 넘었다고 보는 여유(2 mm): 본문 폭에 꼭 맞춘 표의 테두리 몫.
_WIDTH_TOLERANCE = 567
#: 마지막 쪽이 이만큼 차 있으면 한/글에서 한 쪽 더 넘어갈 수 있다고 알린다.
_NEARLY_FULL = 0.97
#: 잘린 행의 한쪽 조각이 이보다 낮으면(10 mm, 한두 줄) 어색하게 잘린 것으로 본다.
_SLIVER = 2835
#: 본문 높이의 이 몫보다 낮은 행은 한 쪽에 통째로 둘 수 있었던 행이다.
_SMALL_ROW = 0.25
#: 이보다 먼 좌표(용지의 열 배)는 잰 자리가 아니라 읽지 못한 값이다.
_SANE_PAPERS = 10
#: PDF 에서 본문 안팎을 가르는 여유(pt)와, 표·그림으로 세는 그림 요소의 최소 높이(pt).
_PDF_TOLERANCE = 2.0
_PDF_BLOCK_HEIGHT = 20.0
_PDF_NOISE = 0.01  # pt. 좌우 경계에서 봐주는 것은 좌표의 반올림 오차뿐이다
#: 글 사이에 자리를 차지하지 않는 배치: 쪽 아래를 넘어도 본문을 밀지 않는다.
_FLOATING_WRAPS = frozenset({"BEHIND_TEXT", "IN_FRONT_OF_TEXT"})
_MAX_APPROXIMATE_REASONS = 20

# 종합 status 는 가장 무거운 것 하나다. 하나하나는 findings 에 다 있다.
_STATUS_OF_CODE: dict[str, PageFitStatus] = {
    "page_count_over": "overflow",
    "table_past_page_bottom": "clipped",
    "table_wider_than_column": "clipped",
    "object_off_paper": "clipped",
    "object_past_page_bottom": "clipped",
    "object_wider_than_body": "clipped",
    "table_row_split": "split_risk",
    "table_stranded_row": "split_risk",
    "stranded_heading": "split_risk",
    "orphan_tail": "orphan_tail",
    "page_count_under": "underflow",
}
_STATUS_ORDER: tuple[PageFitStatus, ...] = ("overflow", "clipped", "split_risk", "orphan_tail", "underflow")


@dataclass(frozen=True)
class PageFitFinding:
    """발견 하나. *page* 는 1부터 세는 쪽, *section*·*paragraph*·*table*·*object* 는 0부터 세는
    원본 위치(구역, 구역 본문의 문단, 그 문단 안의 표·개체 순번), *row* 는 표의 0부터 세는 행."""

    code: str
    severity: FindingSeverity
    message: str
    hint: str | None = None
    page: int | None = None
    section: int | None = None
    paragraph: int | None = None
    table: int | None = None
    row: int | None = None
    object: int | None = None
    detail: dict[str, Any] = field(default_factory=dict)
    #: 이 발견이 선 근거: 조판 추정, 또는 한/글 렌더로 잰 값.
    basis: PageFitBasis = "layout_estimate"

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code, "severity": self.severity, "basis": self.basis, "message": self.message,
        }
        for key in ("hint", "page", "section", "paragraph", "table", "row", "object"):
            value = getattr(self, key)
            if value is not None:
                payload[key] = value
        if self.detail:
            payload["detail"] = dict(self.detail)
        return payload


@dataclass(frozen=True)
class OracleUse:
    """한/글 렌더를 썼는지: *mode* 는 청한 것, *used* 는 실제로 쟀는지, *backend* 는 잰 한/글
    (``windows``·``mac``·주입한 백엔드의 클래스 이름), *reason* 은 재지 못한 까닭."""

    mode: OracleMode = "off"
    used: bool = False
    backend: str | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "used": self.used, "backend": self.backend, "reason": self.reason}


@dataclass(frozen=True)
class PageFitReport:
    """:func:`check_page_fit` 의 결과.

    *basis* 가 ``layout_estimate`` 면 ``status == "fit"`` 은 추정으로 본 문제가 없다는 뜻이지 한/글이
    그렇게 조판한다는 확인이 아니다. ``hancom_oracle`` 이면 *page_count*·*last_page_fill_ratio*·
    *last_page_lines* 는 한/글 렌더로 잰 값이고 *estimated_page_count* 가 추정이 본 쪽 수다.
    *unverified* 가 비어 있지 않으면 판정하지 못한 것이고 쪽 수도 없다.
    *approximate* 는 추정은 됐지만 따라가지 못한 요소(글상자 안의 글, 폭 표에 없는 글꼴, 자리를
    재지 못한 표·개체)다: 판정은 그대로지만 그 요소는 보지 못했다.
    """

    status: PageFitStatus
    page_count: int | None
    max_pages: int | None = None
    expected_pages: int | None = None
    last_page_fill_ratio: float | None = None
    last_page_lines: int | None = None
    findings: tuple[PageFitFinding, ...] = ()
    unverified: tuple[str, ...] = ()
    approximate: tuple[str, ...] = ()
    basis: PageFitBasis = "layout_estimate"
    estimated_page_count: int | None = None
    oracle: OracleUse = field(default_factory=OracleUse)

    @property
    def ok(self) -> bool:
        return self.status == "fit"

    def to_dict(self) -> dict[str, Any]:
        measured = self.basis == "hancom_oracle"
        return {
            "schemaVersion": PAGE_FIT_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "basis": self.basis,
            "pageCount": self.page_count,
            "pageCountAuthority": "hancom" if measured else "estimate",
            "estimatedPageCount": self.estimated_page_count,
            "maxPages": self.max_pages,
            "expectedPages": self.expected_pages,
            "lastPageFillRatio": self.last_page_fill_ratio,
            "lastPageLines": self.last_page_lines,
            "findings": [finding.to_dict() for finding in self.findings],
            "unverified": list(self.unverified),
            "approximate": list(self.approximate),
            "oracle": self.oracle.to_dict(),
            "warnings": [PAGE_FIT_ORACLE_SCOPE if measured else PAGE_FIT_IS_ESTIMATE],
        }


def check_page_fit(
    document: Any,
    *,
    max_pages: int | None = None,
    expected_pages: int | None = None,
    tail_lines: int = 3,
    tail_ratio: float = 0.1,
    oracle: Any = "off",
) -> PageFitReport:
    """*document* (경로, 바이트 또는 ``HwpxDocument``)의 쪽 맞춤을 점검한다.

    *max_pages* 를 넘으면 ``overflow``; *expected_pages* 는 정확히 그 쪽 수여야 한다(넘으면
    ``overflow``, 모자라면 ``underflow``). 둘 다 없으면 쪽 수는 보고만 한다. 여러 쪽 문서의 마지막
    쪽에 글이 *tail_lines* 줄 이하만 있거나 본문 높이의 *tail_ratio* 이하만 차 있으면
    ``orphan_tail`` 이다. 표·개체는 쪽 아래나 단 폭을 넘으면 ``clipped``, 행이 중간에서 잘리거나 한
    행만 떨어져 남으면 ``split_risk`` 다(긴 표가 행 사이에서 넘어가는 것은 문제로 보지 않는다).

    *oracle* 이 ``"off"`` (기본)면 조판 추정만 쓴다. ``"auto"`` 는 닿는 한/글이 있으면 렌더해 쪽 수와
    마지막 쪽을 실측으로 바꾸고, 없으면 추정 결과에 그 까닭(``report.oracle.reason``)을 붙인다.
    ``"required"`` 는 한/글로 재지 못하면 ``unverified`` 다. 렌더 백엔드(``available()``·
    ``render_pdf(hwpx, pdf)``)를 직접 줄 수도 있다(``"required"`` 처럼 다룬다). 한/글로 재려면
    *document* 가 경로여야 한다(한/글은 파일을 연다).
    """

    for name, value in (("max_pages", max_pages), ("expected_pages", expected_pages)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise ValueError(f"{name} must be a positive integer")
    if isinstance(tail_lines, bool) or not isinstance(tail_lines, int) or tail_lines < 0:
        raise ValueError("tail_lines must be a non-negative integer")
    if not 0 <= tail_ratio < 1:
        raise ValueError("tail_ratio must be at least 0 and less than 1")
    if isinstance(oracle, str) and oracle not in ("off", "auto", "required"):
        raise ValueError("oracle must be 'off', 'auto', 'required' or a render backend")
    if oracle != "off" and not isinstance(document, (str, os.PathLike)):
        raise ValueError("a Hancom render needs the document as a path: save it first")

    from hwpx.experimental import estimate_layout

    layout = estimate_layout(document)
    limits = _Limits(max_pages, expected_pages, tail_lines, tail_ratio)
    estimated = _estimated_report(layout, limits, _paragraph_marks(document))
    if isinstance(oracle, str) and oracle == "off":
        return estimated
    mode: OracleMode = oracle if isinstance(oracle, str) else "required"  # type: ignore[assignment]
    measured, use = _measure_with_hancom(document, oracle, mode, _last_body(layout))
    if measured is None:
        if mode == "auto":
            return replace(estimated, oracle=use)
        return PageFitReport(
            "unverified", None, max_pages, expected_pages,
            unverified=(f"Hancom render: {use.reason}",), approximate=estimated.approximate,
            estimated_page_count=estimated.page_count, oracle=use,
        )
    return _measured_report(estimated, layout, measured, use, limits)


@dataclass(frozen=True)
class _Limits:
    max_pages: int | None
    expected_pages: int | None
    tail_lines: int
    tail_ratio: float

    @property
    def page_limit(self) -> int | None:
        return self.expected_pages if self.expected_pages is not None else self.max_pages


def _status_of(findings: Sequence[PageFitFinding]) -> PageFitStatus:
    statuses = {_STATUS_OF_CODE[finding.code] for finding in findings if finding.code in _STATUS_OF_CODE}
    return next((name for name in _STATUS_ORDER if name in statuses), "fit")


def _capped(reasons: Sequence[str]) -> tuple[str, ...]:
    if len(reasons) <= _MAX_APPROXIMATE_REASONS:
        return tuple(reasons)
    rest = len(reasons) - _MAX_APPROXIMATE_REASONS
    return (*reasons[:_MAX_APPROXIMATE_REASONS], f"... and {rest} more")


def _nearly_full(fill: float | None, page_count: int, limits: _Limits, basis: PageFitBasis) -> list[PageFitFinding]:
    if fill is None or fill < _NEARLY_FULL or limits.page_limit != page_count:
        return []
    if basis == "hancom_oracle":
        message = f"마지막 쪽이 {fill:.0%} 차 있습니다. 한두 줄만 더해도 {page_count + 1}쪽이 됩니다."
        hint = None
    else:
        message = (f"마지막 쪽이 {fill:.0%} 차 있습니다. 한/글의 조판이 추정보다 조금만 길어도 "
                   f"{page_count + 1}쪽이 됩니다.")
        hint = "쪽 수가 중요하면 한/글 렌더로 확인하세요."
    return [PageFitFinding("last_page_nearly_full", "info", message, hint=hint, page=page_count,
                           detail={"fillRatio": fill}, basis=basis)]


def _estimated_report(layout: Any, limits: _Limits, marks: "_Marks | str | None" = None) -> PageFitReport:
    """조판 추정만으로 본 결과."""

    estimate = layout.estimate
    if estimate.pages is None or not layout.pages:
        reasons = tuple(estimate.unsupported) or ("the layout estimate gave no pages",)
        return PageFitReport("unverified", None, limits.max_pages, limits.expected_pages, unverified=reasons)

    page_count = int(estimate.pages)
    findings: list[PageFitFinding] = []
    approximate: list[str] = list(getattr(estimate, "warnings", ()) or ())
    pages = {page.page: page for page in layout.pages}

    findings.extend(_page_count_findings(layout, page_count, limits.max_pages, limits.expected_pages))
    for table in layout.tables:
        findings.extend(_table_findings(table, pages, approximate))
    for placed in layout.objects:
        findings.extend(_object_findings(placed, pages, approximate))
    if isinstance(marks, str):
        approximate.append(marks)
    elif marks is not None:
        findings.extend(_stranded_heading_findings(layout, marks))
    tail, fill, lines = _last_page(layout, pages, page_count, limits.tail_lines, limits.tail_ratio)
    findings.extend(tail)
    findings.extend(_nearly_full(fill, page_count, limits, "layout_estimate"))
    return PageFitReport(_status_of(findings), page_count, limits.max_pages, limits.expected_pages, fill, lines,
                         tuple(findings), (), _capped(approximate), estimated_page_count=page_count)


def _mm(hwpunit: float) -> float:
    return round(hwpunit / _HWPUNIT_PER_MM, 1)


def _body_bottom(page: Any) -> int:
    return page.body[1] + page.body[3]


def _page_count_findings(
    layout: Any, page_count: int, max_pages: int | None, expected_pages: int | None,
    basis: PageFitBasis = "layout_estimate",
) -> list[PageFitFinding]:
    """쪽 수 한도에 대한 발견. *layout* 은 넘친 첫 문단을 찾을 조판 추정이다(쪽 수가 그 추정과
    다르면 ``None``: 추정의 쪽 나눔으로는 그 문단을 가리킬 수 없다)."""

    findings: list[PageFitFinding] = []
    counted = "한/글이 조판한" if basis == "hancom_oracle" else "추정"
    limits = [limit for limit in (max_pages, expected_pages) if limit is not None]
    limit = min(limits) if limits else None
    if limit is not None and page_count > limit:
        # 넘친 첫 쪽에서 시작하는 문단: 거기서부터가 줄여야 할 분량이다.
        first = (None, None) if layout is None else next(
            ((placed.section, placed.paragraph) for placed in layout.paragraphs
             if any(line.position.page >= limit for line in placed.lines)),
            (None, None),
        )
        findings.append(PageFitFinding(
            "page_count_over", "error",
            f"{counted} 쪽 수가 {page_count}쪽으로, 목표 {limit}쪽을 {page_count - limit}쪽 넘습니다.",
            hint="넘친 쪽의 분량만큼 본문을 줄이거나 여백·줄 간격·글자 크기·표 행 높이를 줄이세요.",
            page=limit + 1, section=first[0], paragraph=first[1],
            detail={"pageCount": page_count, "limit": limit, "excessPages": page_count - limit}, basis=basis,
        ))
    if expected_pages is not None and page_count < expected_pages:
        findings.append(PageFitFinding(
            "page_count_under", "warning",
            f"{counted} 쪽 수가 {page_count}쪽으로, 기대한 {expected_pages}쪽보다 {expected_pages - page_count}쪽 적습니다.",
            detail={"pageCount": page_count, "expected": expected_pages}, basis=basis,
        ))
    return findings


def _column_width(page: Any, column: int, top: int | None) -> int:
    """*page* 의 *top* 높이에서 *column* 번째 단의 폭 (단 영역을 모르면 본문 폭)."""

    chosen = None
    for area in page.column_areas:
        if chosen is None or top is None or area.top <= top:
            chosen = area
    if chosen is not None and 0 <= column < len(chosen.widths):
        return int(chosen.widths[column])
    return int(page.body[2])


def _awkward_row_cut(own: list[Any], pages: dict[int, Any]) -> tuple[Any, int, int] | None:
    """쪽 경계에서 어색하게 잘린 첫 행: (넘어간 쪽의 조각, 가장 작은 조각의 높이, 행 전체 높이).

    쪽보다 긴 셀이 쪽을 넘어 이어지는 것은 양식 문서의 보통 모습이라 문제로 보지 않는다. 어색한 것은
    한 쪽에 다 들어갈 만큼 낮은 행이 잘린 경우와, 잘린 한쪽에 한두 줄 높이만 남은 경우다.
    """

    pieces: dict[int, list[Any]] = {}
    for row in own:
        pieces.setdefault(row.row, []).append(row)
    for parts in pieces.values():
        if len({(part.page, part.column) for part in parts}) < 2 or any(part.height is None for part in parts):
            continue
        whole = sum(part.height for part in parts)
        sliver = min(part.height for part in parts)
        page = pages.get(parts[0].page)
        small = page is not None and whole <= page.body[3] * _SMALL_ROW
        if sliver <= _SLIVER or small:
            return parts[1], sliver, whole
    return None


def _table_findings(table: Any, pages: dict[int, Any], approximate: list[str]) -> list[PageFitFinding]:
    where: dict[str, Any] = {"section": table.section, "paragraph": table.paragraph, "table": table.table}
    label = f"table (section {table.section}, paragraph {table.paragraph}, #{table.table})"
    if not table.rows:
        approximate.extend(f"{label}: {reason}" for reason in table.unavailable or ("not placed",))
        return []
    approximate.extend(f"{label}: {reason}" for reason in table.unavailable)
    if table.moved is None:
        return []  # 셀 안의 표, 머리말·꼬리말의 표, 자리를 재지 못한 표: 본문 줄 위의 쪽 경계 판정이 서지 않는다
    return [
        *_table_split_findings(table, pages, where),
        *_table_bottom_findings(table, pages, where),
        *_table_width_findings(table, pages, where),
    ]


def _table_split_findings(table: Any, pages: dict[int, Any], where: dict[str, Any]) -> list[PageFitFinding]:
    """쪽 경계에서 어색하게 나뉜 표: 중간에 잘린 행, 한 행만 떨어져 남은 표."""

    findings: list[PageFitFinding] = []
    own = [row for row in table.rows if not row.repeated]
    row_pages: dict[tuple[int, int], list[int]] = {}  # (쪽, 단)마다 선 행
    for row in own:
        row_pages.setdefault((row.page, row.column), []).append(row.row)
    ordered = sorted(row_pages)

    if table.split == "cell-lines":
        cut = _awkward_row_cut(own, pages)
        if cut is not None:
            row, sliver, whole = cut
            findings.append(PageFitFinding(
                "table_row_split", "warning",
                "표의 행이 쪽 경계에서 중간에 잘려 두 쪽에 걸칩니다"
                + (f" (한쪽에 {_mm(sliver)} mm만 남습니다)." if sliver <= _SLIVER else " (한 쪽에 다 들어갈 높이입니다)."),
                hint="그 행의 내용을 줄이거나, 표 앞에서 쪽을 나누거나, 행이 쪽을 넘지 않게 표의 쪽 경계 설정을 바꾸세요.",
                page=row.page + 1, row=row.row,
                detail={"rowHeightMm": _mm(whole), "smallestPieceMm": _mm(sliver)}, **where,
            ))
    elif table.split == "rows" and len({row.row for row in own}) >= 3:
        first, last = row_pages[ordered[0]], row_pages[ordered[-1]]
        if len(first) == 1:
            findings.append(PageFitFinding(
                "table_stranded_row", "warning",
                "표의 첫 행만 쪽 끝에 남고 나머지는 다음 쪽으로 넘어갑니다.",
                hint="표 앞에서 쪽을 나누거나 앞의 분량을 조금 줄여 표가 한 쪽에서 시작하게 하세요.",
                page=ordered[0][0] + 1, row=first[0], detail={"edge": "first", "rowsOnPage": 1}, **where,
            ))
        if len(last) == 1:
            findings.append(PageFitFinding(
                "table_stranded_row", "warning",
                "표의 마지막 행만 다음 쪽으로 넘어갑니다.",
                hint="행 높이나 셀 안 여백을 조금 줄이면 표가 앞쪽에서 끝납니다.",
                page=ordered[-1][0] + 1, row=last[0], detail={"edge": "last", "rowsOnPage": 1}, **where,
            ))
    return findings


def _table_bottom_findings(table: Any, pages: dict[int, Any], where: dict[str, Any]) -> list[PageFitFinding]:
    """쪽 본문 아래로 넘어간 표 (가장 많이 넘어간 행 하나로 알린다)."""

    worst: tuple[int, Any, Any] | None = None
    for row in table.rows:
        page = pages.get(row.page)
        if page is None or row.top is None or row.height is None:
            continue
        over = row.top + row.height - _body_bottom(page)
        if over > _EDGE_TOLERANCE and (worst is None or over > worst[0]):
            worst = (over, row, page)
    if worst is None:
        return []
    over, row, page = worst
    past_paper = row.top + row.height > page.paper_height + _EDGE_TOLERANCE
    return [PageFitFinding(
        "table_past_page_bottom", "error",
        f"표가 쪽 본문 아래로 {_mm(over)} mm 넘어갑니다" + (" (용지 밖까지 나가 잘립니다)." if past_paper else "."),
        hint="표가 쪽을 넘어 나뉘도록 '글자처럼 취급'을 끄고 쪽 경계에서 나누게 하거나, 행 높이·내용을 줄이세요.",
        page=row.page + 1, row=row.row,
        detail={"overhangMm": _mm(over), "pastPaperEdge": past_paper}, **where,
    )]


def _table_width_findings(table: Any, pages: dict[int, Any], where: dict[str, Any]) -> list[PageFitFinding]:
    """단 폭을 넘은 표 (가장 많이 넘은 쪽 하나로 알린다)."""

    widest: tuple[float, Any, str] | None = None
    for row in table.rows:
        page = pages.get(row.page)
        if page is None or row.x is None or any(len(area.widths) > 1 for area in page.column_areas):
            continue  # 여러 단의 쪽에서는 단을 가로지르는 표가 정상이다
        rights = [cell.x + cell.width for cell in row.cells if cell.x is not None and cell.width is not None]
        if not rights:
            continue
        right = row.x + max(rights) - _column_width(page, row.column, row.top)
        for over, side in ((right, "right"), (-row.x, "left")):
            if over > _WIDTH_TOLERANCE and (widest is None or over > widest[0]):
                widest = (over, row, side)
    if widest is None:
        return []
    over, row, side = widest
    return [PageFitFinding(
        "table_wider_than_column", "warning",
        f"표가 본문 폭을 {'오른쪽' if side == 'right' else '왼쪽'}으로 {_mm(over)} mm 넘습니다.",
        hint="표 너비나 열 너비를 본문 폭 안으로 줄이세요.",
        page=row.page + 1, detail={"overhangMm": _mm(over), "side": side}, **where,
    )]


def _object_findings(placed: Any, pages: dict[int, Any], approximate: list[str]) -> list[PageFitFinding]:
    where: dict[str, Any] = {"section": placed.section, "paragraph": placed.paragraph, "object": placed.object_index}
    label = f"{placed.kind} (section {placed.section}, paragraph {placed.paragraph}, #{placed.object_index})"
    box = (placed.x, placed.top, placed.width, placed.height)
    page = pages.get(placed.page) if placed.page is not None else None
    if page is None or any(value is None for value in box):
        approximate.extend(f"{label}: {reason}" for reason in placed.unavailable or ("not placed",))
        return []
    x, top, width, height = box
    reach = _SANE_PAPERS * max(page.paper_width, page.paper_height)
    if any(abs(value) > reach for value in box):
        approximate.append(f"{label}: position not read as a place on the page")
        return []
    detail: dict[str, Any] = {"kind": placed.kind, "wrap": placed.wrap}
    over_paper = max(-x, -top, x + width - page.paper_width, top + height - page.paper_height)
    if over_paper > _EDGE_TOLERANCE:
        return [PageFitFinding(
            "object_off_paper", "error",
            f"개체({placed.kind})가 용지 밖으로 {_mm(over_paper)} mm 나가 잘립니다.",
            hint="개체의 크기를 줄이거나 위치를 용지 안으로 옮기세요.",
            page=placed.page + 1, detail={**detail, "overhangMm": _mm(over_paper)}, **where,
        )]
    if placed.wrap in _FLOATING_WRAPS:
        return []  # 글 앞·뒤의 개체(직인, 로고, 바탕)는 여백에 둘 수 있다
    over_bottom = top + height - _body_bottom(page)
    if over_bottom > _EDGE_TOLERANCE:
        return [PageFitFinding(
            "object_past_page_bottom", "warning",
            f"개체({placed.kind})가 쪽 본문 아래로 {_mm(over_bottom)} mm 넘어갑니다.",
            hint="개체의 높이를 줄이거나 개체 앞에서 쪽을 나누세요.",
            page=placed.page + 1, detail={**detail, "overhangMm": _mm(over_bottom)}, **where,
        )]
    over_right = x + width - (page.body[0] + page.body[2])
    if placed.wrap == "AS_CHARACTER" and over_right > _WIDTH_TOLERANCE:
        return [PageFitFinding(
            "object_wider_than_body", "warning",
            f"개체({placed.kind})가 본문 폭을 오른쪽으로 {_mm(over_right)} mm 넘습니다.",
            hint="개체의 너비를 본문 폭 안으로 줄이세요.",
            page=placed.page + 1, detail={**detail, "overhangMm": _mm(over_right)}, **where,
        )]
    return []


#: 제목으로 보는 문단 스타일 이름의 앞머리(개요 수준이 없는 문단에만 쓴다).
_HEADING_STYLE_PREFIXES = ("개요", "제목", "outline", "heading", "title")

#: (구역, 문단) -> (제목인가, 이 문단 앞에서 일부러 쪽·단을 나눴는가).
_Marks = dict[tuple[int, int], tuple[bool, bool]]


def _paragraph_marks(document: Any) -> "_Marks | str":
    """본문 문단마다 제목인지, 앞에서 일부러 나눴는지. 읽지 못하면 그 까닭(문자열)."""

    try:
        from hwpx import HwpxDocument

        opened = document if isinstance(document, HwpxDocument) else HwpxDocument.open(document)
        marks: _Marks = {}
        for section_index, section in enumerate(opened.sections):
            for index, paragraph in enumerate(section.paragraphs):
                style = paragraph.style
                name = (getattr(style, "name", None) or "").strip().lower()
                heading = paragraph.outline_level > 0 or name.startswith(_HEADING_STYLE_PREFIXES)
                broken = bool(
                    paragraph.page_break or paragraph.page_break_before
                    or paragraph.element.get("columnBreak") == "1"
                )
                marks[(section_index, index)] = (heading, broken)
        return marks
    except Exception as error:  # 점검의 다른 항목은 조판 추정만으로 선다
        return f"stranded-heading check skipped: paragraph shapes could not be read ({type(error).__name__})"


def _stranded_heading_findings(layout: Any, marks: _Marks) -> list[PageFitFinding]:
    """쪽·단 끝에 제목만 남고, 뒤따르는 내용이 다음 쪽·단에서 시작하는 경우.

    제목은 개요 수준이 있거나 제목 스타일인 문단이다(``keepWithNext`` 만으로는 제목으로 보지 않는다).
    뒤따르는 내용은 빈 문단을 건너뛴 다음 문단이고, 그것이 또 제목이어도 같다(제목 둘이 쪽을 사이에
    두고 갈리면 앞의 제목이 남은 것이다). 그 사이에서 일부러 쪽·단을 나눴으면 문제로 보지 않는다.
    구역이 바뀌는 자리도 보지 않는다."""

    blocks: dict[tuple[int, int], tuple[int, int]] = {}  # 표·개체가 시작하는 (쪽, 단)
    for table in layout.tables:
        rows = [row for row in table.rows if row.page is not None]
        if rows:
            start = (rows[0].page, getattr(rows[0], "column", None) or 0)
            key = (table.section, table.paragraph)
            blocks[key] = min(blocks.get(key, start), start)
    for placed in layout.objects:
        if placed.page is not None and placed.wrap not in _FLOATING_WRAPS:
            start = (placed.page, placed.column or 0)
            key = (placed.section, placed.paragraph)
            blocks[key] = min(blocks.get(key, start), start)

    # 구역마다 문단 순서대로: (문단, 첫 자리, 마지막 자리, 내용이 있는가)
    by_section: dict[int, list[tuple[int, tuple[int, int], tuple[int, int], bool]]] = {}
    for placed in layout.paragraphs:
        lines = [line for line in placed.lines if not line.hidden]
        if not lines:
            continue
        key = (placed.section, placed.paragraph)
        first = (lines[0].position.page, lines[0].position.column)
        last = (lines[-1].position.page, lines[-1].position.column)
        has_text = any(line.text is None or line.text.strip() for line in lines)
        if key in blocks:
            first = min(first, blocks[key]) if has_text else blocks[key]
        by_section.setdefault(placed.section, []).append((placed.paragraph, first, last, has_text or key in blocks))

    findings: list[PageFitFinding] = []
    for section, paragraphs in by_section.items():
        paragraphs.sort()
        for position, (paragraph, _, last, has_content) in enumerate(paragraphs):
            if not has_content or not marks.get((section, paragraph), (False, False))[0]:
                continue
            for follower, first, _, follower_has_content in paragraphs[position + 1:]:
                if marks.get((section, follower), (False, False))[1]:
                    break  # 일부러 나눈 자리
                if not follower_has_content:
                    continue  # 간격으로 둔 빈 문단
                if first > last:
                    same_page = first[0] == last[0]
                    findings.append(PageFitFinding(
                        "stranded_heading", "warning",
                        f"{last[0] + 1}쪽 끝에 제목만 남고, 뒤따르는 내용은 "
                        + (f"다음 단에서 시작합니다." if same_page else f"{first[0] + 1}쪽에서 시작합니다."),
                        hint="제목 문단에 '다음 문단과 함께'를 켜거나, 제목 앞에서 쪽을 나누거나, 앞의 분량을 조정하세요.",
                        page=last[0] + 1, section=section, paragraph=paragraph,
                        detail={"nextParagraph": follower, "nextPage": first[0] + 1,
                                "column": last[1], "nextColumn": first[1]},
                    ))
                break
    return findings


def _last_page(
    layout: Any, pages: dict[int, Any], page_count: int, tail_lines: int, tail_ratio: float,
) -> tuple[list[PageFitFinding], float | None, int | None]:
    """마지막 쪽의 (짜투리 발견, 채움 비율, 글 줄 수)."""

    last = page_count - 1
    page = pages.get(last)
    if page is None:
        return [], None, None
    body_top, body_height = page.body[1], page.body[3]
    anchors = {(table.section, table.paragraph) for table in layout.tables if table.rows and table.moved is not None}
    bottoms: list[int] = []
    text_lines = 0
    blank = True  # 빈 문단뿐인가
    blocks = 0  # 표·개체
    first: tuple[int, int] | None = None
    for placed in layout.paragraphs:
        for line in placed.lines:
            if line.position.page != last or line.hidden:
                continue
            if first is None:
                first = (placed.section, placed.paragraph)
            if (placed.section, placed.paragraph) in anchors:
                continue  # 표가 선 줄: 아래에서 표의 행으로 센다
            bottoms.append(line.top + line.height)
            text_lines += 1
            if line.text is None or line.text.strip():
                blank = False
    for table in layout.tables:
        if table.moved is None:
            continue
        rows = [row for row in table.rows if row.page == last and row.top is not None and row.height is not None]
        if rows:
            blocks += 1
            blank = False
            bottoms.extend(row.top + row.height for row in rows)
    for obj in layout.objects:
        if obj.page == last and obj.top is not None and obj.height is not None and obj.wrap not in _FLOATING_WRAPS:
            blocks += 1
            blank = False
            bottoms.append(obj.top + obj.height)

    fill = 0.0
    if bottoms and body_height > 0:
        fill = round(min(1.0, max(0.0, (max(bottoms) - body_top) / body_height)), 3)
    if page_count < 2:
        return [], fill, text_lines
    is_tail = blank or fill <= tail_ratio or (blocks == 0 and text_lines <= tail_lines)
    if not is_tail:
        return [], fill, text_lines
    where: dict[str, Any] = {} if first is None else {"section": first[0], "paragraph": first[1]}
    detail = {"lines": text_lines, "fillRatio": fill, "blank": blank}
    if blank:
        return [PageFitFinding(
            "orphan_tail", "warning",
            f"마지막 쪽({page_count}쪽)에 빈 문단만 넘어가 빈 쪽이 생깁니다.",
            hint="문서 끝의 빈 문단을 지우세요.", page=page_count, detail=detail, **where,
        )], fill, text_lines
    spill = _mm(max(bottoms) - body_top)
    what = f"글 {text_lines}줄" if blocks == 0 else f"본문 높이의 {fill:.0%}"
    return [PageFitFinding(
        "orphan_tail", "warning",
        f"마지막 쪽({page_count}쪽)에 {what}만 넘어갑니다.",
        hint=f"앞쪽에서 약 {spill} mm 분량(줄 간격·문단 간격·여백·표 행 높이)을 줄이면 {page_count - 1}쪽에 들어옵니다.",
        page=page_count, detail={**detail, "spillMm": spill}, **where,
    )], fill, text_lines


# ---------------------------------------------------------------------------
# 한/글 실측
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Measured:
    """한/글이 낸 PDF 에서 잰 것. 본문 자리를 모르면 마지막 쪽은 재지 못한다(``None``)."""

    pages: int
    fill: float | None = None
    lines: int | None = None
    blocks: int | None = None  # 마지막 쪽 본문의 그림·표
    spill: float | None = None  # 마지막 쪽 본문 위에서 내용 끝까지(HWPUNIT)


def _last_body(layout: Any) -> tuple[int, int, int, int] | None:
    """마지막 쪽의 본문 (x, y, 폭, 높이), HWPUNIT. 추정이 쪽을 내지 못했으면 ``None``."""

    if not layout.pages:
        return None
    x, y, width, height = layout.pages[-1].body
    return int(x), int(y), int(width), int(height)


def _backend_name(backend: Any) -> str:
    name = type(backend).__name__
    return {"WindowsComOracle": "windows", "MacHancomOracle": "mac"}.get(name, name)


def _measure_with_hancom(
    document: Any, oracle: Any, mode: OracleMode, body: tuple[int, int, int, int] | None,
) -> tuple[_Measured | None, OracleUse]:
    """*document* 를 한/글로 렌더해 잰다. 재지 못하면 ``(None, 까닭을 담은 OracleUse)``."""

    def unused(reason: str, backend: str | None = None) -> tuple[None, OracleUse]:
        return None, OracleUse(mode, False, backend, reason)

    try:
        import pymupdf  # noqa: F401
    except ImportError:
        return unused("pymupdf is not installed; install python-hwpx-automation[oracle]")
    injected = not isinstance(oracle, str)
    try:
        if injected:
            backend = oracle
        else:
            from .office.rendering import resolve_hancom_oracle

            backend = resolve_hancom_oracle()
        if not backend.available():
            return unused("no Hancom reachable")
    except Exception as error:  # noqa: BLE001 - a backend that cannot answer is not reachable
        return unused(f"no Hancom reachable ({type(error).__name__}: {error})")
    name = _backend_name(backend)
    with tempfile.TemporaryDirectory(prefix="hwpx-page-fit-") as folder:
        source = os.path.abspath(os.fspath(document))
        target = os.path.join(folder, "render.pdf")
        try:
            rendered = _render(backend, source, target, lock=not injected)
        except Exception as error:  # noqa: BLE001 - a backend failure is a result, not a traceback
            return unused(f"the render failed ({type(error).__name__}: {error})", name)
        if not rendered or not os.path.isfile(rendered):
            return unused("Hancom produced no PDF", name)
        try:
            measured = _measure_pdf(rendered, body)
        except Exception as error:  # noqa: BLE001 - pymupdf raises its own error types
            return unused(f"the rendered PDF could not be read ({type(error).__name__}: {error})", name)
    return measured, OracleUse(mode, True, name, None)


def _render(backend: Any, source: str, target: str, *, lock: bool) -> str | None:
    """한 대뿐인 한/글 데스크톱의 차례를 기다려 렌더한다(``render-pdf`` 와 같은 잠금)."""

    if not lock:
        return backend.render_pdf(source, target)
    from .office.rendering import hancom_desktop_lock

    with hancom_desktop_lock(wait=float(getattr(backend, "timeout", 300.0))):
        return backend.render_pdf(source, target)


def _measure_pdf(pdf_path: str, body: tuple[int, int, int, int] | None) -> _Measured:
    """한/글이 낸 PDF 의 쪽 수와, *body* (HWPUNIT)를 알면 마지막 쪽 본문이 얼마나 찼는지.

    본문 안의 것만 센다: 글 줄과 그림은 세로 가운데가 본문 안에 있는 것, 그림 요소(선·도형)는
    위아래가 본문 안에 드는 것이고, 셋 다 좌우로 본문 사각형과 조금이라도 겹쳐야 한다. 그래서
    머리말·꼬리말, 본문 밖으로 나간 쪽 테두리, 좌우 여백에만 놓인 장식·글은 빠지고, 본문 경계 바로
    안쪽의 가는 선이나 글자 하나는 센다(본문보다 넓어 여백으로 삐져나온 표도 겹치니 센다).
    PDF 의 1pt 는 100 HWPUNIT 이다.
    """

    import pymupdf

    with pymupdf.open(pdf_path) as document:
        pages = len(document)
        if pages < 1:
            raise ValueError("the PDF has no pages")
        if body is None or body[3] <= 0:
            return _Measured(pages)
        page = document[pages - 1]
        top, bottom = body[1] / 100, (body[1] + body[3]) / 100
        left, right = body[0] / 100, (body[0] + body[2]) / 100

        def across(x0: float, x1: float) -> bool:
            """좌우로 본문 사각형과 겹치는가 (여백에만 놓인 것은 아니다)."""

            if x1 - x0 <= _PDF_NOISE:  # 세로선: 본문 사각형 안이나 그 경계 위에 있으면 센다
                return left - _PDF_NOISE <= x0 and x1 <= right + _PDF_NOISE
            return x1 > left + _PDF_NOISE and x0 < right - _PDF_NOISE

        def centred(y0: float, y1: float) -> bool:
            return top - _PDF_TOLERANCE <= (y0 + y1) / 2 <= bottom + _PDF_TOLERANCE

        bottoms: list[float] = []
        rows: set[int] = set()
        blocks = 0
        for block in page.get_text("dict").get("blocks", ()):
            if block.get("type") == 1:  # 그림
                x0, y0, x1, y1 = block["bbox"]
                if centred(y0, y1) and across(x0, x1):
                    blocks += 1
                    bottoms.append(y1)
                continue
            for line in block.get("lines", ()):
                x0, y0, x1, y1 = line["bbox"]
                text = "".join(span.get("text", "") for span in line.get("spans", ()))
                if not text.strip() or not centred(y0, y1) or not across(x0, x1):
                    continue
                rows.add(round((y0 + y1) / 2 / _PDF_TOLERANCE))  # 한 줄의 조각들(셀, 탭)은 한 줄로
                bottoms.append(y1)
        for drawing in page.get_drawings():
            rect = drawing.get("rect")
            if rect is None or rect.y0 < top - _PDF_TOLERANCE or rect.y1 > bottom + _PDF_TOLERANCE:
                continue
            if not across(rect.x0, rect.x1):
                continue
            bottoms.append(rect.y1)
            if rect.y1 - rect.y0 >= _PDF_BLOCK_HEIGHT:
                blocks += 1
    if not bottoms:
        return _Measured(pages, 0.0, 0, 0, 0.0)
    spill = max(0.0, min(max(bottoms), bottom) - top)
    return _Measured(pages, round(min(1.0, spill / (bottom - top)), 3), len(rows), blocks, spill * 100)


def _measured_tail(measured: _Measured, limits: _Limits) -> list[PageFitFinding]:
    """한/글이 조판한 마지막 쪽의 짜투리."""

    if measured.pages < 2 or measured.fill is None or measured.lines is None:
        return []
    blank = not measured.spill  # 본문에 아무것도 없다 (빈 표 행의 테두리만 넘어간 쪽은 빈 쪽이 아니다)
    is_tail = blank or measured.fill <= limits.tail_ratio or (not measured.blocks and measured.lines <= limits.tail_lines)
    if not is_tail:
        return []
    detail: dict[str, Any] = {"lines": measured.lines, "fillRatio": measured.fill, "blank": blank}
    if blank:
        return [PageFitFinding(
            "orphan_tail", "warning", f"마지막 쪽({measured.pages}쪽)이 빈 쪽입니다.",
            hint="문서 끝의 빈 문단이나 쪽 나눔을 지우세요.", page=measured.pages, detail=detail,
            basis="hancom_oracle",
        )]
    spill = _mm(measured.spill or 0)
    lines_only = measured.lines > 0 and not measured.blocks
    what = f"글 {measured.lines}줄" if lines_only else f"본문 높이의 {measured.fill:.0%}"
    return [PageFitFinding(
        "orphan_tail", "warning", f"마지막 쪽({measured.pages}쪽)에 {what}만 넘어갑니다.",
        hint=f"앞쪽에서 약 {spill} mm 분량(줄 간격·문단 간격·여백·표 행 높이)을 줄이면 {measured.pages - 1}쪽에 들어옵니다.",
        page=measured.pages, detail={**detail, "spillMm": spill}, basis="hancom_oracle",
    )]


def _measured_report(
    estimated: PageFitReport, layout: Any, measured: _Measured, use: OracleUse, limits: _Limits,
) -> PageFitReport:
    """쪽 수와 마지막 쪽은 한/글이 잰 값으로, 표·개체 경계는 추정에서."""

    agrees = estimated.page_count == measured.pages
    findings = _page_count_findings(
        layout if agrees else None, measured.pages, limits.max_pages, limits.expected_pages, "hancom_oracle",
    )
    findings.extend(finding for finding in estimated.findings if finding.code.startswith(("table_", "object_")))
    findings.extend(_measured_tail(measured, limits))
    findings.extend(_nearly_full(measured.fill, measured.pages, limits, "hancom_oracle"))
    approximate = list(estimated.approximate)
    if estimated.page_count is None:
        approximate.extend(f"layout estimate: {reason}" for reason in estimated.unverified)
        approximate.append("tables and objects were not checked: the layout estimate does not follow the document")
    elif not agrees:
        approximate.append(
            f"the layout estimate gives {estimated.page_count} page(s) where Hancom gives {measured.pages}: "
            "table and object findings come from the estimate and may name other pages"
        )
    if measured.fill is None:
        approximate.append("the last page was not measured: the layout estimate gives no page body to measure in")
    return PageFitReport(
        _status_of(findings), measured.pages, limits.max_pages, limits.expected_pages, measured.fill,
        measured.lines, tuple(findings), (), _capped(approximate), "hancom_oracle", estimated.page_count, use,
    )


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


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1: {text!r}")
    return value


def build_parser(prog: str | None = None) -> argparse.ArgumentParser:
    parser = _Parser(
        prog=f"{prog} check-page-fit" if prog else "python -m hwpx_automation.page_fit",
        description=(
            "Check that an HWPX document fits its pages: page count against a limit, a short tail on the "
            "last page, tables and objects cut at a page end or wider than the body. Without --oracle the "
            "verdict is the layout estimate (no Hancom); with it the page count and the last page are "
            "measured in Hancom. Exit codes: 0 fit, 1 not fit, 2 usage or input error, 3 unverified (the "
            "estimate does not follow the document, or --oracle required and no Hancom measured it)."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx to check")
    parser.add_argument("--max-pages", type=_positive_int, metavar="N", help="at most N pages")
    parser.add_argument("--expected-pages", type=_positive_int, metavar="N", help="exactly N pages")
    parser.add_argument("--tail-lines", type=int, default=3, metavar="N",
                        help="a last page holding at most N lines of text is a tail (default: 3)")
    parser.add_argument("--tail-ratio", type=float, default=0.1, metavar="R",
                        help="a last page filled to at most R of its body is a tail (default: 0.1)")
    parser.add_argument(
        "--oracle", choices=("off", "auto", "required"), default="off",
        help=(
            "off (default): the estimate only. auto: measure the page count and the last page in a reachable "
            "Hancom, else keep the estimate. required: unverified unless Hancom measured it"
        ),
    )
    parser.add_argument("--json", action="store_true", help="print one JSON result line")
    return parser


_STATUS_TEXT = {
    "fit": "맞음",
    "overflow": "쪽 수 초과",
    "clipped": "표·개체가 쪽이나 본문 폭을 넘음",
    "split_risk": "표가 쪽 경계에서 어색하게 나뉨",
    "orphan_tail": "마지막 쪽에 짜투리",
    "underflow": "쪽 수 모자람",
    "unverified": "확인 못 함",
}


def _human(report: PageFitReport) -> str:
    measured = report.basis == "hancom_oracle"
    basis = f"한/글 실측, {report.oracle.backend}" if measured else "추정 기준"
    counted = "한/글 쪽 수" if measured else "추정 쪽 수"
    lines = [f"쪽 맞춤: {_STATUS_TEXT[report.status]} ({report.status}, {basis})"]
    if report.page_count is not None:
        limit = report.expected_pages if report.expected_pages is not None else report.max_pages
        target = "" if limit is None else f" / 목표 {limit}쪽"
        differs = measured and report.estimated_page_count not in (None, report.page_count)
        estimate = f" (추정은 {report.estimated_page_count}쪽)" if differs else ""
        lines.append(f"  {counted}: {report.page_count}쪽{target}{estimate}")
    if report.last_page_fill_ratio is not None:
        lines.append(f"  마지막 쪽 채움: {report.last_page_fill_ratio:.0%} (글 {report.last_page_lines}줄)")
    for finding in report.findings:
        page = "" if finding.page is None else f" {finding.page}쪽"
        source = " (추정)" if measured and finding.basis == "layout_estimate" else ""
        lines.append(f"  [{finding.severity}] {finding.code}{page}{source}: {finding.message}")
        if finding.hint:
            lines.append(f"      -> {finding.hint}")
    for reason in report.unverified:
        lines.append(f"  unverified: {reason}")
    for reason in report.approximate:
        lines.append(f"  approximate: {reason}")
    if report.oracle.mode != "off" and not report.oracle.used:
        lines.append(f"  한/글 실측 안 함: {report.oracle.reason}")
    lines.append(f"  주의: {PAGE_FIT_ORACLE_SCOPE if measured else PAGE_FIT_IS_ESTIMATE}")
    return "\n".join(lines) + "\n"


def main(
    argv: Sequence[str] | None = None,
    *,
    prog: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """``check-page-fit`` 을 돌리고 종료 코드를 돌려준다."""

    out = stdout or sys.stdout
    err = stderr or sys.stderr
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["check-page-fit"]:
        arguments = arguments[1:]
    as_json = "--json" in arguments

    def fail(code: str, message: str, human: str) -> int:
        if as_json:
            out.write(json.dumps({"schemaVersion": PAGE_FIT_SCHEMA_VERSION, "ok": False, "status": "error",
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
        return fail("input_not_found", message, f"check-page-fit: {message}\n")
    try:
        report = check_page_fit(
            source, max_pages=args.max_pages, expected_pages=args.expected_pages,
            tail_lines=args.tail_lines, tail_ratio=args.tail_ratio, oracle=args.oracle,
        )
    except ValueError as error:
        return fail("usage", str(error), f"check-page-fit: {error}\n")
    except Exception as error:  # 열 수 없는 파일: HWPX 가 아니거나 깨졌다
        message = f"cannot read {source} as HWPX: {error}"
        return fail("input_unreadable", message, f"check-page-fit: {message}\n")
    if as_json:
        out.write(json.dumps(report.to_dict(), ensure_ascii=False) + "\n")
    else:
        out.write(_human(report))
    if report.status == "unverified":
        return EXIT_UNVERIFIED
    return EXIT_FIT if report.ok else EXIT_NOT_FIT


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
