# SPDX-License-Identifier: Apache-2.0
"""쪽 맞춤(page-fit) 점검: 한/글 없이, 조판 추정으로.

만든 문서가 의도한 쪽 수 안에 들어오는지, 마지막 쪽에 짜투리만 넘어갔는지, 표·개체가
쪽 경계에서 잘리거나 본문 폭을 넘는지를 :func:`hwpx.experimental.estimate_layout` 의 추정
위에서 판정한다. 판정은 한/글의 조판이 아니라 **추정**이다(``basis == "layout_estimate"``):
추정이 문서를 따라가지 못하면 통과가 아니라 ``unverified`` 를, 일부만 근사했으면
``approximate`` 사유를 돌려준다. 확정은 실제 한/글 렌더(``hwpx render-pdf``)로 한다.

    from hwpx_automation.page_fit import check_page_fit

    report = check_page_fit("out.hwpx", max_pages=2)
    report.status      # "fit" | "overflow" | "clipped" | "split_risk" | "orphan_tail" | "underflow" | "unverified"
    report.to_dict()   # 구조화된 JSON

명령줄: ``hwpx check-page-fit out.hwpx --max-pages 2 --json``.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Literal, Sequence, TextIO

__all__ = [
    "PAGE_FIT_IS_ESTIMATE",
    "PAGE_FIT_SCHEMA_VERSION",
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

PageFitStatus = Literal["fit", "overflow", "clipped", "split_risk", "orphan_tail", "underflow", "unverified"]
FindingSeverity = Literal["error", "warning", "info"]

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

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "severity": self.severity, "message": self.message}
        for key in ("hint", "page", "section", "paragraph", "table", "row", "object"):
            value = getattr(self, key)
            if value is not None:
                payload[key] = value
        if self.detail:
            payload["detail"] = dict(self.detail)
        return payload


@dataclass(frozen=True)
class PageFitReport:
    """:func:`check_page_fit` 의 결과.

    ``status == "fit"`` 은 추정으로 본 문제가 없다는 뜻이지 한/글이 그렇게 조판한다는 확인이 아니다
    (*basis*). *unverified* 가 비어 있지 않으면 추정이 문서를 따라가지 못한 것이고 쪽 수도 없다.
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
    basis: Literal["layout_estimate"] = "layout_estimate"

    @property
    def ok(self) -> bool:
        return self.status == "fit"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": PAGE_FIT_SCHEMA_VERSION,
            "ok": self.ok,
            "status": self.status,
            "basis": self.basis,
            "pageCount": self.page_count,
            "pageCountAuthority": "estimate",
            "maxPages": self.max_pages,
            "expectedPages": self.expected_pages,
            "lastPageFillRatio": self.last_page_fill_ratio,
            "lastPageLines": self.last_page_lines,
            "findings": [finding.to_dict() for finding in self.findings],
            "unverified": list(self.unverified),
            "approximate": list(self.approximate),
            "warnings": [PAGE_FIT_IS_ESTIMATE],
        }


def check_page_fit(
    document: Any,
    *,
    max_pages: int | None = None,
    expected_pages: int | None = None,
    tail_lines: int = 3,
    tail_ratio: float = 0.1,
) -> PageFitReport:
    """*document* (경로, 바이트 또는 ``HwpxDocument``)의 쪽 맞춤을 조판 추정으로 점검한다.

    *max_pages* 를 넘으면 ``overflow``; *expected_pages* 는 정확히 그 쪽 수여야 한다(넘으면
    ``overflow``, 모자라면 ``underflow``). 둘 다 없으면 쪽 수는 보고만 한다. 여러 쪽 문서의 마지막
    쪽에 글이 *tail_lines* 줄 이하만 있거나 본문 높이의 *tail_ratio* 이하만 차 있으면
    ``orphan_tail`` 이다. 표·개체는 쪽 아래나 단 폭을 넘으면 ``clipped``, 행이 중간에서 잘리거나 한
    행만 떨어져 남으면 ``split_risk`` 다(긴 표가 행 사이에서 넘어가는 것은 문제로 보지 않는다).
    """

    for name, value in (("max_pages", max_pages), ("expected_pages", expected_pages)):
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise ValueError(f"{name} must be a positive integer")
    if isinstance(tail_lines, bool) or not isinstance(tail_lines, int) or tail_lines < 0:
        raise ValueError("tail_lines must be a non-negative integer")
    if not 0 <= tail_ratio < 1:
        raise ValueError("tail_ratio must be at least 0 and less than 1")

    from hwpx.experimental import estimate_layout

    layout = estimate_layout(document)
    estimate = layout.estimate
    if estimate.pages is None or not layout.pages:
        reasons = tuple(estimate.unsupported) or ("the layout estimate gave no pages",)
        return PageFitReport("unverified", None, max_pages, expected_pages, unverified=reasons)

    page_count = int(estimate.pages)
    findings: list[PageFitFinding] = []
    approximate: list[str] = list(getattr(estimate, "warnings", ()) or ())
    pages = {page.page: page for page in layout.pages}

    findings.extend(_page_count_findings(layout, page_count, max_pages, expected_pages))
    for table in layout.tables:
        findings.extend(_table_findings(table, pages, approximate))
    for placed in layout.objects:
        findings.extend(_object_findings(placed, pages, approximate))
    tail, fill, lines = _last_page(layout, pages, page_count, tail_lines, tail_ratio)
    findings.extend(tail)
    limit = expected_pages if expected_pages is not None else max_pages
    if fill is not None and fill >= _NEARLY_FULL and limit == page_count:
        findings.append(PageFitFinding(
            "last_page_nearly_full", "info",
            f"마지막 쪽이 {fill:.0%} 차 있습니다. 한/글의 조판이 추정보다 조금만 길어도 {page_count + 1}쪽이 됩니다.",
            hint="쪽 수가 중요하면 한/글 렌더로 확인하세요.",
            page=page_count, detail={"fillRatio": fill},
        ))

    statuses = {_STATUS_OF_CODE[finding.code] for finding in findings if finding.code in _STATUS_OF_CODE}
    status: PageFitStatus = next((name for name in _STATUS_ORDER if name in statuses), "fit")
    if len(approximate) > _MAX_APPROXIMATE_REASONS:
        rest = len(approximate) - _MAX_APPROXIMATE_REASONS
        approximate = [*approximate[:_MAX_APPROXIMATE_REASONS], f"... and {rest} more"]
    return PageFitReport(status, page_count, max_pages, expected_pages, fill, lines,
                         tuple(findings), (), tuple(approximate))


def _mm(hwpunit: float) -> float:
    return round(hwpunit / _HWPUNIT_PER_MM, 1)


def _body_bottom(page: Any) -> int:
    return page.body[1] + page.body[3]


def _page_count_findings(
    layout: Any, page_count: int, max_pages: int | None, expected_pages: int | None,
) -> list[PageFitFinding]:
    findings: list[PageFitFinding] = []
    limits = [limit for limit in (max_pages, expected_pages) if limit is not None]
    limit = min(limits) if limits else None
    if limit is not None and page_count > limit:
        # 넘친 첫 쪽에서 시작하는 문단: 거기서부터가 줄여야 할 분량이다.
        first = next(
            ((placed.section, placed.paragraph) for placed in layout.paragraphs
             if any(line.position.page >= limit for line in placed.lines)),
            (None, None),
        )
        findings.append(PageFitFinding(
            "page_count_over", "error",
            f"추정 쪽 수가 {page_count}쪽으로, 목표 {limit}쪽을 {page_count - limit}쪽 넘습니다.",
            hint="넘친 쪽의 분량만큼 본문을 줄이거나 여백·줄 간격·글자 크기·표 행 높이를 줄이세요.",
            page=limit + 1, section=first[0], paragraph=first[1],
            detail={"pageCount": page_count, "limit": limit, "excessPages": page_count - limit},
        ))
    if expected_pages is not None and page_count < expected_pages:
        findings.append(PageFitFinding(
            "page_count_under", "warning",
            f"추정 쪽 수가 {page_count}쪽으로, 기대한 {expected_pages}쪽보다 {expected_pages - page_count}쪽 적습니다.",
            detail={"pageCount": page_count, "expected": expected_pages},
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
    where = {"section": table.section, "paragraph": table.paragraph, "table": table.table}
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


def _table_split_findings(table: Any, pages: dict[int, Any], where: dict[str, int]) -> list[PageFitFinding]:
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


def _table_bottom_findings(table: Any, pages: dict[int, Any], where: dict[str, int]) -> list[PageFitFinding]:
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


def _table_width_findings(table: Any, pages: dict[int, Any], where: dict[str, int]) -> list[PageFitFinding]:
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
    where = {"section": placed.section, "paragraph": placed.paragraph, "object": placed.object_index}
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
    where = {} if first is None else {"section": first[0], "paragraph": first[1]}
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
            "Check that an HWPX document fits its pages, from the layout estimate (no Hancom): page count "
            "against a limit, a short tail on the last page, tables and objects cut at a page end or wider "
            "than the body. The verdict is an estimate; confirm with `hwpx render-pdf`. Exit codes: 0 fit, "
            "1 not fit, 2 usage or input error, 3 unverified (the estimate does not follow the document)."
        ),
    )
    parser.add_argument("input", metavar="FILE", help="the .hwpx to check")
    parser.add_argument("--max-pages", type=_positive_int, metavar="N", help="at most N pages")
    parser.add_argument("--expected-pages", type=_positive_int, metavar="N", help="exactly N pages")
    parser.add_argument("--tail-lines", type=int, default=3, metavar="N",
                        help="a last page holding at most N lines of text is a tail (default: 3)")
    parser.add_argument("--tail-ratio", type=float, default=0.1, metavar="R",
                        help="a last page filled to at most R of its body is a tail (default: 0.1)")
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
    lines = [f"쪽 맞춤: {_STATUS_TEXT[report.status]} ({report.status}, 추정 기준)"]
    if report.page_count is not None:
        limit = report.expected_pages if report.expected_pages is not None else report.max_pages
        target = "" if limit is None else f" / 목표 {limit}쪽"
        lines.append(f"  추정 쪽 수: {report.page_count}쪽{target}")
    if report.last_page_fill_ratio is not None:
        lines.append(f"  마지막 쪽 채움: {report.last_page_fill_ratio:.0%} (글 {report.last_page_lines}줄)")
    for finding in report.findings:
        page = "" if finding.page is None else f" {finding.page}쪽"
        lines.append(f"  [{finding.severity}] {finding.code}{page}: {finding.message}")
        if finding.hint:
            lines.append(f"      -> {finding.hint}")
    for reason in report.unverified:
        lines.append(f"  unverified: {reason}")
    for reason in report.approximate:
        lines.append(f"  approximate: {reason}")
    lines.append(f"  주의: {PAGE_FIT_IS_ESTIMATE}")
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
            tail_lines=args.tail_lines, tail_ratio=args.tail_ratio,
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
