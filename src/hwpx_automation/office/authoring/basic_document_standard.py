# SPDX-License-Identifier: Apache-2.0
"""기본 양식의 기본형: 회사, 동아리, 개인, 기관 누구나 쓰는 깔끔한 문서 모양.

위에서 아래로 읽는 한 단, 왼쪽에 맞춘 제목, 글머리 점, 가는 줄의 표만 쓴다. 로마 숫자 상자, □·○ 글머리,
제목 띠 같은 공공 문서의 꾸밈은 :mod:`.basic_document_public` 이, 큰 색 면과 숫자는 :mod:`.basic_document_design` 이
맡는다. 길이는 mm, 글자는 pt 이다.
"""
from __future__ import annotations

from typing import Any, Callable, Sequence

from hwpx.document import HwpxDocument

from .basic_document_content import (
    Achievements, Application, Consent, Cost, EventNotice, FormField, Metric, Minutes, OnePageBrief, OperatingPlan, Option,
    Photo, ResultReport, Schedule, Spending, Step, Survey, Table, Task, cell_text, field_rows, money_unit, one_line,
    right_columns, show_date,
)
from .basic_document_design import (
    HAIR, INK, PALE, SUB, WIDTH, DesignDocument, Edge, Line, answer_shares, estimate_units, fit, need, scale_text,
    survey_ramp,
)
from .basic_document_public import column_widths, put_photo

THIN: Edge = (0.12, HAIR)
FIELD: Edge = (0.12, "#AEB6C1")  # 손으로 적는 칸은 종이에서 또렷해야 한다
Row = Sequence[Any]


class StandardDocument(DesignDocument):
    LOOK = "standard"

    def title(self, title: str, under: str = "", facts: Sequence[str] = ()) -> None:
        """왼쪽에 맞춘 제목, 한 줄 설명, 기관과 날짜, 그 아래 강조색 줄 하나."""
        size = fit(one_line(title), WIDTH, (24, 22, 20, 18), lines=2)
        lines = [Line(one_line(title), size, INK, True, size * 1.35)]
        lines += [Line(under, 11, SUB, False, 17, 3)] if under else []
        meta = "  ·  ".join(fact for fact in facts if fact)
        lines += [Line(meta, 9, SUB, False, 14, 5)] if meta else []
        cell = self.grid([WIDTH], [need(lines, WIDTH) + 4]).cell(0, 0)
        self.put(cell, lines, bottom=(0.5, self.accent.main))
        self.space(3)

    def head(self, title: str) -> None:
        self.text(title, size=14, bold=True, leading=20, before=11, after=5, keep=True)

    def sub(self, title: str) -> None:
        self.text(title, size=11, bold=True, color=self.accent.main, leading=17, before=3, after=2, keep=True)

    def body(self, text: str, **options: Any) -> None:
        self.text(text, size=11, leading=18.5, after=4, **options)

    def points(self, items: Sequence[str], mark: str = "•  ", *, keep: bool = False) -> None:
        for text in items:
            self.text(mark + text, size=11, leading=18.5, after=2, left_mm=1.5, hanging_mm=4, keep=keep)

    # --- 표 ---
    def rows(self, widths: Sequence[float], rows: Sequence[Row], *, header: Sequence[str] = (), right: Sequence[int] = (),
             total: bool = False, names: bool = True) -> None:
        """가로줄만 있는 표. 머리행과 합계 줄은 옅은 바탕이다."""
        drawn = [[value if isinstance(value, list) else [Line(value, 9.5, INK, (names and c == 0) or (total and r == len(rows) - 1), 15)]
                  for c, value in enumerate(row)] for r, row in enumerate(rows)]
        pad = (2.5, 2.5, 1.6, 1.6)
        heights = [max(8.8, max(need(cell, widths[c], pad) for c, cell in enumerate(row))) for row in drawn]
        if header:
            drawn.insert(0, [[Line(text, 9, INK, True, 14)] for text in header])
            heights.insert(0, 8.4)
        table = self.grid(widths, heights, repeat=bool(header), flow=True)
        for r, row in enumerate(drawn):
            shaded = (header and r == 0) or (total and r == len(drawn) - 1)
            for c, cell in enumerate(row):
                self.put(table.cell(r, c), cell, v="CENTER", pad=pad, top=THIN, bottom=THIN, seal=False,
                         fill=self.accent.tint if shaded else None, align="RIGHT" if c in right else "LEFT")
        if total:
            blank = next((c for c, value in enumerate(rows[-1]) if c and value), 1)
            if blank > 1:
                table.merge_cells(len(drawn) - 1, 0, len(drawn) - 1, blank - 1)
        self.space(2)

    def pairs(self, pairs: Sequence[tuple[str, Any]]) -> None:
        self.rows([32, WIDTH - 32], pairs)

    def table(self, table: Table) -> None:
        rows = [[cell_text(value) for value in row] for row in [*table.rows, *([table.total] if table.total else [])]]
        self.rows(column_widths([table.header, *rows], WIDTH, 10.5), rows, header=table.header,
                  right=right_columns(table), total=bool(table.total))

    def costs(self, items: Sequence[Cost]) -> None:
        spent = [item.spent for item in items if isinstance(item, Spending)]
        size, unit = money_unit([item.amount for item in items] + spent)
        rows = [[item.label, item.basis, f"{item.amount // size:,}"]
                + ([f"{item.spent // size:,}"] if isinstance(item, Spending) else []) for item in items]
        planned = sum(item.amount for item in items)
        rows.append(["합계", "", f"{planned // size:,}"] + ([f"{sum(spent) // size:,}"] if spent else []))
        names = ["항목", "계산", f"계획 ({unit})"] + ([f"사용 ({unit})"] if spent else [])
        self.rows([40, 66, 32, 32] if spent else [42, 94, 34], rows, header=names, right=(2, 3), total=True)

    def jobs(self, tasks: Sequence[Task]) -> None:
        self.rows([106, 32, 32], [[task.task, task.owner, show_date(task.due)] for task in tasks],
                  header=("내용", "담당", "기한"), names=False)

    def note(self, lines: Sequence[Line]) -> None:
        """옅은 바탕의 강조 글 한 칸."""
        pad = (5.0, 5.0, 3.5, 3.5)
        self.put(self.grid([WIDTH], [need(lines, WIDTH, pad)]).cell(0, 0), lines, fill=self.accent.tint, v="CENTER", pad=pad)
        self.space(3)

    def figures(self, metrics: Sequence[Metric]) -> None:
        """숫자를 한 줄에 나란히. 옅은 바탕 하나를 나눠 쓴다."""
        width = WIDTH / len(metrics)
        pad = (5.0, 2.0, 3.5, 3.0)
        size = min(fit(item.value, width - 9 - estimate_units(" " + item.unit) * 4.2, (20, 18, 16, 14)) for item in metrics)
        cells = [[Line(item.label, 8.5, SUB, False, 13), Line(item.value, size, INK, True, 28)]
                 + ([Line(item.note, 8.5, SUB, False, 13)] if item.note else []) for item in metrics]
        table = self.grid([width] * len(metrics), [max(need(cell, width, pad) for cell in cells)])
        for index, (cell, item) in enumerate(zip(cells, metrics)):
            self.unit(self.put(table.cell(0, index), cell, fill=self.accent.tint, pad=pad), 1, item.unit, 11)
        self.space(3)


def _survey(page: StandardDocument, survey: Survey) -> None:
    ramp = survey_ramp(page.accent, len(survey.scale))
    rows = []
    for item in survey.items:
        shares = answer_shares(item.counts)
        rows.append((item.label, shares, f"{scale_text(survey, shares)}   ({sum(item.counts):,}명)"))
    table = page.grid([WIDTH], [18.5 if estimate_units(text) * 9 * 0.353 < WIDTH else 23.5 for _, _, text in rows])
    for index, (label, shares, text) in enumerate(rows):
        cell = page.put(table.cell(index, 0), [Line(label, 9.5, INK, True, 15)], pad=(0, 0, 1, 1))
        host = page.text("", parent=cell, size=1, host=True, before=2)
        for share, color in zip(shares, ramp):
            if share:
                page.bar(host, (WIDTH - 0.6) * float(share) / 100, color, height=4)
        page.text(text, parent=cell, size=9, color=SUB, leading=14, before=2)
    page.space(2)


def _achievements(page: StandardDocument, goals: Achievements) -> None:
    rows = [[item.label, f"{item.target:,}{goals.unit}", f"{item.actual:,}{goals.unit}", f"{item.actual * 100 / item.target:.0f}%"]
            for item in goals.items]
    page.rows([62, 36, 36, 36], rows, header=(goals.title, "목표", "실적", "달성률"), right=(1, 2, 3))


def _gantt(page: StandardDocument, schedule: Schedule) -> None:
    table = page.grid([50] + [10.0] * 12, [8.0] + [8.6] * len(schedule.rows))
    page.put(table.cell(0, 0), [Line(f"{schedule.year}년", 9, INK, True, 14)], fill=page.accent.tint, v="CENTER", pad=(2.5, 1, 0, 0))
    for month in range(1, 13):
        page.put(table.cell(0, month), [Line(f"{month}월", 8, INK, False, 13)], fill=page.accent.tint, v="CENTER", align="CENTER")
    for index, row in enumerate(schedule.rows, 1):
        size = 9.5 if estimate_units(row.label) < 12.5 else 8
        page.put(table.cell(index, 0), [Line(row.label, size, INK, True)], bottom=THIN, v="CENTER", pad=(2.5, 1, 0, 0))
        if row.end > row.start:
            table.merge_cells(index, row.start, index, row.end)
        for month in range(1, 13):
            if month < row.start or month > row.end:
                page.put(table.cell(index, month), bottom=THIN)
        host = page.text("", parent=page.put(table.cell(index, row.start), bottom=THIN, v="CENTER"), first=True, size=1, host=True)
        page.bar(host, 10.0 * (row.end - row.start + 1) - 0.6, page.accent.pale if row.support else page.accent.main, height=4.6)
    page.space(2)


def _photos(page: StandardDocument, photos: Sequence[Photo]) -> None:
    count = len(photos)
    width = (WIDTH - 4 * (count - 1)) / count
    height = 35.0 if count > 1 else 70.0
    table = page.grid([width if index % 2 == 0 else 4.0 for index in range(2 * count - 1)], [height, 7.5])
    for index, photo in enumerate(photos):
        cell = page.put(table.cell(0, 2 * index), [Line("" if photo.path else "사진 넣는 자리", 9, SUB)],
                        fill=None if photo.path else PALE, v="CENTER", align="CENTER")
        if photo.path:
            put_photo(page, cell, photo.path, width, height, align="LEFT")
        page.put(table.cell(1, 2 * index), [Line(photo.caption, 8.5, SUB)] if photo.caption else (), v="CENTER")
        if index:
            page.blanks(table, [(0, 2 * index - 1), (1, 2 * index - 1)])
    page.space(2)


# --- 종류별 구성 -------------------------------------------------------------------------------
def _operating_plan(content: OperatingPlan, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, bottom=12)
    page.title(content.title, one_line(content.tagline), (content.organization, content.department, content.date))
    if content.summary:
        page.body(content.summary, before=2)
    if content.metrics:
        page.figures(content.metrics)
    if content.background or content.purpose:
        page.head("배경과 목적" if content.background and content.purpose else "배경" if content.background else "목적")
        page.points([*content.background, *content.purpose])
    if content.effects:
        page.head("기대하는 점")
        page.points(content.effects)
    if content.overview:
        page.head("개요")
        page.pairs([(pair.label, pair.text) for pair in content.overview])
    if content.programs:
        page.head("세부 내용")
        page.table(content.programs)
    if content.schedule:
        page.head("일정")
        _gantt(page, content.schedule)
    _plan_end(page, content)
    return page.finish()


def _plan_end(page: StandardDocument, content: OperatingPlan) -> None:
    if content.roles:
        page.head("담당")
        page.pairs([(role.name, role.duty) for role in content.roles])
    if content.budget:
        page.head("예산")
        page.costs(content.budget)
    if content.goals:
        page.head("목표")
        page.rows([52, 38, 80], [[goal.label, goal.value, goal.note] for goal in content.goals], header=("지표", "목표", "확인 방법"))


def _review(page: StandardDocument, content: ResultReport) -> None:
    """잘된 점과 보완할 점을 나란히."""
    sides = [(name, items) for name, items in (("잘된 점", content.good), ("보완할 점", content.improve)) if items]
    if not sides:
        return
    page.head("돌아보기")
    width = WIDTH / len(sides)
    cells = [[Line(name, 10, page.accent.main, True, 16)] + [Line("•  " + text, 10, INK, False, 16, 2) for text in items]
             for name, items in sides]
    table = page.grid([width] * len(sides), [max(need(cell, width - 6) for cell in cells) + 2])
    for index, cell in enumerate(cells):
        page.put(table.cell(0, index), cell, pad=(0, 5, 0, 0))
    page.space(1)


def _result_report(content: ResultReport, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, bottom=12)
    title = one_line(content.title)
    page.title(title if "보고" in title else f"{title} 결과 보고", content.headline,
               (content.organization, content.department, content.date))
    if content.summary:
        page.body(content.summary, before=2)
    if content.metrics:
        page.figures(content.metrics)
    if content.overview:
        page.head("개요")
        page.pairs([(pair.label, pair.text) for pair in content.overview])
    if content.programs:
        page.head("한 일")
        page.table(content.programs)
    if content.achievements:
        page.head("목표와 실적")
        _achievements(page, content.achievements)
    if content.survey:
        page.head("만족도")
        _survey(page, content.survey)
    if content.budget:
        page.head("예산")
        page.costs(content.budget)
    if content.photos:
        page.head("사진")
        _photos(page, content.photos)
    _review(page, content)
    if content.actions:
        page.head("다음에 할 일")
        page.jobs(content.actions)
    return page.finish()


def _minutes(content: Minutes, color: str) -> HwpxDocument:
    page = StandardDocument(f"{content.title} 회의록", content.model_dump(), color, bottom=12, numbered=len(content.topics) > 4)
    title = one_line(content.title)
    page.title(title if title.endswith("회의록") else f"{title}록" if title.endswith("회의") else f"{title} 회의록", content.number)
    count = f" ({content.attendee_count}명)" if content.attendee_count else ""
    facts = [("일시", f"{show_date(content.date)} {content.time}"), ("장소", content.place), ("참석", content.attendees + count),
             ("불참", content.absent), ("작성", content.writer)]
    page.pairs([fact for fact in facts if fact[1]])
    for index, topic in enumerate(content.topics, 1):
        page.head(f"{index}. {topic.title}")
        page.points(topic.discussion, keep=bool(topic.decision))
        if topic.decision:
            page.space(1.5)
            page.note([Line(f"결정  {topic.decision}", 10.5, INK, True, 17)]
                      + ([Line(topic.detail, 9.5, INK, False, 15, 2)] if topic.detail else []))
        elif topic.detail:
            page.body(topic.detail)
    if content.actions:
        page.head("할 일")
        page.jobs(content.actions)
    if content.next_meeting:
        page.head("다음 회의")
        meeting = content.next_meeting
        page.body(", ".join(part for part in (show_date(meeting.when), meeting.place, meeting.topic) if part))
    if content.signatures:
        _signers(page, content.signatures)
    return page.finish()


def _signers(page: StandardDocument, names: Sequence[str]) -> None:
    """서명할 사람마다 밑줄 하나. 오른쪽에 모은다."""
    width = 46.0
    table = page.grid([WIDTH - width * len(names)] + [14.0, width - 14] * len(names), [12.0])
    page.blanks(table, [(0, 0)])
    for index, name in enumerate(names):
        page.put(table.cell(0, 1 + 2 * index), [Line(name, 9, SUB)], v="BOTTOM", align="RIGHT", pad=(0, 2, 0, 1))
        page.put(table.cell(0, 2 + 2 * index), bottom=FIELD)


# --- 신청서 ---
def _entry(page: StandardDocument, fields: Sequence[FormField]) -> None:
    """칸 이름을 칸 안 왼쪽 위에 작게 적고, 그 아래를 적는 자리로 비운다."""
    parts = {"full": 1, "half": 2, "third": 3}
    shares = [1.0 if field.type == "long" else 1 / parts[field.width] for field in fields]
    widths = [WIDTH * share for share in shares]
    if sum(widths) < WIDTH - 1:
        widths.append(WIDTH - sum(widths))
    table = page.grid(widths, [23.0 if fields[0].type == "long" else 13.0])
    for index in range(len(widths)):
        field = fields[index] if index < len(fields) else None
        lines = [Line(field.label, 8.5, SUB, False, 12)] if field else []
        lines += [Line("년          월          일", 10, INK, False, 15, 2)] if field and field.type == "date" else []
        page.put(table.cell(0, index), lines, top=FIELD, bottom=FIELD, left=FIELD, right=FIELD, pad=(2.5, 2.5, 1.3, 0.5))
        if field and field.type == "date":
            table.cell(0, index).paragraphs[1].para_pr_id_ref = page.para(leading=16.5, before=2, align="RIGHT")


def _choice(page: StandardDocument, field: FormField) -> None:
    """고를 것을 같은 너비의 칸에 놓아 위아래가 나란하다."""
    columns = 4 if len(field.options) == 4 else 3
    rows = -(-len(field.options) // columns)
    table = page.grid([WIDTH / columns] * columns, [6.4] + [7.0] * rows)
    for column in range(columns):
        edges: dict[str, Any] = {"left": FIELD if column == 0 else None, "right": FIELD if column == columns - 1 else None}
        page.put(table.cell(0, column), top=FIELD, **edges)
        for row in range(rows):
            index = row * columns + column
            text = [Line(f"[  ]  {field.options[index]}", 10, INK, False, 15)] if index < len(field.options) else []
            page.put(table.cell(row + 1, column), text, v="CENTER", pad=(2.5, 1, 0, 1), bottom=FIELD if row == rows - 1 else None, **edges)
    table.merge_cells(0, 0, 0, columns - 1)
    page.put(table.cell(0, 0), [Line(field.label, 8.5, SUB, False, 12)], top=FIELD, left=FIELD, right=FIELD, pad=(2.5, 2, 1.3, 0))


def _consent(page: StandardDocument, consent: Consent) -> None:
    page.head("개인정보 수집과 이용 동의")
    for name, text in (("모으는 정보", consent.items), ("쓰는 곳", consent.purpose), ("보관 기간", consent.period)):
        page.text(f"{name}: {text}", size=10, leading=15.5, left_mm=0)
    page.text(consent.refusal, size=9.5, color=SUB, leading=15)
    page.text("[  ]  동의합니다          [  ]  동의하지 않습니다", size=11, bold=True, leading=17, before=5, after=4)


def _application(content: Application, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, bottom=12, numbered=False)
    choices = any(field.type == "choice" for group in content.groups for field in group.fields) or content.consent
    page.title(content.title, content.program, ("고르는 곳은 [  ] 안에 √ 표시를 해 주세요.",) if choices else ())
    for group in content.groups:
        page.head(group.title)
        for row in field_rows(group.fields, {"full": 1, "half": 2, "third": 3}):
            if row[0].type == "choice":
                _choice(page, row[0])
            else:
                _entry(page, row)
        page.space(1)
    if content.consent:
        _consent(page, content.consent)
    table = page.grid([64, 56, 16, 34], [12.0, 9.0])
    page.put(table.cell(0, 0), [Line(content.statement, 10, INK, False, 15)], v="BOTTOM", pad=(0, 1, 0, 1))
    page.put(table.cell(0, 1), [Line("년        월        일", 10, INK, False, 15)], v="BOTTOM", align="CENTER", pad=(0, 0, 0, 1))
    page.put(table.cell(0, 2), [Line("신청인", 10, INK, False, 15)], v="BOTTOM", pad=(0, 0, 0, 1))
    page.put(table.cell(0, 3), [Line("(서명)", 8.5, SUB, False, 14)], v="BOTTOM", align="RIGHT", bottom=FIELD, pad=(0, 1, 0, 1))
    table.merge_cells(1, 0, 1, 3)
    page.put(table.cell(1, 0), [Line(content.recipient, 11, INK, True, 17)], v="BOTTOM")
    return page.finish()


def _event_notice(content: EventNotice, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, bottom=12, numbered=False)
    page.title(content.title, one_line(content.tagline), (content.organization,))
    if content.intro:
        page.body(content.intro, before=2)
    place = content.place + (f" ({content.place_note})" if content.place_note else "")
    big = [("일시", f"{show_date(content.date)} {content.time}"), ("장소", place), ("대상", f"{content.audience}, {content.fee}")]
    page.space(1)
    contact = content.contact
    asks = "   ".join(part for part in (contact.name, contact.phone, contact.web) if part)
    page.pairs([(name, [Line(text, 11, INK, True, 18)]) for name, text in [*big, ("문의", asks)]])
    if content.programs:
        page.head("프로그램")
        page.rows([34, 68, 36, 32], [[item.time, item.name, item.place, item.how] for item in content.programs],
                  header=("시간", "프로그램", "장소", "참여 방법"))
    if content.guides:
        page.head("안내")
        page.pairs([(guide.label, [Line(guide.title, 10, INK, True, 15.5), Line(guide.text, 9.5, INK, False, 15)])
                    for guide in content.guides])
    if content.notes:
        page.space(1)
        for note in content.notes:
            page.text("•  " + note, size=10, color=SUB, leading=16, after=1, left_mm=1.5, hanging_mm=4)
    return page.finish()


def _options(page: StandardDocument, options: Sequence[Option]) -> None:
    """대안을 열로 놓고 같은 물음에 답한 표. 제안하는 안은 옅은 바탕."""
    count = len(options)
    first = 24.0
    width = (WIDTH - first) / count
    questions = [("방식", [option.detail for option in options]), ("비용", [option.cost for option in options]),
                 ("좋은 점", [option.good for option in options]), ("아쉬운 점", [option.bad for option in options])]
    questions = [(name, texts) for name, texts in questions if any(texts)]
    table = page.grid([first] + [width] * count, [10.0] + [
        max(8.8, max(need([Line(text, 9.5, INK, False, 15)], width, (2.5, 2.5, 1.6, 1.6)) for text in texts)) for _, texts in questions])
    page.put(table.cell(0, 0), bottom=THIN)
    for row, (name, _) in enumerate(questions, 1):
        page.put(table.cell(row, 0), [Line(name, 9.5, SUB, False, 15)], bottom=THIN, v="CENTER")
    for column, option in enumerate(options, 1):
        fill = page.accent.tint if option.proposed else None
        name = option.title + (" (제안)" if option.proposed else "")
        size = fit(name, width - 5, (10.5, 9.5, 8.5))
        page.put(table.cell(0, column), [Line(name, size, page.accent.main if option.proposed else INK, True, 16)], fill=fill, seal=False,
                 bottom=THIN, v="CENTER", pad=(2.5, 2.5, 0, 0))
        for row, (_, texts) in enumerate(questions, 1):
            page.put(table.cell(row, column), [Line(texts[column - 1], 9.5, INK, False, 15)], fill=fill, seal=False, bottom=THIN,
                     v="CENTER", pad=(2.5, 2.5, 1.6, 1.6))
    page.space(2)


def _steps(page: StandardDocument, steps: Sequence[Step]) -> None:
    """때를 왼쪽에서 오른쪽으로. 가장 중요한 때만 강조색이다."""
    width = WIDTH / len(steps)
    pad = (2.5, 2.0, 1.6, 1.6)
    cells = [[Line(step.what, 9.5, INK, step.main, 15)] for step in steps]
    table = page.grid([width] * len(steps), [8.4, max(8.8, max(need(cell, width, pad) for cell in cells))])
    for index, (step, cell) in enumerate(zip(steps, cells)):
        page.put(table.cell(0, index), [Line(show_date(step.when), 9.5, page.accent.main if step.main else INK, True, 14)],
                 fill=page.accent.tint, seal=False, top=THIN, bottom=THIN, v="CENTER", pad=pad)
        page.put(table.cell(1, index), cell, bottom=THIN, pad=pad)
    page.space(2)


def _one_page_brief(content: OnePageBrief, color: str) -> HwpxDocument:
    page = StandardDocument(content.title, content.model_dump(), color, bottom=12, numbered=False)
    page.title(content.title, "", (content.organization, show_date(content.date)))
    page.space(1)
    headline = [Line(one_line(content.headline), 13, INK, True, 20)] if content.headline else []
    page.note([*headline, Line(content.conclusion, 10.5, INK, False, 17, 2 if headline else 0)])
    if content.reasons:
        page.head("필요한 까닭")
        page.points(content.reasons)
    if content.options:
        page.head("대안 비교")
        _options(page, content.options)
    if content.budget:
        page.head("예산")
        page.costs(content.budget)
    if content.schedule:
        page.head("일정")
        _steps(page, content.schedule)
    if content.decisions:
        page.head("결정할 것")
        page.points([f"{index}. {text}" for index, text in enumerate(content.decisions, 1)], "")
    return page.finish()


BUILDERS: dict[str, Callable[[Any, str], HwpxDocument]] = {
    "operating_plan": _operating_plan, "result_report": _result_report, "minutes": _minutes,
    "application": _application, "event_notice": _event_notice, "one_page_brief": _one_page_brief,
}
