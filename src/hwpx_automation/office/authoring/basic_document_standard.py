# SPDX-License-Identifier: Apache-2.0
"""기본 양식의 기본형: 결재와 제출에 쓰는 공공 문서의 익숙한 모양.

보고서 부품(:mod:`.designed_report`)의 표와 도형을 그대로 쓰고, 종류마다 구성만 정한다. 길이는 mm 이다.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable, Mapping, Sequence

from hwpx.document import HwpxDocument

from .basic_document_content import (
    Application, Consent, Cost, EventNotice, FormField, Minutes, OnePageBrief, OperatingPlan, Photo, ResultReport,
    Spending, Table, Task, cell_text, field_rows, money_unit, one_line, right_columns, show_date,
)
from .designed_report import KEEP_WHOLE_MM, _mm, _number, _Report
from .report_design import DesignOptions, Palette, estimate_lines, get_palette, load_design_image

# 인쇄했을 때 칸이 또렷하도록 보고서보다 표 줄을 진하게 쓴다.
PALETTES = {
    "blue": replace(get_palette("ink_blue"), line="#A9B8C7"),
    "green": replace(get_palette("teal"), line="#A5BDB4"),
    "orange": Palette("#7A2E1D", "#B5523A", "#332926", "#7B6A64", "#D3B5AA", "#FAF2EE", ("#B5523A", "#DDA08F", "#F0D5CC")),
    "violet": Palette("#43305F", "#6D549A", "#2C2834", "#6C6578", "#BDB2CE", "#F4F1F8", ("#6D549A", "#A996C8", "#D9CFE8")),
    "ink": replace(get_palette("mono"), line="#A3ABB2"),
}
ROMAN = "ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ"
MM_PER_PT = 25.4 / 72
EMPTY = (0, 0, 0, 0)


def _lines(text: str, width: float, size: float) -> int:
    # 보고서의 줄 수 어림은 넉넉해서 한 줄을 두 줄로 세기도 한다. 모자라면 한/글이 줄 높이를 늘린다.
    return estimate_lines(text, width * 1.12, size)


def photo_fit(size: tuple[int, int], width: float, height: float) -> tuple[float, float]:
    scale = min(width / size[0], height / size[1])
    return size[0] * scale, size[1] * scale


class StandardDocument(_Report):
    def __init__(self, title: str, content: Mapping[str, Any], color: str, *, layout: Any = "standard",
                 font: Any = "hancom_sans", numbered: bool = True):
        super().__init__({"title": one_line(title), "content": dict(content), "look": "standard", "color": color},
                         DesignOptions(layout=layout, font_pack=font))
        self.colors = PALETTES[color]
        self.chapter = 0
        self.numbered = numbered
        if not numbered:  # 머리말과 꼬리말 자리를 본문에 쓴다
            self.doc.page.setup(paper_size="A4", margin_left_mm=20, margin_right_mm=20, margin_top_mm=20,
                                margin_bottom_mm=15, header_margin_mm=0, footer_margin_mm=0)

    def grid(self, widths: Sequence[float], heights: Sequence[float], **options: Any) -> Any:
        return keep_rows_whole(super().grid(widths, heights, **options), heights)

    def para(self, **options: Any) -> str:
        return str(super().para(**{**options, "words": True}))

    def border(self, color: str | None = None, **sides: tuple[float, str]) -> Any:
        lines = {side: {"type": "SOLID", "width_mm": sides[side][0], "color": sides[side][1]} if side in sides else None
                 for side in ("left", "right", "top", "bottom")}
        return self.doc.styles.ensure_border_fill(sides=lines, fill_color=color)

    # --- 제목 ---
    def band(self, title: str, sub: str = "", *, solid: bool = False, size: float = 20) -> None:
        """제목 띠. *solid* 는 색을 채운 띠, 아니면 위아래 굵은 줄."""
        colors = self.colors
        room = (self.WIDTH - 10) / MM_PER_PT
        size = next((points for points in (size, size - 2, size - 4, size - 6) if estimate_units(one_line(title)) * points < room), size - 4)
        sub_lines = _lines(sub, self.WIDTH - 10, 10.5) if sub else 0
        height = (18 if solid else 16) + 7 * sub_lines + 9 * (_lines(one_line(title), self.WIDTH - 10, size) - 1)
        cell = self.grid([self.WIDTH], [height]).cell(0, 0)
        self.cell(cell, one_line(title), size=size, role="title", bold=True, align="CENTER",
                  color="#FFFFFF" if solid else colors.primary, padding=(4, 4, 3, 3))
        rule = (0.7, colors.primary)
        cell.border_fill_id_ref = (self.border(colors.primary) if solid
                                   else self.border(colors.surface, top=rule, bottom=rule))
        if sub:
            self.text(sub, parent=cell, size=10.5, role="title", align="CENTER", leading=16, before=3,
                      color="#FFFFFF" if solid else colors.muted)

    def meta(self, text: str, align: str = "RIGHT") -> None:
        self.text(text, size=9.5, role="caption", color=self.colors.muted, leading=14, before=5, after=6, align=align)

    def chip(self, title: str) -> None:
        """번호 상자와 제목. 계획서의 장 구분."""
        self.text("", size=1, leading=9)
        table = self.grid([10, 2, 158], [8.5], keep=True)
        colors = self.colors
        self.cell(table.cell(0, 0), ROMAN[self.chapter], size=12, role="title", bold=True, align="CENTER",
                  color="#FFFFFF", fill=colors.primary, padding=(0, 0, 1, 1))
        self.chapter += 1
        self.cell(table.cell(0, 1), "", size=1, padding=EMPTY)
        self.cell(table.cell(0, 2), title, size=13, role="title", bold=True, color=colors.primary, padding=(1, 1, 1, 1))
        table.cell(0, 2).border_fill_id_ref = self.border(bottom=(0.4, colors.primary))
        self.text("", size=1, leading=6, keep=True)

    def head(self, title: str, before: float = 9) -> None:
        self.text("■ " + title, size=12, role="title", bold=True, color=self.colors.primary, leading=17,
                  before=before, after=4, keep=True)

    # --- 본문 ---
    def item(self, text: str, mark: str = "- ", *, size: float = 10.6, left: float = 7, **options: Any) -> None:
        self.text(mark + text, size=size, leading=size * 1.6, after=3, left_mm=left, hanging_mm=5, **options)

    def outline(self, title: str, items: Sequence[str]) -> None:
        if items:
            self.item(title, "□ ", size=12, left=5, bold=True, role="title", keep=True, before=3)
        for text in items:
            self.item(text, "○ ", size=11.2, left=10)

    def label(self, cell: Any, text: str, size: float = 9.7) -> None:
        self.cell(cell, text, size=size, bold=True, align="CENTER", grid=True, color=self.colors.primary,
                  fill=self.colors.surface)

    def pairs(self, pairs: Sequence[tuple[str, str]], *, label: float = 26) -> None:
        """항목과 내용의 표. 짧은 것은 한 줄에 두 쌍, 긴 것은 한 쌍."""
        value = (self.WIDTH - 2 * label) / 2
        rows: list[list[tuple[str, str]]] = []
        for pair in pairs:
            short = estimate_lines(pair[1], value - 5, 10) == 1
            if short and rows and len(rows[-1]) == 1 and estimate_lines(rows[-1][0][1], value - 5, 10) == 1:
                rows[-1].append(pair)
            else:
                rows.append([pair])
        heights = [max(8.8, 3.6 + 5 * max(_lines(text, (value if len(row) == 2 else self.WIDTH - label) - 5, 10)
                                         for _, text in row)) for row in rows]
        table = self.grid([label, value, label, value], heights, flow=True)
        for index, row in enumerate(rows):
            if len(row) == 1:
                table.merge_cells(index, 1, index, 3)
            for place, (name, text) in enumerate(row):
                self.label(table.cell(index, 2 * place), name)
                self.cell(table.cell(index, 2 * place + 1), text, size=10, grid=True, padding=(2.5, 2.5, 1.5, 1.5))
        self.space(2)

    def rows(self, header: Sequence[str], rows: Sequence[Sequence[str]], widths: Sequence[float], *,
             center: Sequence[int] = (), right: Sequence[int] = (), total: bool = False, size: float = 9.8,
             names: bool = True) -> None:
        heights = [8.5] + [max(8.6, 3.6 + size * 0.5 * max(_lines(text, widths[c] - 4.5, size)
                                                          for c, text in enumerate(row))) for row in rows]
        table = self.grid(widths, heights, repeat=True, flow=True)
        for column, text in enumerate(header):
            self.label(table.cell(0, column), text, size - 0.2)
        for index, row in enumerate(rows, 1):
            last = total and index == len(rows)
            for column, text in enumerate(row):
                align = "CENTER" if column in center else "RIGHT" if column in right else "LEFT"
                self.cell(table.cell(index, column), text, size=size, bold=last or (names and column == 0), grid=True, align=align,
                          fill=self.colors.surface if last else None)
        if total:  # 합계 줄의 빈칸은 이름 칸에 합친다
            blank = next((c for c, text in enumerate(rows[-1]) if c and text), 1)
            if blank > 1:
                table.merge_cells(len(rows), 0, len(rows), blank - 1)
        self.space(2)

    def table_of(self, table: Table) -> None:
        rows = [[cell_text(value) for value in row] for row in [*table.rows, *([table.total] if table.total else [])]]
        self.rows(table.header, rows, column_widths([table.header, *rows], self.WIDTH, 9.8), center=(0,),
                  right=right_columns(table), total=bool(table.total))

    def money(self, items: Sequence[Cost]) -> None:
        spent = [item.spent for item in items if isinstance(item, Spending)]
        size, unit = money_unit([item.amount for item in items] + spent)
        self.text(f"단위: {unit}", size=8.3, role="caption", color=self.colors.muted, align="RIGHT", leading=12,
                  after=3, keep=True)
        rows = [[item.label, item.basis, f"{item.amount // size:,}"]
                + ([f"{item.spent // size:,}"] if isinstance(item, Spending) else []) for item in items]
        planned = sum(item.amount for item in items)
        rows.append(["합계", "", f"{planned // size:,}"] + ([f"{sum(spent) // size:,}"] if spent else []))
        widths = [38, 80, 26, 26] if spent else [42, 98, 30]
        self.rows(["항목", "산출 근거", "계획액"] + (["집행액"] if spent else []), rows, widths, right=(2, 3), total=True)
        if spent and planned:
            self.text(f"집행률 {_number(round(sum(spent) * 1000 / planned) / 10)}%  ·  "
                      f"잔액 {(planned - sum(spent)) // size:,}{unit}", size=9.3, role="numbers", bold=True,
                      color=self.colors.primary, leading=14, before=2, after=3)

    def tasks(self, tasks: Sequence[Task]) -> None:
        self.rows(["할 일", "담당", "기한"], [[task.task, task.owner, show_date(task.due)] for task in tasks],
                  [104, 32, 34], center=(1, 2))

    def box(self, title: str, lines: Sequence[str], size: float = 11) -> None:
        height = 10.5 + sum(_lines(line, self.WIDTH - 12, size) for line in lines) * size * 0.57
        cell = self.grid([self.WIDTH], [height]).cell(0, 0)
        self.cell(cell, title, size=9.5, bold=True, color=self.colors.accent, fill=self.colors.surface, left=True,
                  padding=(5, 4, 2.5, 2.5))
        for line in lines:
            self.text(line, parent=cell, size=size, role="body", leading=size * 1.6, before=2)
        self.space(2)

    def bullets_in(self, cell: Any, items: Sequence[str]) -> None:
        for index, text in enumerate(items):
            if index:
                self.text("· " + text, parent=cell, size=9.8, role="table", leading=15.5, before=2, left_mm=3, hanging_mm=3)
            else:
                self.cell(cell, "· " + text, size=9.8, grid=True, padding=(3, 3, 2.5, 2.5))
                cell.paragraphs[0].para_pr_id_ref = self.para(leading=15.5, left_mm=3, hanging_mm=3)
        cell.vertical_alignment = "TOP"

    def two(self, left: tuple[str, Sequence[str]], right: tuple[str, Sequence[str]]) -> None:
        sides = [side for side in (left, right) if side[1]]
        width = 83.0 if len(sides) == 2 else self.WIDTH
        height = max(sum(_lines(text, width - 9, 9.8) for text in items) * 5.6 + len(items) * 0.8 for _, items in sides) + 5
        table = self.grid([83, 4, 83] if len(sides) == 2 else [self.WIDTH], [8.5, height])
        for index, (title, items) in enumerate(sides):
            self.label(table.cell(0, 2 * index), title, 10)
            self.bullets_in(table.cell(1, 2 * index), items)
        if len(sides) == 2:
            for row in (0, 1):
                self.cell(table.cell(row, 1), "", size=1, padding=EMPTY)
        self.space(2)

    def photos(self, photos: Sequence[Photo]) -> None:
        count = len(photos)
        width = (self.WIDTH - 4 * (count - 1)) / count
        height = 30.0 if count > 1 else 60.0
        widths = [width if index % 2 == 0 else 4.0 for index in range(2 * count - 1)]
        table = self.grid(widths, [height + 2, 7])
        for index, photo in enumerate(photos):
            cell = table.cell(0, 2 * index)
            self.cell(cell, "" if photo.path else "사진 넣는 자리", size=9.5, align="CENTER", color=self.colors.muted,
                      fill=None if photo.path else self.colors.surface, grid=True, padding=(1, 1, 1, 1))
            if photo.path:
                put_photo(self, cell, photo.path, width - 2, height)
            self.cell(table.cell(1, 2 * index), photo.caption, size=9, align="CENTER", color=self.colors.muted)
            if index:
                for row in (0, 1):
                    self.cell(table.cell(row, 2 * index - 1), "", size=1, padding=EMPTY)
        self.space(2)

    def finish(self) -> HwpxDocument:
        self._gap = 0.0
        if self.numbered:
            self.footer()
        return self.doc


def keep_rows_whole(table: Any, heights: Sequence[float]) -> Any:
    """쪽을 넘어 이어지는 표는 줄과 줄 사이에서만 나뉘게 한다. 한 줄이 아주 높으면 줄 안에서도 나뉜다."""
    if sum(heights) > KEEP_WHOLE_MM and max(heights) <= KEEP_WHOLE_MM:
        table.page_split = "TABLE"
    return table


def put_photo(report: _Report, cell: Any, path: str, width: float, height: float, *, align: str = "CENTER") -> None:
    """사진 한 장을 비율을 지켜 칸에 넣는다."""
    data, kind, size = load_design_image(path)
    wide, high = photo_fit(size, width, height)
    host = report.text("", parent=cell, first=True, size=1, align=align, host=True)
    host.add_picture(report.doc.media.add_image(data, kind), width=_mm(wide), height=_mm(high))


def column_widths(rows: Sequence[Sequence[str]], total: float, size: float) -> list[float]:
    """열마다 한 줄로 적을 너비를 주고, 남거나 모자란 만큼은 가장 넓은 열이 받는다."""
    def wanted(column: int) -> float:
        units = max(estimate_units(row[column]) for row in rows)
        return max(16.0, min(units * size * MM_PER_PT + 6, total * 0.6))

    widths = [round(wanted(column), 1) for column in range(len(rows[0]))]
    widest = max(range(len(widths)), key=widths.__getitem__)
    rest = total - sum(widths) + widths[widest]
    if rest >= total * 0.3:
        widths[widest] = round(rest, 1)
        return widths
    scale = total / sum(widths)
    return [round(width * scale, 2) for width in widths]


def estimate_units(text: str) -> float:
    """글자 크기를 1로 본 한 줄의 너비."""
    return sum(1.0 if ord(letter) > 0x2E7F else 0.32 if letter.isspace() else 0.58 for letter in text)


# --- 종류별 구성 -------------------------------------------------------------------------------
def _operating_plan(content: OperatingPlan, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, font="hancom_serif")
    page.band(content.title, one_line(content.tagline))
    page.meta("  |  ".join(part for part in (content.date, f"{content.organization} {content.department}".strip()) if part))
    if content.summary:
        page.box("추진 요지", [content.summary])
    if content.metrics:
        page.metrics({"items": [metric.model_dump() for metric in content.metrics]})
    if content.background or content.purpose:
        page.chip("추진 배경 및 목적")
        page.outline("추진 배경", content.background)
        page.outline("운영 목적", content.purpose)
    if content.overview:
        page.chip("운영 개요")
        page.pairs([(pair.label, pair.text) for pair in content.overview])
    if content.programs:
        page.chip("세부 운영 내용")
        page.table_of(content.programs)
    if content.schedule:
        page.chip("추진 일정")
        page.gantt({"year": content.schedule.year, "rows": [
            {"label": row.label, "start": row.start, "end": row.end, "group": int(row.support)}
            for row in content.schedule.rows]})
    _plan_end(page, content)
    return page.finish()


def _plan_end(page: StandardDocument, content: OperatingPlan) -> None:
    if content.roles:
        page.chip("추진 체계")
        page.rows(["담당", "역할"], [[role.name, role.duty] for role in content.roles], [44, 126], center=(0,))
    if content.budget:
        page.chip("소요 예산")
        page.money(content.budget)
    if content.goals or content.effects:
        page.chip("기대 효과 및 평가" if content.effects else "성과 목표")
        for effect in content.effects:
            page.item(effect, "○ ", size=11.2, left=10, keep=bool(content.goals))
    if content.goals:
        page.rows(["성과 지표", "목표", "확인 방법"], [[goal.label, goal.value, goal.note] for goal in content.goals],
                  [40, 40, 90], center=(0, 1))


def _result_report(content: ResultReport, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, layout="brief")
    title = one_line(content.title)
    page.plan = {**page.plan, "title": title if "보고" in title else f"{title} 결과 보고",
                 "subtitle": content.headline, "metadata": {
        "document_type": "결과 보고서", "date": content.date,
        "organization": f"{content.organization} {content.department}".strip()}}
    page.header()
    if content.summary:
        page.summary({"title": "한눈에 보기", "text": content.summary})
    if content.metrics:
        page.metrics({"items": [metric.model_dump() for metric in content.metrics]})
    if content.overview:
        page.heading({"text": "개요"})
        page.pairs([(pair.label, pair.text) for pair in content.overview])
    if content.programs or content.achievements:
        page.heading({"text": "추진 실적"})
    if content.programs:
        page.table_of(content.programs)
    if content.achievements:
        page.comparison({**content.achievements.model_dump(), "title": f"{content.achievements.title}: 목표와 실적"})
    if content.survey:
        page.heading({"text": "만족도 조사"})
        page.likert(content.survey.model_dump())
    _result_end(page, content)
    return page.finish()


def _result_end(page: StandardDocument, content: ResultReport) -> None:
    if content.budget:
        page.heading({"text": "예산 집행"})
        page.money(content.budget)
    if content.photos:
        page.heading({"text": "사진"})
        page.photos(content.photos)
    if content.good or content.improve or content.actions:
        page.heading({"text": "평가와 개선 방향"})
    if content.good or content.improve:
        page.two(("잘된 점", content.good), ("보완할 점", content.improve))
    if content.actions:
        page.tasks(content.actions)


def _minutes_title(page: StandardDocument, signatures: Sequence[str]) -> None:
    """제목과 서명 칸을 한 줄에 둔다."""
    side = 26.0 * len(signatures)
    table = page.grid([page.WIDTH - side] + [26.0] * len(signatures), [7, 15])
    table.merge_cells(0, 0, 1, 0)
    page.cell(table.cell(0, 0), "회 의 록", size=24, role="title", bold=True, color=page.colors.primary, padding=(1, 1, 1, 1))
    for column, name in enumerate(signatures, 1):
        page.cell(table.cell(0, column), name, size=9, align="CENTER", fill=page.colors.surface, grid=True, padding=(1, 1, 1, 1))
        page.cell(table.cell(1, column), "", grid=True)
    page.space(4)


def _minutes(content: Minutes, color: str) -> HwpxDocument:
    page = StandardDocument(f"{content.title} 회의록", content.model_dump(), color, numbered=len(content.topics) > 5)
    _minutes_title(page, content.signatures)
    attendees = content.attendees + (f" ({content.attendee_count}명)" if content.attendee_count else "")
    pairs = [("회의명", one_line(content.title) + (f" ({content.number})" if content.number else "")),
             ("일시", f"{show_date(content.date)} {content.time}"), ("장소", content.place), ("참석", attendees)]
    pairs += [("불참", content.absent)] if content.absent else []
    page.pairs([*pairs, ("작성", content.writer)])
    page.head("논의 내용과 결정 사항", 10)
    widths = [30.0, 78.0, 62.0]
    table = page.grid(widths, [8.5] + [_topic_height(topic, widths) for topic in content.topics], repeat=True, flow=True)
    for column, name in enumerate(("안건", "논의 내용", "결정 사항")):
        page.label(table.cell(0, column), name)
    for index, topic in enumerate(content.topics, 1):
        page.cell(table.cell(index, 0), topic.title, size=9.8, bold=True, align="CENTER", grid=True)
        page.bullets_in(table.cell(index, 1), topic.discussion)
        cell = table.cell(index, 2)
        page.cell(cell, topic.decision or "결정 없음", size=9.8, bold=bool(topic.decision), grid=True, padding=(3, 3, 2.5, 2.5),
                  color=None if topic.decision else page.colors.muted)
        if topic.detail:
            page.text(topic.detail, parent=cell, size=9.8, role="table", leading=15.5, before=3)
        cell.vertical_alignment = "TOP"
    page.space(2)
    if content.actions:
        page.head("할 일")
        page.tasks(content.actions)
    if content.next_meeting:
        page.head("다음 회의")
        meeting = content.next_meeting
        page.item(" / ".join(part for part in (show_date(meeting.when), meeting.place, meeting.topic) if part))
    return page.finish()


def _topic_height(topic: Any, widths: Sequence[float]) -> float:
    talk = sum(_lines(text, widths[1] - 9, 9.8) * 5.6 + 0.8 for text in topic.discussion)
    decided = sum(_lines(text, widths[2] - 6, 9.8) * 5.6 + 0.8 for text in (topic.decision, topic.detail) if text)
    return max(14.0, talk + 5, decided + 5)


def _choice_table(page: StandardDocument, fields: Sequence[FormField], label: float) -> None:
    """고르는 칸이 이어진 묶음. 고를 것마다 칸을 나눠 위아래가 나란하다."""
    columns = min(4, max(len(field.options) for field in fields))
    columns = 3 if columns == 4 and any(len(field.options) > 4 for field in fields) else columns
    rows = [(field, field.options[start:start + columns], start) for field in fields
            for start in range(0, len(field.options), columns)]
    width = (page.WIDTH - label) / columns
    table = page.grid([label] + [width] * columns, [10.0] * len(rows))
    for index, (field, options, start) in enumerate(rows):
        if start == 0:
            more = (len(field.options) - 1) // columns
            if more:
                table.merge_cells(index, 0, index + more, 0)
            page.label(table.cell(index, 0), field.label)
        for column in range(columns):
            text = f"[  ] {options[column]}" if column < len(options) else ""
            page.cell(table.cell(index, column + 1), text, size=10, grid=True, padding=(2.5, 1, 1.5, 1.5))


def _entry_table(page: StandardDocument, rows: Sequence[Sequence[FormField]], label: float) -> None:
    value = (page.WIDTH - 2 * label) / 2
    table = page.grid([label, value, label, value], [21.0 if row[0].type == "long" else 10.5 for row in rows])
    for index, row in enumerate(rows):
        if len(row) == 1:
            table.merge_cells(index, 1, index, 3)
        for place, field in enumerate(row):
            page.label(table.cell(index, 2 * place), field.label)
            page.cell(table.cell(index, 2 * place + 1), "년        월        일" if field.type == "date" else "", size=10,
                      grid=True, align="RIGHT" if field.type == "date" else "LEFT", padding=(2.5, 3, 1.5, 1.5))


def _form_group(page: StandardDocument, fields: Sequence[FormField]) -> None:
    """적는 칸과 고르는 칸은 칸 나눔이 달라 표를 나누고, 순서는 그대로 둔다."""
    label = 30.0
    pending: list[FormField] = []

    def write() -> None:
        if not pending:
            return
        if pending[0].type == "choice":
            _choice_table(page, pending, label)
        else:
            _entry_table(page, field_rows(pending, {"full": 1, "half": 2, "third": 2}), label)
        page.space(1.5)
        pending.clear()

    for field in fields:
        if pending and (pending[0].type == "choice") != (field.type == "choice"):
            write()
        pending.append(field)
    write()


def _consent(page: StandardDocument, consent: Consent) -> None:
    page.head("개인정보 수집·이용 동의", 5)
    page.rows(["수집 항목", "이용 목적", "보관 기간"], [[consent.items, consent.purpose, consent.period]], [74, 56, 40],
              center=(2,), size=9.5, names=False)
    page.text(consent.refusal, size=9.3, role="caption", color=page.colors.muted, leading=14, before=1, after=3)
    page.text("개인정보를 수집·이용하는 데 동의합니까?      [  ] 동의함      [  ] 동의하지 않음", size=10.3, role="title",
              bold=True, leading=16, after=9)


def _application(content: Application, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, numbered=False)
    page.band(content.title, content.program, size=21)
    if any(field.type == "choice" for group in content.groups for field in group.fields) or content.consent:
        page.meta("※ 고르는 곳은 [  ] 안에 √ 표시를 해 주세요.", "LEFT")
    for group in content.groups:
        page.head(group.title, 5)
        _form_group(page, group.fields)
    if content.consent:
        _consent(page, content.consent)
    page.text(content.statement, size=11.5, leading=18, align="CENTER", after=8, before=4, keep=True)
    page.text("년          월          일", size=11.5, leading=18, align="CENTER", after=8, keep=True)
    page.text("신청인:                                   (서명 또는 인)", size=11.5, leading=18, align="RIGHT", after=10, keep=True)
    page.text(content.recipient, size=15, role="title", bold=True, leading=22, color=page.colors.primary)
    return page.finish()


def _event_facts(page: StandardDocument, content: EventNotice) -> None:
    """언제, 어디서, 누가를 크게."""
    colors = page.colors
    table = page.grid([54, 4, 54, 4, 54], [31])
    facts = (("언제", show_date(content.date), content.time), ("어디서", content.place, content.place_note),
             ("누가", content.audience, content.fee))
    for index, (name, value, note) in enumerate(facts):
        cell = table.cell(0, 2 * index)
        page.cell(cell, name, size=10, bold=True, align="CENTER", color=colors.accent, fill=colors.surface, padding=(2, 2, 3, 3))
        page.text(value, parent=cell, size=13 if estimate_lines(value, 50, 13) == 1 else 11, role="title", bold=True,
                  align="CENTER", color=colors.primary, leading=19, before=3)
        page.text(note, parent=cell, size=10, role="table", align="CENTER", leading=15, before=2)
        if index:
            page.cell(table.cell(0, 2 * index - 1), "", size=1, padding=EMPTY)
    page.space(3)


def _event_notice(content: EventNotice, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, numbered=False)
    page.band(content.title, one_line(content.tagline), solid=True, size=26)
    page.text("", size=1, leading=10)
    _event_facts(page, content)
    if content.intro:
        page.text(content.intro, size=11.5, leading=19, after=4)
    if content.programs:
        page.head("프로그램")
        page.rows(["시간", "프로그램", "장소", "참여 방법"],
                  [[item.time, item.name, item.place, item.how] for item in content.programs], [32, 70, 34, 34],
                  center=(0, 2, 3), size=10.2)
    if content.guides:
        page.head("안내")
        page.rows(["구분", "내용", "자세히"], [[guide.label, guide.title, guide.text] for guide in content.guides],
                  [26, 48, 96], center=(0,), size=10.2)
    if content.notes:
        page.head("알려 드립니다")
        for note in content.notes:
            page.item(note, "· ", size=10.8, left=5)
    page.text("", size=1, leading=9)
    cell = page.grid([page.WIDTH], [18]).cell(0, 0)
    contact = content.contact
    page.cell(cell, f"문의  {contact.name}  ☎ {contact.phone}" + (f"  |  누리집 {contact.web}" if contact.web else ""),
              size=11, bold=True, align="CENTER", color=page.colors.primary, fill=page.colors.surface, top=True)
    page.text(content.organization, parent=cell, size=12, role="title", bold=True, align="CENTER",
              color=page.colors.primary, leading=18, before=3)
    return page.finish()


def _compare(page: StandardDocument, content: OnePageBrief) -> None:
    names = [f"{index}안. {option.title}" + (" (제안)" if option.proposed else "")
             for index, option in enumerate(content.options, 1)]
    lines = [("운영", "detail"), ("예산", "cost"), ("좋은 점", "good"), ("아쉬운 점", "bad")]
    rows = [[name, *(getattr(option, key) for option in content.options)] for name, key in lines
            if any(getattr(option, key) for option in content.options)]
    width = (page.WIDTH - 26) / len(names)
    page.head("대안 비교", 7)
    page.rows(["구분", *names], rows, [26] + [width] * len(names), center=(0,), size=9.6)


def _one_page_brief(content: OnePageBrief, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, layout="brief", numbered=False)
    page.plan = {**page.plan, "metadata": {"document_type": "1쪽 요약 보고", "date": show_date(content.date),
                                           "organization": content.organization}}
    page.header()
    lead = [one_line(content.headline)] if content.headline else []
    page.box("결론", [*lead, content.conclusion], 11.5)
    if content.reasons:
        page.head("왜 필요한가", 7)
        for reason in content.reasons:
            page.item(reason)
    if content.options:
        _compare(page, content)
    if content.budget:
        page.head("소요 예산", 7)
        page.money(content.budget)
    if content.schedule:
        page.head("추진 일정", 7)
        page.rows([show_date(step.when) for step in content.schedule], [[step.what for step in content.schedule]],
                  [page.WIDTH / len(content.schedule)] * len(content.schedule),
                  center=range(len(content.schedule)), size=9.6, names=False)
    if content.decisions:
        numbered = [f"{'①②③④'[index]} {text}" for index, text in enumerate(content.decisions)]
        page.box("결정이 필요한 사항", ["    ".join(numbered)], 11)
    return page.finish()


BUILDERS: dict[str, Callable[[Any, str], HwpxDocument]] = {
    "operating_plan": _operating_plan, "result_report": _result_report, "minutes": _minutes,
    "application": _application, "event_notice": _event_notice, "one_page_brief": _one_page_brief,
}
