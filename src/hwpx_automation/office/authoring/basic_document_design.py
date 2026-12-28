# SPDX-License-Identifier: Apache-2.0
"""기본 양식의 디자인형: 홍보와 발표에 쓰는 편집 디자인 모양.

넓은 여백, 큰 숫자, 왼쪽 이름 단, 가는 가로줄, 강조색 하나로 만든다. 글자, 표, 도형이 모두 한/글에서
고칠 수 있는 개체다. 길이는 mm, 글자는 pt 이다.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Mapping, Sequence

from hwpx.document import HwpxDocument

from .basic_document_content import (
    Application, Consent, Cost, EventNotice, FormField, Metric, Minutes, OnePageBrief, OperatingPlan, Option, Photo,
    ResultReport, Schedule, Spending, Survey, Table, Task, Topic, as_date, cell_text, field_rows, money_unit, one_line,
    right_columns, show_date, weekday,
)
from .basic_document_public import EMPTY, MM_PER_PT, column_widths, estimate_units, keep_rows_whole, put_photo
from .designed_report import KEEP_WHOLE_MM, _mm, _Report
from .report_design import DesignOptions, Palette, answer_shares, estimate_lines

FONT = "맑은 고딕"  # 한/글이 깔린 윈도우에 늘 있다. 다른 환경에서는 대신 쓰는 글꼴로 보인다.
INK, SUB, HAIR, PALE, WHITE = "#14171C", "#667080", "#D5D9DF", "#F4F5F7", "#FFFFFF"
SIDE, MAIN, WIDTH = 40.0, 130.0, 170.0
PAPER = 211.0  # 종이 오른쪽 끝에 흰 줄이 남지 않게 1mm 넘긴다
RULE, THIN = (0.4, INK), (0.12, HAIR)
Edge = tuple[float, str]


@dataclass(frozen=True, slots=True)
class Accent:
    main: str  # 강조색. 흰 바탕에서도, 흰 글자를 얹어도 읽힌다
    tint: str  # 옅은 바탕
    pale: str  # 옅은 막대
    second: str  # 표지의 큰 원
    spark: str  # 표지의 작은 원, 안내문의 큰 원
    soft: str  # 강조색 위의 덜 중요한 글
    glow: str  # 검은 바탕 위의 강조 글
    cover: str  # 안내문의 넓은 색 면


ACCENTS = {
    "blue": Accent("#1F45FF", "#EEF1FF", "#A9B8FF", "#4666FF", "#D8FF45", "#C9D3FF", "#9DB0FF", "#1F45FF"),
    "green": Accent("#00785A", "#E8F4EF", "#BFDCD1", "#1C8F71", "#FFD84D", "#BFE3D6", "#6FD0B2", "#00785A"),
    "orange": Accent("#D63A12", "#FFF1EA", "#FFC2AE", "#E8623D", "#FFC53D", "#FFE0D5", "#FF9A7A", "#FF4F1F"),
    "violet": Accent("#5B34E6", "#F1EDFF", "#CFC3FA", "#7A57F0", "#FFC53D", "#D9CEFF", "#B9A6FF", "#5B34E6"),
    "ink": Accent("#2B3440", "#F1F3F5", "#C3CAD2", "#46515E", "#E3E7EB", "#D5DAE0", "#C3CAD2", "#2B3440"),
}


@dataclass(frozen=True, slots=True)
class Line:
    """칸 안의 한 문단."""

    text: str
    size: float = 10.0
    color: str = INK
    bold: bool = False
    lead: float | None = None
    before: float = 0.0

    @property
    def points(self) -> float:
        # 읽는 글은 실제 공공 문서에 가깝게 한 단계 키운다.
        return self.size + 1 if 1 < self.size <= 11 else self.size

    @property
    def leading(self) -> float:
        base = self.lead or self.size * 1.5
        return base + 1.5 if self.points != self.size else base

    def height(self, width: float) -> float:
        # 자간을 조인 만큼 어림보다 많이 들어간다.
        return (estimate_lines(self.text, width * 1.1, self.points) * self.leading + self.before) * MM_PER_PT


def need(lines: Sequence[Line], width: float, pad: tuple[float, float, float, float] = EMPTY) -> float:
    return sum(line.height(width - pad[0] - pad[1]) for line in lines) + pad[2] + pad[3]


def fit(text: str, width: float, sizes: Sequence[float], *, lines: int = 1) -> float:
    """*text* 가 *lines* 줄 안에 들어가는 가장 큰 글자 크기."""
    if lines > 1 and "\n" not in text:  # 조금 줄여 한 줄이 되면 끝 낱말만 떨어지지 않는다
        size = fit(text, width, [size for size in sizes if size >= sizes[0] * 0.8])
        if _wrapped(text, width / (size * MM_PER_PT)) == 1:
            return size
    for size in sizes:
        room = width / (size * MM_PER_PT)
        if sum(_wrapped(part, room) for part in text.split("\n")) <= lines:
            return size
    return sizes[-1]


def _wrapped(text: str, room: float) -> int:
    """낱말 단위로 줄을 바꿀 때의 줄 수. *room* 은 글자 크기를 1로 본 줄 너비."""
    count, used = 1, 0.0
    for word in text.split(" "):
        size = estimate_units(word)
        if used and used + 0.3 + size > room:
            count, used = count + 1, 0.0
        used += size + (0.3 if used else 0)
        count += max(0, math.ceil(size / room) - 1)
    return count


class DesignDocument(_Report):
    LOOK = "design"

    def __init__(self, title: str, content: Mapping[str, Any], color: str, *, bottom: float = 10,
                 numbered: bool = True):
        super().__init__({"title": one_line(title), "content": dict(content), "look": self.LOOK, "color": color},
                         DesignOptions())
        self.accent = ACCENTS[color]
        main, tint = self.accent.main, self.accent.tint
        self.colors = Palette(INK, main, INK, SUB, HAIR, tint, (main, self.accent.pale, tint))
        self.doc.page.setup(paper_size="A4", margin_left_mm=20, margin_right_mm=20, margin_top_mm=18,
                            margin_bottom_mm=bottom, header_margin_mm=0, footer_margin_mm=8 if numbered else 0)
        self.sections = 0
        self.numbered = numbered

    def grid(self, widths: Sequence[float], heights: Sequence[float], **options: Any) -> Any:
        return keep_rows_whole(super().grid(widths, heights, **options), heights)

    def char(self, *, size: float = 10.0, role: str = "body", color: str | None = None, bold: bool = False) -> str:
        # 큰 글자일수록 자간을 조인다.
        track = -8 if size >= 24 else -6 if size >= 14 else -4
        key = (size, color or INK, bold, track)
        if key not in self._char_cache:
            self._char_cache[key] = self.doc.styles.ensure_run(
                font=FONT, size=size, color=color or INK, bold=bold, letter_spacing=track)
        return str(self._char_cache[key])

    def para(self, **options: Any) -> str:
        return str(super().para(**{**options, "words": True}))

    # --- 칸과 색 면 ---
    def put(self, cell: Any, lines: Sequence[Line] = (), *, fill: str | None = None, top: Edge | None = None,
            bottom: Edge | None = None, left: Edge | None = None, right: Edge | None = None, pad: tuple[float, float, float, float] = EMPTY,
            v: str = "TOP", align: str = "LEFT", seal: bool = True) -> Any:
        """칸 하나를 채운다. 선은 준 쪽에만 긋는다."""
        for paragraph in tuple(cell.paragraphs)[1:]:
            paragraph.remove()
        # 색 칸끼리 맞닿은 곳에 흰 실금이 비치지 않게 같은 색 선을 두른다.
        own = (0.3, fill) if seal and fill and fill != WHITE else None
        edges = {"left": left or own, "right": right or own, "top": top or own, "bottom": bottom or own}
        cell.border_fill_id_ref = self.doc.styles.ensure_border_fill(
            sides={side: {"type": "SOLID", "width_mm": edge[0], "color": edge[1]} if edge else None
                   for side, edge in edges.items()}, fill_color=fill)
        cell.set_margins(left=_mm(pad[0]), right=_mm(pad[1]), top=_mm(pad[2]), bottom=_mm(pad[3]))
        for index, line in enumerate(lines or [Line("", 1)]):
            self.text(line.text, parent=cell, first=index == 0, size=line.points, color=line.color, bold=line.bold,
                      leading=line.leading, before=line.before, align=align)
        cell.vertical_alignment = v
        return cell

    def unit(self, cell: Any, index: int, unit: str, size: float, color: str = INK) -> None:
        """큰 숫자 뒤에 작은 단위를 붙인다."""
        if unit:
            gap = "" if unit in {"%", "점"} else " "
            cell.paragraphs[index].add_run(gap + unit, char_pr_id_ref=self.char(size=size, bold=True, color=color))

    def bleed(self, x: float, y: float, width: float, height: float, color: str, host: Any, *, round_: bool = False) -> None:
        """종이 끝까지 닿는 색 면. 글 뒤에 놓는다."""
        make = self.doc.shapes.add_ellipse if round_ else self.doc.shapes.add_rectangle
        shape = make(width=_mm(width), height=_mm(height), paragraph=host, line_color=color, line_width_mm=0.12,
                     fill_color=color, treat_as_char=False)
        shape.set_position(text_wrap="BEHIND_TEXT", horizontal_relative_to="PAPER", vertical_relative_to="PAPER",
                           horizontal_alignment="LEFT", vertical_alignment="TOP", horizontal_offset=_mm(x),
                           vertical_offset=_mm(y), flow_with_text=False, allow_overlap=True)
        shape.numbering_type = "NONE"

    def blanks(self, table: Any, cells: Sequence[tuple[int, int]]) -> None:
        for row, column in cells:
            self.put(table.cell(row, column))

    # --- 이름 단이 있는 표 ---
    def side(self, title: str, note: str = "", number: str = "") -> list[Line]:
        if not number:
            self.sections += 1
            number = f"{self.sections:02d}"
        lines = [Line(number, 9, self.accent.main, True, 13), Line(title, 12.5, INK, True, 18, 1)]
        return lines + ([Line(note, 8.5, SUB, False, 13, 3)] if note else [])

    def section(self, title: str, widths: Sequence[float], rows: Sequence[Sequence[Any]], *,
                header: Sequence[str] = (), right: Sequence[int] = (), note: str = "", number: str = "",
                size: float = 9.8, least: float = 9.2, total: bool = False, gap: float = 7) -> None:
        """왼쪽 이름 단과 오른쪽 표. 세로줄은 없고 가로줄만 쓴다. 칸은 글이거나 ``Line`` 의 목록이다."""
        side = self.side(title, note, number)
        drawn = [self._cells(row, size, total and index == len(rows) - 1) for index, row in enumerate(rows)]
        heights = self._heights(drawn, widths, least)
        if sum(heights) > KEEP_WHOLE_MM:
            self._long_section(side, widths, drawn, header, right, least, total, gap)
            return
        if header:
            drawn.insert(0, [[Line(text, 8.5, SUB)] for text in header])
            heights.insert(0, 7.5)
        heights[-1] += max(0.0, need(side, SIDE - 4) + 3 - sum(heights))
        table = self.grid([SIDE, *widths], heights)
        if len(heights) > 1:
            table.merge_cells(0, 0, len(heights) - 1, 0)
        self.put(table.cell(0, 0), side, top=RULE, pad=(0, 4, 2.2, 0))
        self._fill(table, drawn, right, total, 1)
        self.space(gap)

    def _long_section(self, side: Sequence[Line], widths: Sequence[float], drawn: list[list[list[Line]]],
                      header: Sequence[str], right: Sequence[int], least: float, total: bool, gap: float) -> None:
        """쪽을 넘을 만큼 긴 표. 이름을 표 위로 올리고 너비를 다 쓰며, 쪽마다 머리행을 되풀이한다."""
        for line in side:
            self.text(line.text, size=line.points, color=line.color, bold=line.bold, leading=line.leading,
                      before=line.before, keep=True)
        self.text("", size=1, leading=5, keep=True)
        wide = [width * WIDTH / MAIN for width in widths]
        heights = self._heights(drawn, wide, least)
        if header:
            drawn = [[[Line(text, 8.5, SUB)] for text in header], *drawn]
            heights.insert(0, 7.5)
        table = self.grid(wide, heights, repeat=bool(header), flow=True)
        self._fill(table, drawn, right, total, 0)
        self.space(gap)

    @staticmethod
    def _heights(drawn: Sequence[Sequence[Sequence[Line]]], widths: Sequence[float], least: float) -> list[float]:
        return [max(least, max(need(cell, widths[c] - 4) for c, cell in enumerate(row)) + 2.6) for row in drawn]

    def _fill(self, table: Any, drawn: Sequence[Sequence[Sequence[Line]]], right: Sequence[int], total: bool, first: int) -> None:
        for r, row in enumerate(drawn):
            strong = r == 0 or (total and r == len(drawn) - 1)
            for c, cell in enumerate(row):
                self.put(table.cell(r, c + first), cell, v="CENTER", align="RIGHT" if c in right else "LEFT",
                         top=RULE if strong else THIN, pad=(2 if c else 0, 2 if c < len(row) - 1 else 0, 1.2, 1.2))

    @staticmethod
    def _cells(row: Sequence[Any], size: float, last: bool) -> list[list[Line]]:
        return [value if isinstance(value, list) else [Line(value, size, INK, last or c == 0)]
                for c, value in enumerate(row)]

    def table_of(self, title: str, table: Table) -> None:
        rows = [[cell_text(value) for value in row] for row in [*table.rows, *([table.total] if table.total else [])]]
        self.section(title, column_widths([table.header, *rows], MAIN, 10.8), rows, header=table.header,
                     right=right_columns(table), total=bool(table.total))

    def money(self, items: Sequence[Cost]) -> None:
        spent = [item.spent for item in items if isinstance(item, Spending)]
        size, unit = money_unit([item.amount for item in items] + spent)
        rows = [[item.label, item.basis, f"{item.amount // size:,}"]
                + ([f"{item.spent // size:,}"] if isinstance(item, Spending) else []) for item in items]
        total = sum(item.amount for item in items)
        rows.append(["합계", "", f"{total // size:,}"] + ([f"{sum(spent) // size:,}"] if spent else []))
        wide = 22.0 if size > 1 else 27.0
        widths = [34, MAIN - 34 - 2 * wide, wide, wide] if spent else [34, 66, 30]
        self.section("예산", widths, rows, header=["항목", "산출 근거", "계획", "집행"] if spent else ["항목", "산출 근거", unit],
                     right=(2, 3), total=True, note=f"단위: {unit}" if spent else "")

    def tasks(self, title: str, tasks: Sequence[Task], *, number: str = "", boxes: bool = False) -> None:
        mark = "[  ]  " if boxes else ""
        self.section(title, [74, 27, 29], [[mark + task.task, task.owner, show_date(task.due)] for task in tasks],
                     right=(2,), number=number, least=10)

    def number_pages(self) -> None:
        foot = self.doc.page.set_page_number(target="footer", alignment="RIGHT", control=False)
        for paragraph in foot.paragraphs:
            paragraph.para_pr_id_ref = self.para(leading=11, align="RIGHT")
            for run in paragraph.runs:
                run.char_pr_id_ref = self.char(size=8.5, color=SUB)

    def finish(self) -> HwpxDocument:
        self._gap = 0.0
        if self.numbered:
            self.number_pages()
        return self.doc

    def masthead(self, kicker: str, title: str, right: Sequence[str], *, under: Line | None = None,
                 sizes: Sequence[float] = (32, 28, 24, 20), lines: int = 2) -> None:
        """흰 바탕의 제목. 위에 작은 갈래 이름, 오른쪽에 기관과 날짜."""
        size = fit(title, 120, sizes, lines=lines)
        left = [Line(kicker, 10, self.accent.main, True, 15), Line(title, size, INK, True, size * 1.32, 5)]
        left += [under] if under else []
        table = self.grid([120, 50], [need(left, 120) + 5])
        self.put(table.cell(0, 0), left)
        self.put(table.cell(0, 1), [Line(text, 9.5, INK if index == 0 else SUB, index == 0, 15)
                                    for index, text in enumerate(right)], align="RIGHT")


def _names(*names: str) -> list[str]:
    return [name for name in names if name]


def _prose(texts: Sequence[str], size: float = 10, lead: float = 16) -> list[Line]:
    return [Line(text, size, INK, False, lead, 3 if index else 0) for index, text in enumerate(texts)]


# --- 운영 계획서 -------------------------------------------------------------------------------
def _cover(page: DesignDocument, content: OperatingPlan) -> None:
    accent = page.accent
    size = fit(content.title, 118, (36, 32, 28, 24), lines=2)
    lines = [Line("운영 계획", 10, accent.soft, True, 15), Line(content.title, size, WHITE, True, size * 1.28, 16)]
    if content.tagline:
        lines.append(Line(content.tagline, 12.5, WHITE, False, 19, 12))
    height = max(84.0, need(lines, 120))
    table = page.grid([120, 50], [height])
    page.bleed(0, 0, PAPER, height + 26, accent.main, table.paragraph)
    page.bleed(126, 14, 96, 96, accent.second, table.paragraph, round_=True)
    page.bleed(112, 74, 30, 30, accent.spark, table.paragraph, round_=True)
    page.put(table.cell(0, 0), lines)
    page.put(table.cell(0, 1), [Line(text, 9.5, WHITE, index == 0, 15) for index, text in enumerate(
        _names(content.organization, content.department, content.date))], align="RIGHT")
    page.space(14)


def _figures(page: DesignDocument, metrics: Sequence[Metric]) -> None:
    """상자 없이 큰 숫자만 나란히."""
    width = WIDTH / len(metrics)
    size = min(fit(item.value, width - 8 - estimate_units(" " + item.unit) * 13 * MM_PER_PT, (34, 28, 22, 18)) for item in metrics)
    table = page.grid([width] * len(metrics), [25 + (5 if any(item.note for item in metrics) else 0)])
    for index, item in enumerate(metrics):
        lines = [Line(item.label, 9, SUB, False, 14), Line(item.value, size, INK, True, 42, 2)]
        cell = page.put(table.cell(0, index), lines + ([Line(item.note, 8.5, SUB, False, 13)] if item.note else []))
        page.unit(cell, 1, item.unit, 12)
    page.space(7)


def _gantt(page: DesignDocument, schedule: Schedule) -> None:
    count = len(schedule.rows)
    table = page.grid([SIDE, 34] + [8.0] * 12, [7.5] + [8.5] * max(count, 1))
    table.merge_cells(0, 0, count, 0)
    page.put(table.cell(0, 0), page.side("추진 일정", f"{schedule.year}년"), top=RULE, pad=(0, 4, 2.2, 0))
    page.put(table.cell(0, 1), [Line("월", 8.5, SUB)], top=RULE, v="CENTER")
    for month in range(1, 13):
        page.put(table.cell(0, month + 1), [Line(str(month), 8.5, SUB)], top=RULE, v="CENTER", align="CENTER")
    for index, row in enumerate(schedule.rows, 1):
        page.put(table.cell(index, 1), [Line(row.label, 9.5 if estimate_units(row.label) < 8.6 else 8, INK, True)], top=THIN, v="CENTER")
        if row.end > row.start:
            table.merge_cells(index, row.start + 1, index, row.end + 1)
        for month in range(1, 13):
            if month < row.start or month > row.end:
                page.put(table.cell(index, month + 1), top=THIN)
        page.put(table.cell(index, row.start + 1), top=(1, WHITE), bottom=(1, WHITE), seal=False,
                 fill=page.accent.pale if row.support else page.accent.main)
    page.space(8)


def _goals(page: DesignDocument, content: OperatingPlan) -> None:
    count = len(content.goals)
    columns = min(count, 2)
    width = (WIDTH - 4 * (columns - 1)) / columns
    for start in range(0, count, columns):
        goals = content.goals[start:start + columns]
        table = page.grid([width, 4, width] if columns == 2 else [width], [38])
        for index, goal in enumerate(goals):
            lines = [Line(f"성과 목표 {start + index + 1}  {goal.label}", 9.5, INK, True, 15),
                     Line(goal.value, fit(goal.value, width - 10, (34, 28, 22)), page.accent.main, True, 44)]
            page.put(table.cell(0, 2 * index), lines + ([Line(goal.note, 9.5, INK, False, 15, 2)] if goal.note else []),
                     fill=page.accent.tint, pad=(5, 4, 4, 3), v="CENTER")
        if columns == 2:
            page.blanks(table, [(0, 1)] + ([(0, 2)] if len(goals) == 1 else []))
        page.space(4)


def _operating_plan(content: OperatingPlan, color: str) -> HwpxDocument:
    page = DesignDocument(content.title, content.model_dump(), color)
    _cover(page, content)
    if content.metrics:
        _figures(page, content.metrics)
    why = [("요지", [content.summary] if content.summary else []),
           ("배경", content.background), ("목적", content.purpose), ("효과", content.effects)]
    rows = [[name, _prose(texts)] for name, texts in why if texts]
    if rows:
        page.section("왜 하는가", [18, 112], rows)
    if content.overview:
        page.section("운영 개요", [26, 104], [[pair.label, pair.text] for pair in content.overview])
    if content.roles:
        page.section("맡은 일", [34, 96], [[role.name, role.duty] for role in content.roles])
    if content.programs:
        page.table_of("세부 내용", content.programs)
    if content.schedule:
        _gantt(page, content.schedule)
    if content.budget:
        page.money(content.budget)
    if content.goals:
        _goals(page, content)
    return page.finish()


# --- 결과 보고서 -------------------------------------------------------------------------------
def _tile(page: DesignDocument, cell: Any, item: Metric, width: float, *, fill: str, ink: str, soft: str,
          sizes: Sequence[float], before: float) -> None:
    unit = min(16.0, sizes[0] / 1.8)
    size = fit(item.value, width - 10 - estimate_units(item.unit + " ") * unit * MM_PER_PT, sizes)
    lines = [Line(item.label, 9.5, soft, sizes[0] > 40, 14), Line(item.value, size, ink, True, size * 1.25, before)]
    page.put(cell, lines + ([Line(item.note, 9, soft, False, 14, 2)] if item.note else []), fill=fill, pad=(4.5, 2, 4, 2))
    page.unit(cell, 1, item.unit, size if item.unit == "%" else unit, ink)


def _tiles(page: DesignDocument, metrics: Sequence[Metric]) -> None:
    """첫 숫자는 크게, 나머지는 옆에 작게."""
    accent = page.accent
    looks = [{"fill": accent.main, "ink": WHITE, "soft": accent.soft}, {"fill": accent.tint, "ink": INK, "soft": SUB},
             {"fill": accent.tint, "ink": INK, "soft": SUB}, {"fill": INK, "ink": WHITE, "soft": "#A9B0BB"}]
    if len(metrics) == 1:
        _tile(page, page.grid([WIDTH], [46]).cell(0, 0), metrics[0], WIDTH, sizes=(56, 44), before=10, **looks[0])
        page.space(8)
        return
    table = page.grid([82, 4, 40, 4, 40], [31, 4, 31])
    table.merge_cells(0, 0, 2, 0)
    places = {2: [(0, 2, 2, 4)], 3: [(0, 2, 0, 4), (2, 2, 2, 4)], 4: [(0, 2, 0, 2), (0, 4, 0, 4), (2, 2, 2, 4)]}[len(metrics)]
    page.blanks(table, [(row, column) for row in range(3) for column in range(1, 5)])
    _tile(page, table.cell(0, 0), metrics[0], 82, sizes=(56, 46, 36, 28), before=22, **looks[0])
    for index, (item, place) in enumerate(zip(metrics[1:], places), 1):
        if place[:2] != place[2:]:
            table.merge_cells(*place)
        last = index == len(metrics) - 1
        _tile(page, table.cell(*place[:2]), item, 40 if place[1] == place[3] else 84,
              sizes=(25, 20, 16), before=8, **looks[3 if last else index])
    page.space(8)


def _achievements(page: DesignDocument, content: ResultReport) -> None:
    goals = content.achievements
    assert goals is not None
    table = page.grid([SIDE, 24, 76, 30], [12.0] * max(len(goals.items), 2))
    rows = max(len(goals.items), 2)
    table.merge_cells(0, 0, rows - 1, 0)
    missed = any(item.actual < item.target for item in goals.items)
    note = "진한 막대는 실적, 옅은 막대는 목표" + (". 검은 막대는 목표 미달" if missed else "")
    page.put(table.cell(0, 0), page.side(goals.title, note), top=RULE, pad=(0, 4, 2.2, 0))
    most = max(max(item.target, item.actual) for item in goals.items)
    for index, item in enumerate(goals.items):
        line = THIN if index else RULE
        page.put(table.cell(index, 1), [Line(item.label, 10, INK, True)], top=line, v="CENTER")
        cell = page.put(table.cell(index, 2), top=line, v="CENTER")
        color = page.accent.main if item.actual >= item.target else INK
        host = page.text("", parent=cell, first=True, size=1, host=True)
        if item.actual:
            page.bar(host, 72 * item.actual / most, color, height=4.2)
        page.bar(page.text("", parent=cell, size=1, host=True), 72 * item.target / most, page.accent.pale, height=2)
        page.put(table.cell(index, 3), [Line(f"{item.actual:,}{goals.unit}", 13, INK, True, 18),
                                        Line(f"목표 {item.target:,}{goals.unit}", 8.5, SUB, False, 12)],
                 top=line, v="CENTER", align="RIGHT")
    if len(goals.items) == 1:
        page.blanks(table, [(1, 1), (1, 2), (1, 3)])
    page.space(8)


def _survey(page: DesignDocument, survey: Survey) -> None:
    rows = max(len(survey.items), 1)
    table = page.grid([SIDE, MAIN], [23.0 + 5 * (_scale_lines(survey) - 1)] * rows)
    if rows > 1:
        table.merge_cells(0, 0, rows - 1, 0)
    counts = {sum(item.counts) for item in survey.items}
    note = f"{counts.pop():,}명 응답" if len(counts) == 1 else "비율은 문항별 응답 기준"
    page.put(table.cell(0, 0), page.side("만족도", note), top=RULE, pad=(0, 6, 2.2, 0))
    ramp = survey_ramp(page.accent, len(survey.scale))
    for index, item in enumerate(survey.items):
        shares = answer_shares(item.counts)
        cell = page.put(table.cell(index, 1), [Line(item.label, 10, INK, True, 15)], top=THIN if index else RULE, pad=(0, 0, 2, 1))
        host = page.text("", parent=cell, size=1, host=True, before=3)
        for share, shade in zip(shares, ramp):
            if share:
                page.bar(host, 128 * float(share) / 100, shade, height=5)
        page.text(scale_text(survey, shares), parent=cell, size=9, color=SUB, leading=14, before=3)
    page.space(8)


def survey_ramp(accent: Accent, count: int) -> list[str]:
    """낮은 답부터 높은 답까지의 색 *count* 개."""
    ramp = ("#D5D9DF", "#B9C0C9", accent.pale, _mix(accent.main, accent.pale), accent.main)
    return [ramp[index] for index in {2: (0, 4), 3: (0, 2, 4), 4: (0, 1, 3, 4), 5: (0, 1, 2, 3, 4)}[count]]


def scale_text(survey: Survey, shares: Sequence[Any]) -> str:
    return "   ".join(f"{name} {share}%" for name, share in zip(survey.scale, shares))


def _scale_lines(survey: Survey) -> int:
    return estimate_lines(scale_text(survey, ["00.0"] * len(survey.scale)), MAIN * 1.1, 9)


def _mix(first: str, second: str) -> str:
    return "#" + "".join(f"{(int(first[i:i + 2], 16) + int(second[i:i + 2], 16)) // 2:02X}" for i in (1, 3, 5))


def _photos(page: DesignDocument, photos: Sequence[Photo]) -> None:
    widths = {1: [WIDTH], 2: [83.0, 4.0, 83.0], 3: [82.0, 4.0, 40.0, 4.0, 40.0]}[len(photos)]
    height = 48.0 if len(photos) > 1 else 76.0
    table = page.grid(widths, [height, 8])
    for index, photo in enumerate(photos):
        cell = page.put(table.cell(0, 2 * index), [Line("" if photo.path else "사진 넣는 자리", 9, SUB)],
                        fill=None if photo.path else PALE, v="CENTER", align="CENTER")
        if photo.path:
            put_photo(page, cell, photo.path, widths[2 * index], height, align="LEFT")
        page.put(table.cell(1, 2 * index), [Line(photo.caption, 8.5, SUB)] if photo.caption else (), v="CENTER")
        if index:
            page.blanks(table, [(0, 2 * index - 1), (1, 2 * index - 1)])
    page.space(8)


def _review(page: DesignDocument, content: ResultReport) -> None:
    sides = [(name, texts) for name, texts in (("잘된 점", content.good), ("보완할 점", content.improve)) if texts]
    cells = [[Line(name, 9, page.accent.main, True, 14)] + [Line(text, 10, INK, False, 16, 3) for text in texts]
             for name, texts in sides]
    if cells:
        page.section("다음에는", [MAIN / len(cells)] * len(cells), [cells])


def _result_report(content: ResultReport, color: str) -> HwpxDocument:
    page = DesignDocument(content.title, content.model_dump(), color)
    page.masthead("결과 보고", content.title, _names(content.organization, content.department, content.date),
                  under=Line(content.headline, 15, INK, True, 23, 5) if content.headline else None)
    if content.metrics:
        _tiles(page, content.metrics)
    if content.summary:
        page.section("한눈에", [MAIN], [[_prose([content.summary])]])
    if content.overview:
        page.section("개요", [26, 104], [[pair.label, pair.text] for pair in content.overview])
    if content.programs:
        page.table_of("프로그램", content.programs)
    if content.achievements:
        _achievements(page, content)
    if content.survey:
        _survey(page, content.survey)
    if content.budget:
        page.money(content.budget)
    if content.photos:
        _photos(page, content.photos)
    _review(page, content)
    if content.actions:
        page.tasks("할 일", content.actions)
    return page.finish()


# --- 회의록 ------------------------------------------------------------------------------------
def _decided(page: DesignDocument, topics: Sequence[Topic]) -> None:
    """결정한 것을 맨 위 검은 상자에 모은다. 몇 개든 줄로 는다."""
    rows = [[Line(topic.decision, 15, WHITE, True, 22)] + ([Line(topic.detail, 10, HAIR, False, 16, 2)] if topic.detail else [])
            for topic in topics if topic.decision]
    if not rows:
        return
    glow = page.accent.glow
    heights = [14.0] + [max(21.0, need(lines, 137) + 5) for lines in rows] + [3.0]
    table = page.grid([26, 144], heights, flow=True)
    table.merge_cells(0, 0, 0, 1)
    page.put(table.cell(0, 0), [Line("결정한 것", 10, glow, True, 15)], fill=INK, v="CENTER", pad=(7, 0, 2, 0))
    for index, lines in enumerate(rows, 1):
        page.put(table.cell(index, 0), [Line(str(index), 26, glow, True, 32)], fill=INK, v="CENTER", pad=(7, 0, 0, 0))
        page.put(table.cell(index, 1), lines, fill=INK, v="CENTER", pad=(2, 5, 0, 0))
    table.merge_cells(len(rows) + 1, 0, len(rows) + 1, 1)
    page.put(table.cell(len(rows) + 1, 0), fill=INK)
    page.space(9)


def _meeting_facts(page: DesignDocument, content: Minutes) -> None:
    count = f"참석 {content.attendee_count}명" if content.attendee_count else "참석"
    facts = [("일시", show_date(content.date), content.time), ("장소", content.place, ""), (count, content.attendees, ""),
             ("작성", content.writer, f"불참: {content.absent}" if content.absent else "")]
    widths = [44.0, 40.0, 50.0, 36.0]
    cells = [[Line(name, 8.5, SUB, False, 13), Line(text, 10.5 if len(text) < 24 else 9.5, INK, True, 16, 2)]
             + ([Line(more, 9.5, INK, False, 15)] if more else []) for name, text, more in facts]
    table = page.grid(widths, [max(20.0, max(need(cell, width - 2) for cell, width in zip(cells, widths)) + 3)])
    for index, cell in enumerate(cells):
        page.put(table.cell(0, index), cell, top=RULE, pad=(0, 2, 2.5, 0))
    page.space(5)


def _meeting_end(page: DesignDocument, content: Minutes) -> None:
    """다음 회의와 서명 칸을 한 줄에."""
    meeting, signatures = content.next_meeting, content.signatures
    if not meeting and not signatures:
        return
    room = MAIN - 28 * len(signatures)
    side = [Line("다음 회의", 9, page.accent.main, True, 13), Line(show_date(meeting.when), 12.5, INK, True, 18, 1)] if meeting else []
    more = _prose(_names(meeting.place, meeting.topic)) if meeting else []
    table = page.grid([SIDE, room] + [28.0] * len(signatures), [max(24.0, need(side, SIDE) + 3, need(more, room) + 3)])
    page.put(table.cell(0, 0), side, top=RULE, pad=(0, 0, 2.2, 0))
    page.put(table.cell(0, 1), more, top=RULE, pad=(0, 2, 2.5, 0))
    for index, name in enumerate(signatures, 2):
        page.put(table.cell(0, index), [Line(name, 8.5, SUB)], top=RULE, left=THIN, bottom=THIN, pad=(2.5, 2, 2.2, 0))


def _minutes(content: Minutes, color: str) -> HwpxDocument:
    page = DesignDocument(f"{content.title} 회의록", content.model_dump(), color, numbered=len(content.topics) > 3)
    page.text("  ".join(_names("회의록", content.number)), size=11, color=page.accent.main, bold=True, leading=16)
    size = fit(content.title, WIDTH, (30, 26, 22, 18), lines=2)
    page.text(content.title, size=size, bold=True, leading=size * 1.33, before=4, after=12)
    _meeting_facts(page, content)
    _decided(page, content.topics)
    for index, topic in enumerate(content.topics, 1):
        page.section(topic.title, [MAIN], [[_prose(topic.discussion, 10, 16.5)]], number=f"안건 {index}", least=22)
    if content.actions:
        page.tasks("누가 언제까지", content.actions, number="할 일", boxes=True)
    _meeting_end(page, content)
    return page.finish()


# --- 신청서 ------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Slot:
    label: str
    width: float
    text: str = ""
    height: float = 8.8


def _slots(fields: Sequence[FormField]) -> list[list[Slot]]:
    """줄마다의 칸. 너비의 합과 칸 사이 4mm를 더하면 162mm다."""
    rows: list[list[Slot]] = []
    for row in field_rows(fields, {"full": 1, "half": 2, "third": 3}):
        if row[0].type == "choice":
            rows += _choices(row[0])
            continue
        parts = {"full": 1, "half": 2, "third": 3}
        shares = [1 / parts[field.width] if field.type != "long" else 1.0 for field in row]
        rows.append([Slot(field.label, round(166 * share - 4, 2), _DATE_BLANK if field.type == "date" else "",
                          16.0 if field.type == "long" else 8.8) for field, share in zip(row, shares)])
    return rows


_DATE_BLANK = "년          월          일"


def _choices(field: FormField) -> list[list[Slot]]:
    columns = 4 if len(field.options) == 4 else min(3, max(2, len(field.options)))
    width = round(166 / columns - 4, 2)
    return [[Slot(field.label if start + index == 0 else "", width, f"[  ]  {option}")
             for index, option in enumerate(field.options[start:start + columns])]
            for start in range(0, len(field.options), columns)]


def _row_heights(rows: Sequence[Sequence[Slot]], index: int, squeeze: float) -> list[float]:
    """칸 한 줄의 표 줄 높이: (묶음 이름), 칸 이름, 적는 칸, 아래 여백. *squeeze* 만큼 적는 칸과 여백을 줄인다."""
    row, last = rows[index], index == len(rows) - 1
    follows = not last and not any(slot.label for slot in rows[index + 1])
    named = any(slot.label for slot in row)
    return ([10.0] if index == 0 else []) + [6.0 if named else 1.0, row[0].height - 1.4 * squeeze,
                                             (4.0 if last else 0.8 if follows else 2.5) - (0 if follows else 1.2 * squeeze)]


def _panel_height(fields: Sequence[FormField], squeeze: float = 0.0) -> float:
    rows = _slots(fields)
    return sum(sum(_row_heights(rows, index, squeeze)) for index in range(len(rows))) + 2.5


def _panel(page: DesignDocument, number: int, title: str, fields: Sequence[FormField], squeeze: float) -> None:
    """옅은 바탕 위에 적을 칸만 희게 둔다."""
    rows = _slots(fields)
    tint = page.accent.tint
    for index, row in enumerate(rows):
        widths = [4.0] + [size for slot in row for size in (slot.width, 4.0)]
        widths[-1] += WIDTH - sum(widths)
        heights = _row_heights(rows, index, squeeze)
        table = page.grid(widths, heights, keep=index < len(rows) - 1)
        for r in range(len(heights)):
            for c in range(len(widths)):
                page.put(table.cell(r, c), fill=tint)
        first = 0
        if index == 0:
            first = 1
            if len(widths) > 3:
                table.merge_cells(0, 1, 0, len(widths) - 2)
            page.put(table.cell(0, 1), [Line(f"{number}  {title}", 11.5, page.accent.main, True, 16)], fill=tint,
                     v="CENTER", pad=(0, 0, 1.5, 0))
        for place, slot in enumerate(row):
            if slot.label:
                page.put(table.cell(first, 1 + 2 * place), [Line(slot.label, 9, INK, True, 12)], fill=tint, v="CENTER")
            page.put(table.cell(first + 1, 1 + 2 * place), [Line(slot.text, 10, INK, False, 15)] if slot.text else (),
                     fill=WHITE, v="CENTER", pad=(3, 3, 0, 0), align="RIGHT" if slot.text == _DATE_BLANK else "LEFT")
    page.space(2.5)


def _consent_lines(consent: Consent) -> list[Line]:
    facts = [Line(f"받는 정보  {consent.items}", 9, INK, False, 14),
             Line(f"쓰는 목적  {consent.purpose}     보관 기간  {consent.period}", 9, INK, False, 14)]
    return [*facts, Line(consent.refusal, 9, SUB, False, 14),
            Line("[  ]  동의합니다          [  ]  동의하지 않습니다", 10.5, INK, True, 16, 4)]


def _consent(page: DesignDocument, number: int, consent: Consent) -> None:
    lines = _consent_lines(consent)
    table = page.grid([SIDE, MAIN], [need(lines, MAIN) + 3])
    page.put(table.cell(0, 0), [Line(f"{number}  개인정보 동의", 11.5, page.accent.main, True, 16)], top=RULE, pad=(0, 2, 2.2, 0))
    page.put(table.cell(0, 1), lines, top=RULE, pad=(0, 0, 2.2, 0))
    page.space(2)


def _signature(page: DesignDocument, content: Application) -> None:
    table = page.grid([80, 22, 50, 18], [10, 11, 11])
    table.merge_cells(0, 1, 0, 3)
    line = (0.7, INK)
    page.put(table.cell(0, 0), [Line(content.statement, 10.5, INK, False, 16)], top=line, v="CENTER")
    page.put(table.cell(0, 1), [Line(_DATE_BLANK, 10, INK, False, 15)], top=line, v="CENTER", align="RIGHT")
    page.blanks(table, [(1, 0), (1, 2)])
    page.put(table.cell(1, 1), [Line("신청인", 10, INK, True, 15)], v="CENTER")
    page.put(table.cell(1, 3), [Line("(서명)", 9, SUB, False, 14)], v="CENTER", align="RIGHT")
    table.merge_cells(2, 0, 2, 3)
    page.put(table.cell(2, 0), [Line(content.recipient, 14, INK, True, 20)], v="CENTER")


def _application(content: Application, color: str) -> HwpxDocument:
    page = DesignDocument(content.title, content.model_dump(), color, numbered=False)
    size = fit(content.title, 108, (32, 28, 24, 20))
    title = [Line(content.program, 10, page.accent.main, True, 15)] if content.program else []
    title.append(Line(content.title, size, INK, True, size * 1.3, 4 if title else 0))
    head = max(20.0, need(title, 110) + 2)
    table = page.grid([110, 60], [head])
    page.put(table.cell(0, 0), title)
    choices = any(field.type == "choice" for group in content.groups for field in group.fields) or content.consent
    page.put(table.cell(0, 1), [Line("색 바탕의 흰 칸을 채워 주세요.", 9, INK, False, 14)]
             + ([Line("고르는 곳은 [  ] 안에 √ 표시", 9, SUB, False, 14)] if choices else []),
             align="RIGHT", v="BOTTOM", pad=(0, 0, 0, 3))
    # 서명만 다음 쪽으로 밀리지 않게, 조금 넘치면 칸과 여백을 줄여 한 쪽에 담는다.
    room = 297 - 18 - 10 - head - 34 - (need(_consent_lines(content.consent), MAIN) + 5 if content.consent else 0)
    full, small = (sum(_panel_height(group.fields, squeeze) for group in content.groups) for squeeze in (0.0, 1.0))
    squeeze = min(1.0, max(0.0, (full - room) / (full - small))) if small <= room else 0.0
    for index, group in enumerate(content.groups, 1):
        _panel(page, index, group.title, group.fields, squeeze)
    if content.consent:
        _consent(page, len(content.groups) + 1, content.consent)
    _signature(page, content)
    return page.finish()


# --- 행사 안내문 -------------------------------------------------------------------------------
BAND_MM = 35.0
TITLE_MM = 90.0  # 제목이 오른쪽 원에 닿지 않는 너비


def _invitation(content: EventNotice, accent: Accent) -> list[Line]:
    size = fit(content.title, TITLE_MM, (50, 42, 36, 30, 26), lines=2)
    lines = [Line(content.organization, 14, WHITE, True, 20), Line(content.title, size, WHITE, True, size * 1.24, 16)]
    if content.tagline:
        lines.append(Line(content.tagline, 14, WHITE, True, 22, 24))
    dark = accent.cover == ACCENTS["orange"].cover
    lines.append(Line(f"{content.audience}, {content.fee}", 14, INK if dark else accent.spark, True, 22, 8))
    return lines


def _hero(page: DesignDocument, content: EventNotice, height: float) -> None:
    accent = page.accent
    table = page.grid([TITLE_MM, WIDTH - TITLE_MM - 52, 52], [height])
    page.bleed(0, 0, PAPER, height + 28, accent.cover, table.paragraph)
    radius = height / 2 - 5  # 색 면이 낮아지면 원도 작아져 아래로 삐져나오지 않는다
    page.bleed(164 - radius, height / 2 + 29 - radius, 2 * radius, 2 * radius, accent.spark, table.paragraph, round_=True)
    page.bleed(0, 297 - BAND_MM, PAPER, BAND_MM, INK, table.paragraph)
    _contact(page, content, table.paragraph)
    page.blanks(table, [(0, 1)])
    page.put(table.cell(0, 0), _invitation(content, accent))
    day = as_date(content.date)
    big = f"{day.month}.{day.day}" if day else content.date
    small = f"{day.year}년 {weekday(day)}요일" if day else "일시"
    when = [Line(small, 13, INK, True, 19), Line(big, fit(big, 48, (46, 36, 28, 20, 15)), INK, True, 58),
            Line(content.time, 13, INK, True, 19, 2), Line(content.place, 10.5, INK, False, 17, 5)]
    page.put(table.cell(0, 2), when + ([Line(content.place_note, 10.5, INK, False, 16)] if content.place_note else []),
             v="CENTER", align="CENTER", pad=(0, 0, 22, 0))
    page.space(15)


def _programs(page: DesignDocument, content: EventNotice, height: float) -> None:
    widths = [32.0, 74.0, 36.0, 28.0]
    table = page.grid(widths, [height] * len(content.programs))
    for index, item in enumerate(content.programs):
        line = THIN if index else RULE
        size = fit(item.time, 30, (17, 14, 11))
        page.put(table.cell(index, 0), [Line(item.time, size, page.accent.main, True)], top=line, v="CENTER")
        page.put(table.cell(index, 1), [Line(item.name, fit(item.name, 72, (13, 11.5, 10)), INK, True)], top=line, v="CENTER")
        page.put(table.cell(index, 2), [Line(item.place, 10, SUB)], top=line, v="CENTER")
        page.put(table.cell(index, 3), [Line(item.how, 10, SUB, "신청" in item.how)], top=line, v="CENTER", align="RIGHT")
    page.space(7)


def _guide_cells(content: EventNotice, accent: Accent) -> tuple[float, list[list[Line]]]:
    count = len(content.guides)
    width = (WIDTH - 4 * (count - 1)) / count
    return width, [[Line(guide.label, 9, accent.main, True, 14), Line(guide.title, fit(guide.title, width - 7, (13, 11.5)), INK, True, 19, 2),
                    Line(guide.text, 9.3, INK, False, 14.5, 3)] for guide in content.guides]


def _contact(page: DesignDocument, content: EventNotice, host: Any) -> None:
    """맨 아래 검은 띠 위의 연락처. 띠처럼 종이를 기준으로 놓아 본문이 늘어도 자리가 그대로다."""
    contact = content.contact
    for x, width, align, lines in (
            (20, 110, "LEFT", [Line(f"문의  {contact.name}", 9.5, "#A9B0BB", False, 15), Line(contact.phone, 17, WHITE, True, 24)]),
            (130, 60, "RIGHT", [Line(contact.web or content.organization, 11, WHITE, True, 17)])):
        shape = page.doc.shapes.add_rectangle(width=_mm(width), height=_mm(19), paragraph=host, line_color=INK,
                                              line_width_mm=0.12, fill_color=INK, treat_as_char=False)
        shape.set_position(text_wrap="IN_FRONT_OF_TEXT", horizontal_relative_to="PAPER", vertical_relative_to="PAPER",
                           horizontal_alignment="LEFT", vertical_alignment="TOP", horizontal_offset=_mm(x),
                           vertical_offset=_mm(297 - BAND_MM + 8), flow_with_text=False, allow_overlap=True)
        shape.numbering_type = "NONE"
        text = shape.set_draw_text("", editable=True, margin=dict.fromkeys(("left", "right", "top", "bottom"), 0),
                                   vertical_alignment="CENTER")
        for index, line in enumerate(lines):
            page.text(line.text, parent=text, first=index == 0, size=line.points, color=line.color, bold=line.bold,
                      leading=line.leading, align=align)


def _event_notice(content: EventNotice, color: str) -> HwpxDocument:
    page = DesignDocument(content.title, content.model_dump(), color, bottom=BAND_MM + 3, numbered=False)
    width, cells = _guide_cells(content, page.accent) if content.guides else (0.0, [])
    guides = max((need(cell, width, (4, 3, 4, 3)) for cell in cells), default=0.0)
    prose: list[Line] = _prose([content.intro], 10.5, 17) if content.intro else []
    notes = [Line("· " + note, 9, SUB, False, 14) for note in content.notes]
    # 한 쪽에 담기게 색 면과 프로그램 줄의 높이를 남은 자리에 맞춘다.
    count = len(content.programs)
    room = 297 - 18 - BAND_MM - 3 - 15 - 4 - sum(size + 6 for size in (guides, need(prose, WIDTH), need(notes, WIDTH)) if size > 0)
    hero = min(118.0, max(98.0, need(_invitation(content, page.accent), TITLE_MM) + 2, room - 7 - 11.0 * count))
    row = min(13.0, max(9.0, (room - 7 - hero) / count)) if count else 0.0
    _hero(page, content, hero)
    if prose:
        page.put(page.grid([WIDTH], [need(prose, WIDTH)]).cell(0, 0), prose)
        page.space(6)
    if count:
        _programs(page, content, row)
    if cells:
        table = page.grid([width if index % 2 == 0 else 4.0 for index in range(2 * len(cells) - 1)], [guides])
        for index, cell in enumerate(cells):
            page.put(table.cell(0, 2 * index), cell, fill=page.accent.tint, pad=(4, 3, 4, 3))
            if index:
                page.blanks(table, [(0, 2 * index - 1)])
        page.space(4)
    if notes:
        page.put(page.grid([WIDTH], [need(notes, WIDTH)]).cell(0, 0), notes)
    return page.finish()


# --- 1쪽 요약 보고 -----------------------------------------------------------------------------
def _option(option: Option, index: int, accent: Accent, width: float) -> list[Line]:
    ink, soft = (WHITE, accent.soft) if option.proposed else (INK, SUB)
    lines = [Line("제안" if option.proposed else f"{index}안", 9.5, soft, True, 14),
             Line(option.title, fit(option.title, width - 9, (13.5, 12)), ink, True, 20, 2),
             Line(option.cost, fit(option.cost, width - 9, (22, 18, 14)), ink, True, 30, 10)]
    lines += [Line(option.detail, 9.5, soft, False, 15, 1)] if option.detail else []
    for name, text in (("좋은 점", option.good), ("아쉬운 점", option.bad)):
        lines += [Line(f"{name}   {text}", 8.5, ink, False, 14, 3)] if text else []
    return lines


def _options(page: DesignDocument, options: Sequence[Option]) -> None:
    count = len(options)
    width = (WIDTH - 4 * (count - 1)) / count
    cells = [_option(option, index, page.accent, width) for index, option in enumerate(options, 1)]
    pad = (5.0, 4.0, 5.0, 4.0)
    table = page.grid([width if index % 2 == 0 else 4.0 for index in range(2 * count - 1)],
                      [max(need(cell, width, pad) for cell in cells)])
    for index, (cell, option) in enumerate(zip(cells, options)):
        page.put(table.cell(0, 2 * index), cell, fill=page.accent.main if option.proposed else page.accent.tint, pad=pad)
        if index:
            page.blanks(table, [(0, 2 * index - 1)])
    page.space(8)


def _steps(page: DesignDocument, content: OnePageBrief) -> None:
    count = len(content.schedule)
    width = MAIN / count
    cells = [[Line(show_date(step.when), fit(show_date(step.when), width - 3, (14, 11)), page.accent.main if step.main else INK, True, 20),
              Line(step.what, 9.2, INK, False, 14, 2)] for step in content.schedule]
    table = page.grid([SIDE] + [width] * count, [3, max(19.0, max(need(cell, width - 3) for cell in cells) + 4)])
    table.merge_cells(0, 0, 1, 0)
    page.put(table.cell(0, 0), page.side("일정"), top=RULE, pad=(0, 4, 2.2, 0))
    for index, (cell, step) in enumerate(zip(cells, content.schedule), 1):
        page.put(table.cell(0, index), fill=page.accent.main if step.main else page.accent.pale)
        page.put(table.cell(1, index), cell, pad=(0, 3, 3, 0))
    page.space(5)


def _decisions(page: DesignDocument, decisions: Sequence[str]) -> None:
    columns = 2 if len(decisions) == 4 else len(decisions)
    rows = math.ceil(len(decisions) / columns)
    width = WIDTH / columns
    size = min(fit(f"{index}  {text}", width - 9, (12.5, 11.5, 10)) for index, text in enumerate(decisions, 1))
    lines = [Line(f"{index}  {text}", size, WHITE, True, 19) for index, text in enumerate(decisions, 1)]
    table = page.grid([width] * columns, [11.5] + [max(9.0, max(need([line], width - 8) for line in lines) + 2)] * rows + [4])
    for row in range(rows + 2):
        for column in range(columns):
            page.put(table.cell(row, column), fill=INK)
    if columns > 1:
        table.merge_cells(0, 0, 0, columns - 1)
    page.put(table.cell(0, 0), [Line("결정해 주세요", 9.5, "#A9B0BB", True, 14)], fill=INK, v="BOTTOM", pad=(6, 4, 0, 1))
    for index, line in enumerate(lines):
        page.put(table.cell(1 + index // columns, index % columns), [line], fill=INK, v="CENTER", pad=(6, 2, 0, 0))


def _one_page_brief(content: OnePageBrief, color: str) -> HwpxDocument:
    page = DesignDocument(content.title, content.model_dump(), color, numbered=False)
    page.masthead(one_line(content.title) if content.headline else "검토 보고", content.headline or content.title,
                  _names(content.organization, show_date(content.date)), under=Line(content.conclusion, 11, SUB, False, 17, 6),
                  sizes=(27, 24, 20))
    page.space(2)
    if content.reasons:
        page.section("왜 필요한가", [MAIN], [[_prose(content.reasons, 10.5, 17)]], gap=4)
    if content.options:
        _options(page, content.options)
    if content.budget:
        page.money(content.budget)
    if content.schedule:
        _steps(page, content)
    if content.decisions:
        _decisions(page, content.decisions)
    return page.finish()


BUILDERS: dict[str, Callable[[Any, str], HwpxDocument]] = {
    "operating_plan": _operating_plan, "result_report": _result_report, "minutes": _minutes,
    "application": _application, "event_notice": _event_notice, "one_page_brief": _one_page_brief,
}
