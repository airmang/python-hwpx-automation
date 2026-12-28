# SPDX-License-Identifier: Apache-2.0
"""기본 양식 여섯 가지의 내용 틀: 무엇을 적는지만 정하고 모양은 정하지 않는다.

같은 내용으로 기본형(:mod:`.basic_document_standard`), 디자인형(:mod:`.basic_document_design`),
공공기관형(:mod:`.basic_document_public`)을 모두 만든다. 필드의 ``description`` 은 내용 틀의 안내 글로도 쓰인다. 안내 글이 그대로 남은 내용은
받지 않으므로, 채우지 않은 칸이 문서에 나가지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
from typing import Annotated, Any, Iterator, Literal, Mapping, Sequence, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StringConstraints, ValidationError, model_validator

from .report_design import load_design_image

class BasicDocumentError(ValueError):
    """The kind, look, colour or content of a basic document is not usable. ``problems`` lists each one."""

    def __init__(self, message: str, problems: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.problems = tuple(problems) or (message,)


T12 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)]
T24 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)]
T40 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
T80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
T200 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
T500 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Won = Annotated[StrictInt, Field(ge=0)]
Count = Annotated[StrictInt, Field(ge=0)]
Cell = Union[Annotated[str, Field(max_length=200)], StrictInt, Annotated[StrictFloat, Field(allow_inf_nan=False)]]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Metric(_Model):
    label: T24 = Field(description="숫자의 이름")
    value: T12 = Field(description="숫자")
    unit: Annotated[str, Field(max_length=8)] = Field("", description="단위")
    note: Annotated[str, Field(max_length=40)] = Field("", description="기준이나 비교")


class Pair(_Model):
    label: T24 = Field(description="항목")
    text: T200 = Field(description="내용")


class Table(_Model):
    """열은 다섯까지. 값이 모두 숫자인 열은 오른쪽에 맞춘다."""

    header: Annotated[list[T24], Field(min_length=2, max_length=5)] = Field(description="열 이름")
    rows: Annotated[list[list[Cell]], Field(min_length=1, max_length=20)] = Field(description="칸 내용")
    total: Annotated[list[Cell], Field(max_length=5)] | None = Field(None, description="합계 줄")

    @model_validator(mode="after")
    def _rectangular(self) -> "Table":
        if any(len(row) != len(self.header) for row in [*self.rows, *([self.total] if self.total else [])]):
            raise ValueError("줄마다 칸 수가 header와 같아야 합니다")
        return self


class Cost(_Model):
    label: T40 = Field(description="비목")
    basis: Annotated[str, Field(max_length=100)] = Field("", description="산출 근거")
    amount: Won = Field(description="계획액(원)")


class Spending(Cost):
    spent: Won = Field(description="집행액(원)")


class Task(_Model):
    task: T80 = Field(description="할 일")
    owner: T24 = Field(description="담당")
    due: T24 = Field(description="기한")


# --- 운영 계획서 -------------------------------------------------------------------------------
class ScheduleRow(_Model):
    label: T24 = Field(description="추진 과제")
    start: Annotated[StrictInt, Field(ge=1, le=12)] = Field(description="시작하는 달")
    end: Annotated[StrictInt, Field(ge=1, le=12)] = Field(description="끝나는 달")
    support: bool = Field(False, description="뒷받침하는 일이면 true (옅은 색)")

    @model_validator(mode="after")
    def _period(self) -> "ScheduleRow":
        if self.start > self.end:
            raise ValueError("start는 end보다 늦을 수 없습니다")
        return self


class Schedule(_Model):
    year: Annotated[StrictInt, Field(ge=1900, le=2999)] = Field(description="연도")
    rows: Annotated[list[ScheduleRow], Field(min_length=1, max_length=10)]


class Role(_Model):
    name: T24 = Field(description="맡은 사람이나 부서")
    duty: T200 = Field(description="역할")


class Goal(_Model):
    label: T24 = Field(description="성과 지표")
    value: T12 = Field(description="목표값")
    note: Annotated[str, Field(max_length=60)] = Field("", description="확인 방법")


class OperatingPlan(_Model):
    title: T80 = Field(description="계획의 제목")
    tagline: Annotated[str, Field(max_length=60)] = Field("", description="제목 아래 한 줄")
    organization: T40 = Field(description="기관 이름")
    department: Annotated[str, Field(max_length=40)] = Field("", description="부서 이름")
    date: T24 = Field(description="작성 시기")
    summary: T500 | None = Field(None, description="추진 요지 한두 문장")
    metrics: Annotated[list[Metric], Field(max_length=3)] = Field(default_factory=list)
    background: Annotated[list[T200], Field(max_length=6)] = Field(default_factory=list, description="추진 배경")
    purpose: Annotated[list[T200], Field(max_length=6)] = Field(default_factory=list, description="운영 목적")
    overview: Annotated[list[Pair], Field(max_length=10)] = Field(default_factory=list)
    programs: Table | None = None
    schedule: Schedule | None = None
    roles: Annotated[list[Role], Field(max_length=10)] = Field(default_factory=list)
    budget: Annotated[list[Cost], Field(max_length=15)] = Field(default_factory=list)
    goals: Annotated[list[Goal], Field(max_length=4)] = Field(default_factory=list)
    effects: Annotated[list[T200], Field(max_length=6)] = Field(default_factory=list, description="기대 효과")


# --- 결과 보고서 -------------------------------------------------------------------------------
class Achievement(_Model):
    label: T24 = Field(description="비교할 항목")
    target: Annotated[StrictInt, Field(gt=0)] = Field(description="목표")
    actual: Count = Field(description="실적")


class Achievements(_Model):
    title: T40 = Field(description="무엇을 비교하는지")
    unit: T12 = Field(description="단위")
    items: Annotated[list[Achievement], Field(min_length=1, max_length=6)]


class Answers(_Model):
    label: T40 = Field(description="설문 문항")
    counts: Annotated[list[Count], Field(min_length=2, max_length=5)] = Field(description="답별 응답 수, scale 순서")

    @model_validator(mode="after")
    def _someone_answered(self) -> "Answers":
        if not sum(self.counts):
            raise ValueError("응답 수의 합이 0입니다")
        return self


class Survey(_Model):
    scale: Annotated[list[T12], Field(min_length=2, max_length=5)] = Field(description="낮은 답부터 높은 답까지")
    items: Annotated[list[Answers], Field(min_length=1, max_length=6)]

    @model_validator(mode="after")
    def _one_count_per_answer(self) -> "Survey":
        if any(len(item.counts) != len(self.scale) for item in self.items):
            raise ValueError("문항마다 counts의 수가 scale과 같아야 합니다")
        return self


class Photo(_Model):
    path: Annotated[str, Field(max_length=1024)] = Field("", description="사진 파일. 비우면 사진 넣는 자리를 둔다")
    caption: Annotated[str, Field(max_length=40)] = Field("", description="사진 설명")


class ResultReport(_Model):
    title: T80 = Field(description="보고서 제목")
    headline: Annotated[str, Field(max_length=60)] = Field("", description="가장 중요한 결과 한 줄")
    organization: T40 = Field(description="기관 이름")
    department: Annotated[str, Field(max_length=40)] = Field("", description="부서 이름")
    date: T24 = Field(description="작성 시기")
    summary: T500 | None = Field(None, description="결과 요약 두세 문장")
    metrics: Annotated[list[Metric], Field(max_length=4)] = Field(default_factory=list)
    overview: Annotated[list[Pair], Field(max_length=10)] = Field(default_factory=list)
    programs: Table | None = None
    achievements: Achievements | None = None
    survey: Survey | None = None
    budget: Annotated[list[Spending], Field(max_length=15)] = Field(default_factory=list)
    photos: Annotated[list[Photo], Field(max_length=3)] = Field(default_factory=list)
    good: Annotated[list[T200], Field(max_length=6)] = Field(default_factory=list, description="잘된 점")
    improve: Annotated[list[T200], Field(max_length=6)] = Field(default_factory=list, description="보완할 점")
    actions: Annotated[list[Task], Field(max_length=10)] = Field(default_factory=list)


# --- 회의록 ------------------------------------------------------------------------------------
class Topic(_Model):
    title: T40 = Field(description="안건")
    discussion: Annotated[list[T200], Field(min_length=1, max_length=8)] = Field(description="나온 의견")
    decision: Annotated[str, Field(max_length=60)] = Field("", description="결정한 것 한 줄")
    detail: Annotated[str, Field(max_length=200)] = Field("", description="결정의 자세한 내용")


class NextMeeting(_Model):
    when: T40 = Field(description="다음 회의 일시")
    place: Annotated[str, Field(max_length=40)] = Field("", description="다음 회의 장소")
    topic: Annotated[str, Field(max_length=80)] = Field("", description="다음 회의에서 다룰 것")


class Minutes(_Model):
    title: T80 = Field(description="회의 이름")
    number: Annotated[str, Field(max_length=12)] = Field("", description="회차")
    date: T24 = Field(description="날짜 (YYYY-MM-DD)")
    time: T24 = Field(description="시간")
    place: T40 = Field(description="장소")
    attendees: T200 = Field(description="참석한 사람")
    attendee_count: Annotated[StrictInt, Field(gt=0)] | None = Field(None, description="참석 인원")
    absent: Annotated[str, Field(max_length=100)] = Field("", description="불참한 사람")
    writer: T24 = Field(description="작성한 사람")
    topics: Annotated[list[Topic], Field(min_length=1, max_length=10)]
    actions: Annotated[list[Task], Field(max_length=15)] = Field(default_factory=list)
    next_meeting: NextMeeting | None = None
    signatures: Annotated[list[T12], Field(max_length=3)] = Field(default_factory=list, description="서명 칸 이름")


# --- 신청서 ------------------------------------------------------------------------------------
class FormField(_Model):
    """``choice`` 는 고르는 칸, ``long`` 은 여러 줄로 적는 칸, ``date`` 는 년·월·일을 적는 칸."""

    label: T24 = Field(description="칸 이름")
    type: Literal["text", "date", "long", "choice"] = "text"
    width: Literal["full", "half", "third"] = "half"
    options: Annotated[list[T24], Field(max_length=9)] = Field(default_factory=list, description="고를 것")

    @model_validator(mode="after")
    def _options_go_with_choice(self) -> "FormField":
        if (self.type == "choice") != bool(self.options):
            raise ValueError("options는 type이 choice인 칸에만, 하나 이상 적습니다")
        return self


class FormGroup(_Model):
    title: T24 = Field(description="칸 묶음의 이름")
    fields: Annotated[list[FormField], Field(min_length=1, max_length=16)]


class Consent(_Model):
    items: T200 = Field(description="받는 개인정보")
    purpose: T80 = Field(description="쓰는 목적")
    period: T40 = Field(description="보관 기간")
    refusal: T200 = Field(description="동의하지 않을 때의 안내")


class Application(_Model):
    title: T40 = Field(description="신청서 이름")
    program: Annotated[str, Field(max_length=40)] = Field("", description="무엇을 신청하는지")
    recipient: T40 = Field(description="받는 곳 (○○장 귀하)")
    groups: Annotated[list[FormGroup], Field(min_length=1, max_length=4)]
    consent: Consent | None = None
    statement: T80 = Field("위와 같이 신청합니다.", description="신청 문구")


# --- 행사 안내문 -------------------------------------------------------------------------------
class Program(_Model):
    time: T24 = Field(description="시간")
    name: T40 = Field(description="프로그램")
    place: Annotated[str, Field(max_length=24)] = Field("", description="장소")
    how: Annotated[str, Field(max_length=24)] = Field("", description="참여 방법")


class Guide(_Model):
    label: T12 = Field(description="안내 갈래")
    title: T24 = Field(description="핵심 한마디")
    text: T80 = Field(description="자세한 안내")


class Contact(_Model):
    name: T24 = Field(description="문의처")
    phone: T24 = Field(description="전화번호")
    web: Annotated[str, Field(max_length=60)] = Field("", description="누리집 주소")


class EventNotice(_Model):
    title: T40 = Field(description="행사 이름")
    tagline: Annotated[str, Field(max_length=60)] = Field("", description="초대하는 말")
    organization: T40 = Field(description="여는 곳")
    date: T24 = Field(description="날짜 (YYYY-MM-DD)")
    time: T24 = Field(description="시간")
    place: T24 = Field(description="장소")
    place_note: Annotated[str, Field(max_length=30)] = Field("", description="장소에 덧붙일 말")
    audience: T24 = Field(description="올 수 있는 사람")
    fee: T24 = Field(description="참가비")
    intro: T200 | None = Field(None, description="행사를 소개하는 글")
    programs: Annotated[list[Program], Field(max_length=8)] = Field(default_factory=list)
    guides: Annotated[list[Guide], Field(max_length=3)] = Field(default_factory=list)
    notes: Annotated[list[T80], Field(max_length=5)] = Field(default_factory=list, description="알려 드릴 것")
    contact: Contact


# --- 1쪽 요약 보고 -----------------------------------------------------------------------------
class Option(_Model):
    title: T24 = Field(description="대안 이름")
    cost: T24 = Field(description="드는 돈")
    detail: Annotated[str, Field(max_length=30)] = Field("", description="운영 방식")
    good: Annotated[str, Field(max_length=30)] = Field("", description="좋은 점")
    bad: Annotated[str, Field(max_length=30)] = Field("", description="아쉬운 점")
    proposed: bool = Field(False, description="제안하는 안이면 true")


class Step(_Model):
    when: T12 = Field(description="시기")
    what: T40 = Field(description="할 일")
    main: bool = Field(False, description="가장 중요한 때면 true")


class OnePageBrief(_Model):
    title: T80 = Field(description="보고 제목")
    headline: Annotated[str, Field(max_length=60)] = Field("", description="결론을 그대로 적은 큰 제목")
    organization: T40 = Field(description="보고하는 부서")
    date: T24 = Field(description="날짜 (YYYY-MM-DD)")
    conclusion: T200 = Field(description="결론 한두 문장")
    reasons: Annotated[list[T200], Field(max_length=4)] = Field(default_factory=list, description="필요한 까닭")
    options: Annotated[list[Option], Field(max_length=3)] = Field(default_factory=list)
    budget: Annotated[list[Cost], Field(max_length=6)] = Field(default_factory=list)
    schedule: Annotated[list[Step], Field(max_length=5)] = Field(default_factory=list)
    decisions: Annotated[list[T40], Field(max_length=4)] = Field(default_factory=list, description="결정이 필요한 것")

    @model_validator(mode="after")
    def _compares_something(self) -> "OnePageBrief":
        if len(self.options) == 1:
            raise ValueError("대안은 둘 이상이어야 견줄 수 있습니다")
        if sum(option.proposed for option in self.options) > 1:
            raise ValueError("proposed는 한 대안에만 true로 적습니다")
        return self


@dataclass(frozen=True, slots=True)
class DocumentKind:
    key: str
    name: str
    use: str
    model: type[_Model]
    colors: tuple[str, str]  # 기본형과 공공기관형의 기본 색, 디자인형의 기본 색
    pages: int | None  # 이 쪽수를 넘으면 알린다
    look: str = "standard"  # 이 양식에 권하는 모양


KINDS = {kind.key: kind for kind in (
    DocumentKind("operating_plan", "운영 계획서", "한 해 사업이나 프로그램의 배경, 내용, 일정, 예산을 정할 때",
                 OperatingPlan, ("blue", "blue"), None),
    DocumentKind("result_report", "결과 보고서", "행사나 사업을 마치고 실적, 만족도, 집행액, 개선할 점을 알릴 때",
                 ResultReport, ("green", "green"), None),
    DocumentKind("minutes", "회의록", "회의에서 나온 의견, 결정한 것, 할 일을 남길 때", Minutes, ("ink", "orange"), None),
    DocumentKind("application", "신청서", "이름, 연락처, 고를 것, 개인정보 동의와 서명을 받을 때",
                 Application, ("blue", "blue"), 1),
    DocumentKind("event_notice", "행사 안내문", "행사의 때, 곳, 프로그램, 신청 방법을 알릴 때",
                 EventNotice, ("orange", "orange"), 1, "design"),
    DocumentKind("one_page_brief", "1쪽 요약 보고", "결론, 대안 비교, 예산, 일정을 한 쪽에 담아 결정을 받을 때",
                 OnePageBrief, ("violet", "violet"), 1),
)}


def find_kind(name: str) -> DocumentKind:
    """*name* 은 키(``minutes``)나 이름(``회의록``). 이름의 띄어쓰기는 보지 않는다."""
    wanted = re.sub(r"[\s_-]", "", str(name)).lower()
    for kind in KINDS.values():
        if wanted in {kind.key.replace("_", ""), kind.name.replace(" ", "")}:
            return kind
    known = ", ".join(f"{kind.key}({kind.name})" for kind in KINDS.values())
    raise BasicDocumentError(f"모르는 양식 {name!r}. 쓸 수 있는 양식: {known}")


# --- 내용 틀 -----------------------------------------------------------------------------------
def _hint(description: str | None) -> str:
    return f"<{description or '내용'}>"


def _blank(annotation: Any, description: str | None) -> Any:
    """The value a frame shows for one field: its hint as text, zero for a number, one item for a list."""
    if get_origin(annotation) is Annotated:
        return _blank(get_args(annotation)[0], description)
    if isinstance(annotation, type) and issubclass(annotation, _Model):
        return {name: _blank_field(name, field) for name, field in annotation.model_fields.items()}
    choices = [item for item in get_args(annotation) if item is not type(None)]
    if get_origin(annotation) is list:
        return [_blank(choices[0], description)]
    if get_origin(annotation) is Literal or not choices:
        return choices[0] if choices else {int: 0, bool: False}.get(annotation, _hint(description))
    return _blank(choices[0], description)


def _blank_field(name: str, field: Any) -> Any:
    if name in {"start", "end"}:
        return 1
    if field.annotation is bool or get_origin(field.annotation) is Literal or (name == "options" and "고를" in (field.description or "")):
        return field.get_default(call_default_factory=True)
    return _blank(field.annotation, field.description)


def content_frame(kind: DocumentKind) -> dict[str, Any]:
    """빈 내용 틀. 글자 칸에는 무엇을 적을지가 ``<…>`` 로 들어 있다."""
    frame: dict[str, Any] = _blank(kind.model, None)
    return frame


def _strings(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, Mapping):
        for key, item in value.items():
            yield from _strings(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from _strings(item, f"{path}[{index}]")


def _where(location: tuple[Any, ...]) -> str:
    text = "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in location)
    return text.lstrip(".") or "content"


_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def check_content(kind: DocumentKind, content: Any) -> Any:
    """*content* 를 *kind* 의 모델로 바꾼다. 잘못된 칸을 모두 모아 한 번에 알린다."""
    if not isinstance(content, Mapping):
        raise BasicDocumentError(f"{kind.name}의 내용은 JSON 객체여야 합니다")
    hints = {text for _, text in _strings(content_frame(kind)) if text.startswith("<")}
    problems = [f"{path}: 아직 채우지 않은 칸입니다 {text}" for path, text in _strings(content) if text.strip() in hints]
    problems += [f"{path}: 제어 문자는 쓸 수 없습니다" for path, text in _strings(content) if _CONTROL.search(text)]
    try:
        checked = kind.model.model_validate(dict(content))
    except ValidationError as error:
        problems += [f"{_where(item['loc'])}: {item['msg'].removeprefix('Value error, ')}" for item in error.errors()]
    else:
        problems += _photo_problems(getattr(checked, "photos", ()))
    if problems:
        raise BasicDocumentError(f"{kind.name}의 내용을 고쳐 주세요. " + "; ".join(problems), problems)
    return checked


def _photo_problems(photos: Sequence[Photo]) -> list[str]:
    problems = []
    for index, photo in enumerate(photos):
        try:
            if photo.path:
                load_design_image(photo.path)
        except Exception as error:  # noqa: BLE001 - 없거나, 작업 폴더 밖이거나, 그림이 아니다
            problems.append(f"photos[{index}].path: {photo.path}: {error}")
    return problems


# --- 세 모양이 함께 쓰는 표기 ------------------------------------------------------------------
def as_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        return None


def weekday(day: date) -> str:
    return "월화수목금토일"[day.weekday()]


def show_date(text: str) -> str:
    """``2027-01-14`` 는 ``2027. 1. 14.(목)`` 으로, 다른 글은 그대로."""
    day = as_date(text)
    return f"{day.year}. {day.month}. {day.day}.({weekday(day)})" if day else text


def one_line(text: str) -> str:
    return " ".join(text.split())


def money_unit(amounts: Sequence[int]) -> tuple[int, str]:
    """모든 금액이 나누어떨어지는 가장 큰 단위. 반올림해서 합계가 어긋나는 일이 없다."""
    for size, name in ((10000, "만 원"), (1000, "천 원")):
        if all(amount % size == 0 for amount in amounts):
            return size, name
    return 1, "원"


_NUMERIC = re.compile(r"[+\-−△▲▽▼]?\d[\d,.]*\s*\D{0,3}")


def cell_text(value: Any) -> str:
    return value if isinstance(value, str) else f"{value:,}"


def right_columns(table: Table) -> tuple[int, ...]:
    """값이 모두 숫자(뒤에 짧은 단위가 붙어도)인 열."""
    rows = [*table.rows, *([table.total] if table.total else [])]
    found = []
    for column in range(1, len(table.header)):
        values = [cell_text(row[column]) for row in rows if cell_text(row[column]).strip()]
        if values and all(_NUMERIC.fullmatch(value) for value in values):
            found.append(column)
    return tuple(found)


def field_rows(fields: Sequence[FormField], per_row: Mapping[str, int]) -> list[list[FormField]]:
    """칸을 줄로 묶는다. ``choice`` 와 ``long`` 은 늘 한 줄을 다 쓴다."""
    rows: list[list[FormField]] = []
    room = 0.0
    for field in fields:
        share = 1.0 if field.type in {"choice", "long"} else 1 / per_row[field.width]
        if share > room + 1e-9 or not rows:
            rows.append([])
            room = 1.0
        rows[-1].append(field)
        room -= share
    return rows


# --- 완성 예시 ---------------------------------------------------------------------------------
# 양식마다 하나씩. 기관, 행사, 수치는 모두 지어낸 것이다.
SAMPLES: dict[str, dict[str, Any]] = {
    "operating_plan": {
        "title": "디지털 배움터\n운영 계획",
        "tagline": "누구나 디지털 기기를 스스로 쓰는 도시",
        "organization": "한빛시 평생학습관", "department": "평생학습팀", "date": "2027. 1.",
        "summary": "시민 480명에게 24개 강좌를 열어, 일상에서 디지털 기기를 스스로 쓰는 힘을 기릅니다.",
        "metrics": [{"label": "모집하는 시민", "value": "480", "unit": "명"},
                    {"label": "기초·생활·심화 세 과정", "value": "24", "unit": "강좌"},
                    {"label": "한 해 예산", "value": "4,800", "unit": "만 원"}],
        "background": ["비대면 민원과 무인 주문기가 늘어 디지털 교육 수요가 커졌습니다.", "2026년에는 강좌 대기자도 생겼습니다."],
        "purpose": ["배우는 사람의 출발점에 맞춘 과정을 가까운 곳에서 엽니다."],
        "overview": [{"label": "기간", "text": "2027. 3. ~ 12. (10개월)"}, {"label": "장소", "text": "본관과 분관 2곳"},
                     {"label": "방법", "text": "강좌당 10회, 회당 2시간 대면 수업"},
                     {"label": "인력", "text": "강좌마다 주강사 1명, 보조강사 1명"}],
        "programs": {"header": ["과정", "배우는 내용", "강좌", "정원"],
                     "rows": [["기초", "스마트폰 조작, 문자와 사진, 무선 인터넷", 10, "200명"],
                              ["생활", "무인 주문기, 모바일 민원, 병원 예약", 8, "160명"],
                              ["심화", "문서 작성, 사진·영상 편집, 생성형 AI", 6, "120명"]],
                     "total": ["합계", "", 24, "480명"]},
        "schedule": {"year": 2027, "rows": [{"label": "강사 모집·교육", "start": 1, "end": 2},
                                            {"label": "수강생 모집", "start": 2, "end": 8, "support": True},
                                            {"label": "상반기 강좌", "start": 3, "end": 7},
                                            {"label": "하반기 강좌", "start": 9, "end": 12},
                                            {"label": "만족도 조사·정리", "start": 11, "end": 12, "support": True}]},
        "roles": [{"name": "평생학습관장", "duty": "운영 방향 결정, 예산 승인"},
                  {"name": "평생학습팀", "duty": "강좌 편성, 수강생 모집, 강사 관리"},
                  {"name": "본관·분관 담당", "duty": "강의실과 기기 준비, 출결과 안전 관리"}],
        "budget": [{"label": "강사료", "basis": "24강좌 × 10회 × 120,000원", "amount": 28800000},
                   {"label": "보조강사 수당", "basis": "24강좌 × 10회 × 40,000원", "amount": 9600000},
                   {"label": "교재비", "basis": "480명 × 15,000원", "amount": 7200000},
                   {"label": "홍보비", "basis": "안내지와 현수막 제작", "amount": 2400000}],
        "goals": [{"label": "수료율", "value": "80%", "note": "10회 중 8회 이상 참여한 비율"},
                  {"label": "만족도", "value": "4.3점", "note": "마지막 회 설문, 5점 만점"}],
    },
    "result_report": {
        "title": "시민 독서 축제", "headline": "목표보다 240명 더 왔습니다",
        "organization": "한빛시 평생학습관", "department": "독서문화팀", "date": "2026. 11.",
        "summary": "참가자가 목표보다 240명 많았고, 만족도 조사에서 90.0%가 만족한다고 답했다. "
                   "청소년 참여는 목표에 미치지 못해 내년에 보완이 필요하다.",
        "metrics": [{"label": "참가자", "value": "1,240", "unit": "명", "note": "목표 1,000명의 124%"},
                    {"label": "만족 응답", "value": "90.0", "unit": "%", "note": "응답 300명"},
                    {"label": "예산 집행률", "value": "96.0", "unit": "%", "note": "60만 원 남음"},
                    {"label": "프로그램", "value": "18", "unit": "개", "note": "강연 8개, 체험 10개"}],
        "overview": [{"label": "일시", "text": "2026. 10. 24.(토) 10:00~17:00"},
                     {"label": "장소", "text": "평생학습관 앞마당, 강당"}, {"label": "대상", "text": "한빛시민 누구나"}],
        "programs": {"header": ["이름", "내용", "참가"],
                     "rows": [["작가와의 만남", "작가 8명의 강연과 질의응답", "430명"],
                              ["책 체험 마당", "책 만들기, 그림책 놀이 등 10종", "610명"],
                              ["책 나눔 장터", "읽은 책 교환과 기증", "200명"]],
                     "total": ["합계", "", "1,240명"]},
        "achievements": {"title": "누가 왔나", "unit": "명",
                         "items": [{"label": "어린이", "target": 400, "actual": 520},
                                   {"label": "청소년", "target": 200, "actual": 180},
                                   {"label": "성인", "target": 400, "actual": 540}]},
        "survey": {"scale": ["매우 불만", "불만", "보통", "만족", "매우 만족"],
                   "items": [{"label": "행사 전반", "counts": [4, 6, 20, 90, 180]},
                             {"label": "안내와 이동 동선", "counts": [8, 22, 60, 120, 90]}]},
        "budget": [{"label": "무대·부스", "basis": "무대 1식, 부스 10동", "amount": 6000000, "spent": 5900000},
                   {"label": "강연료", "basis": "8명 × 500,000원", "amount": 4000000, "spent": 4000000},
                   {"label": "운영 인력", "basis": "30명 × 100,000원", "amount": 3000000, "spent": 2850000},
                   {"label": "홍보물", "basis": "포스터와 현수막", "amount": 2000000, "spent": 1650000}],
        "photos": [{"caption": "작가와의 만남"}, {"caption": "책 체험 마당"}, {"caption": "책 나눔 장터"}],
        "good": ["가족 단위 참여가 많았습니다.", "강연장을 나눠 대기를 줄였습니다."],
        "improve": ["청소년 참가가 적었습니다.", "안내 표지가 부족했습니다."],
        "actions": [{"task": "청소년 기획단을 꾸려 프로그램을 함께 기획", "owner": "독서문화팀", "due": "2027. 3."},
                    {"task": "입구와 갈림길에 안내판과 안내 인력 배치", "owner": "시설관리팀", "due": "2027. 9."}],
    },
    "minutes": {
        "title": "디지털 배움터 운영 준비", "number": "1차",
        "date": "2027-01-14", "time": "14:00~15:30", "place": "평생학습관 2층 회의실",
        "attendees": "평생학습팀장, 강좌 담당, 홍보 담당, 분관 담당 2명", "attendee_count": 5, "absent": "시설 담당", "writer": "강좌 담당",
        "topics": [
            {"title": "강좌 편성과 장소",
             "discussion": ["기초 과정을 먼저 열고 생활 과정은 5월에 시작하자는 의견이 나왔다.",
                            "분관은 강의실이 한 곳뿐이라 같은 시간에 두 강좌를 열기 어렵다."],
             "decision": "상반기에 10개 강좌를 연다", "detail": "기초 6개, 생활 4개. 분관은 오전과 오후로 나누어 운영한다."},
            {"title": "수강생 모집",
             "discussion": ["온라인 신청이 어려운 시민을 위해 전화와 방문 신청이 필요하다.",
                            "지난해 대기자에게 먼저 안내하자는 의견이 나왔다."],
             "decision": "신청 길을 세 가지로 넓힌다", "detail": "온라인, 전화, 방문. 지난해 대기자에게는 모집 3일 전에 문자로 알린다."}],
        "actions": [{"task": "상반기 강좌 시간표 확정", "owner": "강좌 담당", "due": "1. 22.(금)"},
                    {"task": "분관 강의실 시간 조정", "owner": "분관 담당", "due": "1. 22.(금)"},
                    {"task": "모집 안내문과 신청서 준비", "owner": "홍보 담당", "due": "1. 29.(금)"}],
        "next_meeting": {"when": "2. 4.(목) 14:00", "place": "평생학습관 2층 회의실", "topic": "모집 준비 상황 점검"},
        "signatures": ["작성", "확인"],
    },
    "application": {
        "title": "참가 신청서", "program": "디지털 배움터 2027", "recipient": "한빛시 평생학습관장 귀하",
        "groups": [
            {"title": "신청하는 분", "fields": [
                {"label": "성명"}, {"label": "생년월일", "type": "date"}, {"label": "전화번호"}, {"label": "전자우편"},
                {"label": "주소", "width": "full"}, {"label": "비상 연락할 분", "width": "third"},
                {"label": "관계", "width": "third"}, {"label": "비상 전화번호", "width": "third"}]},
            {"title": "듣고 싶은 강좌", "fields": [
                {"label": "과정", "type": "choice", "options": ["기초", "생활", "심화"]},
                {"label": "장소", "type": "choice", "options": ["본관", "동부 분관", "서부 분관"]},
                {"label": "시간", "type": "choice", "options": ["평일 오전", "평일 오후", "토요일 오전"]},
                {"label": "신청 이유", "type": "long"}]}],
        "consent": {"items": "성명, 생년월일, 전화번호, 전자우편, 주소, 비상 연락처", "purpose": "참가자 선정과 안내",
                    "period": "과정이 끝난 뒤 1년", "refusal": "동의하지 않을 수 있으며, 이 경우 참가가 제한될 수 있습니다."},
        "statement": "위와 같이 참가를 신청합니다.",
    },
    "event_notice": {
        "title": "가족\n책 축제", "tagline": "책과 함께 걷는 토요일,\n온 가족을 초대합니다", "organization": "한빛시 평생학습관",
        "date": "2027-04-17", "time": "10:00~16:00", "place": "평생학습관 앞마당", "place_note": "비가 오면 1층 강당",
        "audience": "한빛시민 누구나", "fee": "참가비 없음",
        "intro": "새봄을 맞아 가족이 함께 책을 읽고 즐기는 자리를 마련했습니다. 작가를 만나고, 나만의 책을 만들고, "
                 "다 읽은 책을 이웃과 나누어 보세요.",
        "programs": [{"time": "10:00", "name": "여는 마당", "place": "앞마당 무대", "how": "누구나"},
                     {"time": "10:30", "name": "그림책 작가와의 만남", "place": "1층 강당", "how": "신청 80명"},
                     {"time": "13:00", "name": "나만의 책 만들기", "place": "체험 천막", "how": "신청 60명"},
                     {"time": "종일", "name": "책 나눔 장터와 야외 책방", "place": "앞마당", "how": "누구나"}],
        "guides": [{"label": "신청", "title": "3. 22. ~ 4. 9.", "text": "누리집이나 전화로 받고 결과는 문자로 알립니다."},
                   {"label": "준비물", "title": "나눌 책 10권까지", "text": "한 가족이 책 10권까지 가져와 바꿀 수 있습니다."},
                   {"label": "오는 길", "title": "대중교통으로", "text": "주차 공간이 넉넉하지 않습니다."}],
        "notes": ["행사 사진이 소식지에 실릴 수 있습니다. 원하지 않으면 안내소에 말씀해 주세요."],
        "contact": {"name": "독서문화팀", "phone": "000-000-0000", "web": "www.example.kr"},
    },
    "one_page_brief": {
        "title": "분관 야간 운영 시범 실시 검토", "headline": "동부 분관을 석 달간\n밤 9시까지 엽니다",
        "organization": "평생학습팀", "date": "2027-01-18",
        "conclusion": "화·목 주 2회 시범 운영하고, 7월에 계속할지 정합니다.",
        "reasons": ["평일 낮에 오기 어려운 직장인의 이용 요청이 이어지고 있습니다.",
                    "모든 분관이 18시에 닫아 퇴근 뒤 갈 수 있는 곳이 없습니다."],
        "options": [{"title": "주 2회 시범 운영", "cost": "624만 원", "detail": "화·목 21시까지", "good": "적은 비용",
                     "bad": "요일 제한", "proposed": True},
                    {"title": "매일 야간 운영", "cost": "1,560만 원", "detail": "평일 21시까지", "good": "넓은 이용 기회",
                     "bad": "큰 비용"},
                    {"title": "현행 유지", "cost": "0원", "detail": "18시 종료", "good": "비용 없음", "bad": "남는 이용 요청"}],
        "budget": [{"label": "운영 인력", "basis": "2명 × 26일 × 3시간 × 30,000원", "amount": 4680000},
                   {"label": "냉난방·전기", "basis": "26일 × 60,000원", "amount": 1560000}],
        "schedule": [{"when": "2월", "what": "운영안, 인력 모집"}, {"when": "3월", "what": "안내, 시설 점검"},
                     {"when": "4~6월", "what": "시범 운영, 집계", "main": True}, {"when": "7월", "what": "보고, 지속 결정"}],
        "decisions": ["시범 운영 실시", "예산 624만 원", "동부 분관 확정"],
    },
}
