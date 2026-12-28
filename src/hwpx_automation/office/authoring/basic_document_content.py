# SPDX-License-Identifier: Apache-2.0
"""기본 양식 여섯 가지의 내용 틀: 무엇을 적는지만 정하고 모양은 정하지 않는다.

같은 내용으로 기본형(:mod:`.basic_document_standard`)과 디자인형(:mod:`.basic_document_design`)을
모두 만든다. 필드의 ``description`` 은 내용 틀의 안내 글로도 쓰인다. 안내 글이 그대로 남은 내용은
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
    colors: tuple[str, str]  # 기본형, 디자인형의 기본 색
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


# --- 두 모양이 함께 쓰는 표기 ------------------------------------------------------------------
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
