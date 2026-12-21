# SPDX-License-Identifier: Apache-2.0
"""Bounded model questions and lossless structure for LocalTask. No files or I/O."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

Model = Callable[[str, dict[str, Any]], str]
Record = dict[str, str]
Rows = dict[str, list[Record]]
Layout = dict[str, tuple[str, ...]]
_STRING = {"type": "string"}


class ProfiledModel:
    """Settings shared by the input pipeline and local model clients."""

    def __call__(self, prompt: str, schema: dict[str, Any]) -> str:
        raise NotImplementedError

    @property
    def profiles(self) -> tuple[str, str]:
        raise NotImplementedError

    def calibration_info(self) -> dict[str, Any] | None:
        return None


class Stop(ValueError):
    """An expected refusal. Never return the usable subset of a bad response."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def text(value: Any) -> bool:
    from ._local_edit import _valid_run_text

    return (
        isinstance(value, str) and bool(value) and value == value.strip()
        and _valid_run_text(value) and len(value.splitlines()) == 1 and "\t" not in value
    )


def names(items: Sequence[str]) -> tuple[str, ...]:
    if isinstance(items, str) or not isinstance(items, Sequence):
        raise TypeError("expected a list or tuple of field names")
    keys = tuple(items)
    if not all(text(k) for k in keys) or len(set(keys)) != len(keys):
        raise ValueError("expected distinct nonempty field names")
    return keys


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _object(props: dict[str, Any], *, require_all: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if require_all:
        result["required"] = list(props)
    return result


def _question(model: Model | None, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
    from ._local_edit import _unique_keys

    if model is None:
        raise Stop("MODEL_REQUIRED", "메모를 해석하거나 다른 이름을 연결하려면 모델이 필요합니다.")
    reply = model(prompt, schema)
    if not isinstance(reply, str) or len(reply) > 200_000:
        raise Stop("INVALID_REPLY", "완전한 JSON 응답이 필요합니다.")
    try:
        result = json.loads(reply, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as exc:
        raise Stop("INVALID_JSON", "중복 없는 JSON 객체 하나가 필요합니다.") from exc
    if not isinstance(result, dict):
        raise Stop("INVALID_JSON", "JSON 객체 하나가 필요합니다.")
    return result


def cell(value: Any) -> bool:
    from ._local_edit import _valid_run_text

    # Preserve significant spaces and paragraph breaks in host data. A CR
    # would be normalised on an XML round trip.
    return isinstance(value, str) and bool(value.strip()) and _valid_run_text(value) and "\r" not in value


def _record(row: Any) -> Record:
    if not isinstance(row, Mapping) or not all(text(k) and cell(v) for k, v in row.items()):
        raise Stop("INVALID_TEXT", "칸 이름은 한 줄, 값은 내용이 있는 문자열이어야 합니다.")
    return dict(row)


def _table(rows: Any) -> list[Record]:
    if not isinstance(rows, list) or not rows or not all(rows):
        raise Stop("INVALID_ROWS", "명단에는 값이 있는 행이 하나 이상 필요합니다. 빈 행은 건너뛰지 않습니다.")
    return [_record(row) for row in rows]


def _pick(key: str, choices: list[str], model: Model) -> str:
    marker = "해당 없음"
    if marker in choices:
        raise Stop("INVALID_TARGET", "이름표를 직접 지정해 주세요.")
    prompt = (
        "한국어 문서의 칸 이름을 맞추세요. 아래는 목적지 서식에 있는 칸 이름과 같은 뜻을 다른 표현으로 쓴 원본 열 이름입니다. "
        "줄임말, 다른 단어, 풀어 쓴 설명을 고려해 가장 알맞은 칸 하나를 고르세요. "
        '맞는 칸이 전혀 없거나 두 곳이 똑같이 가능하면 "해당 없음"으로 답하세요.\n'
        f'목적지 칸 목록 {_json(choices)}\n원본 열 이름 {_json(key)}\n'
        'JSON {"선택":"칸 이름"}'
    )
    schema = _object({"선택": {"type": "string", "enum": [*choices, marker]}}, require_all=True)
    reply = _question(model, prompt, schema)
    if set(reply) != {"선택"} or reply["선택"] not in [*choices, marker]:
        raise Stop("INVALID_REPLY", "열 선택 응답을 확인하세요.")
    if reply["선택"] == marker:
        raise Stop("UNRESOLVED", "연결할 수 없는 이름입니다. 원본 이름을 확인해 주세요.")
    return reply["선택"]


def _match(
    keys: list[str], labels: tuple[str, ...], model: Model | None, profile: str,
    approved: Mapping[str, str] | None, aliases: Layout,
) -> Record:
    """The model sees only headers, never cell values, row counts or prior contents."""
    result = {k: k for k in keys if k in labels}
    for key in keys:
        if key in result:
            continue
        possible = [name for name in labels if key in aliases.get(name, ())]
        if len(possible) > 1:
            raise Stop("AMBIGUOUS_HEADER", "하나의 별칭에 여러 칸이 해당합니다.")
        if possible:
            result[key] = possible[0]
    if len(set(result.values())) != len(result):
        raise Stop("COLLISION", "서로 다른 항목이 같은 칸에 연결됐습니다.")
    # File column order and the first nonempty cell of a sparse column must
    # not determine the model prompt. Keep original names and record order.
    unknown = sorted(k for k in keys if k not in result)
    choices = [k for k in labels if k not in result.values()]
    if approved is not None:
        if (not isinstance(approved, Mapping) or approved.keys() != set(keys)
                or not all(approved[k] == v for k, v in result.items())
                or not all(approved[k] in choices for k in unknown)):
            raise Stop("MAPPING_CHANGED", "입력 헤더나 양식이 바뀌었습니다. 연결할 칸을 다시 확인해 주세요.")
        result = dict(approved)
    elif unknown:
        if model is None or len(unknown) > len(choices) or "해당 없음" in choices:
            raise Stop("INVALID_TARGET", "양식에 없는 이름입니다. 이름표를 확인해 주세요.")
        if len(unknown) > 1:
            # Batch obvious mappings. Ambiguous labels are asked individually
            # with the other, already assigned fields removed from consideration.
            prompt = (
                "자료를 옮길 때 원본 항목마다 뜻이 가장 가까운 양식의 칸 하나를 고르세요. "
                '풀어 쓴 말, 동의어, 줄임말도 연결합니다. 같은 칸을 중복 선택하지 마세요. 맞는 칸이 전혀 없거나 두 곳이 똑같이 가능하면 "해당 없음"으로 씁니다. '
                "JSON 객체 하나에 원본 이름을 키로, 목적지 칸 이름을 값으로 쓰세요.\n"
                f"양식의 칸 {_json(choices)}\n원본 항목 {_json(unknown)}"
            )
            opts = [*choices, "해당 없음"]
            schema = _object({k: {"type": "string", "enum": opts} for k in unknown}, require_all=True)
            answer = _question(model, prompt, schema)
            if set(answer) != set(unknown) or any(v not in opts for v in answer.values()):
                raise Stop("INVALID_REPLY", "주어진 이름만 연결해 주세요.")
            result.update({k: v for k, v in answer.items() if v in choices})
            choices = [k for k in choices if k not in result.values()]
        for k in unknown:
            if k not in result:
                result[k] = _pick(k, choices, model)
    if len(set(result.values())) != len(result):
        raise Stop("COLLISION", "서로 다른 항목이 같은 칸에 연결됐습니다.")
    return result


def _matches_topic(form: str, columns: str, model: Model) -> bool:
    """A short topic check. Only an explicit rejection gets a second reading."""
    prompt = (
        "어느 원본 열이든 그 문서 업무에 관한 정보라면 옮길 수 있습니다. 표현이 달라도 됩니다. "
        "문서가 다루지 않는 내용이 단 하나라도 끼어 있는지 판정하세요.\n"
        "문서 항목 " + form + "\n원본 열 " + columns
        + '\n무관한 내용이 섞였으면 JSON {"다른주제":true}, 아니면 {"다른주제":false}'
    )
    spec = _object({"다른주제": {"type": "boolean"}}, require_all=True)
    result = _question(model, prompt, spec)
    if set(result) != {"다른주제"} or type(result["다른주제"]) is not bool:
        return False
    if not result["다른주제"]:
        return True
    prompt = (
        "양식의 칸 이름을 보고 이 문서가 어떤 업무를 위한 것인지 파악해 주세요. "
        "이 자료를 그 업무에 옮길 때 원본 열 중 주제와 전혀 관계없는 항목이 하나라도 있습니까? "
        "표현이 다르거나 줄임말이어도 같은 업무에 쓰는 내용은 괜찮습니다. "
        "무관한 열이 있다면 true, 모두 관련이 있다면 false입니다.\n"
        "양식의 칸 " + form + "\n원본 열 " + columns
        + '\nJSON {"무관":true} 또는 {"무관":false}'
    )
    spec = _object({"무관": {"type": "boolean"}}, require_all=True)
    result = _question(model, prompt, spec)
    return set(result) == {"무관"} and result["무관"] is False


def _verify_names(
    groups: list[tuple[tuple[str, ...], Record]], aliases: Layout, model: Model, profile: str,
) -> None:
    """Check only inferred matches. Exact names and host vocabulary need no model."""
    pairs = [
        (name, mapping[name])
        for labels, mapping in groups for name in sorted(mapping)
        if name not in labels and name not in aliases.get(mapping[name], ())
    ]
    if not pairs:
        return
    bag = _json([labels for labels, _ in groups])
    if profile == "lite":
        if not _matches_topic(bag, _json([key for key, _ in pairs]), model):
            raise Stop("UNVERIFIED", "양식과 열의 관계가 불확실합니다. 이름을 직접 연결해 주세요.")
        return
    prompt = (
        "주어진 양식에 자료를 옮기는 상황입니다. 아래의 원본 열 → 양식 칸 연결 중 서로 관계가 없는 잘못된 연결이 하나라도 있습니까? "
        "전혀 다른 종류의 정보나 다른 분야의 자료를 넣으면 잘못입니다. 같은 의미의 다른 표현이나 줄임말은 괜찮습니다.\n"
        "양식 전체의 칸 " + bag + "\n"
        + "\n".join(f"{a} → {b}" for a, b in pairs)
        + '\nJSON {"오류":true} 또는 {"오류":false}'
    )
    if profile == "standard":
        prompt = (
            "두 열 이름이 전혀 다른 정보를 뜻하면 잘못 연결한 것입니다. 같은 정보의 다른 표현 또는 줄임말은 맞는 연결입니다.\n"
            '예시  "결성 연도 → 설립 연도"는 맞음. "여행 거리 → 연락처"는 틀림.\n'
            '틀린 연결이 하나라도 있습니까? JSON {"오류":true} 또는 {"오류":false} 하나만 답하세요.\n'
            + "\n".join(a + " → " + b for a, b in pairs)
        )
    spec = _object({"오류": {"type": "boolean"}}, require_all=True)
    result = _question(model, prompt, spec)
    if set(result) != {"오류"} or result["오류"] is not False:
        raise Stop("UNVERIFIED", "열과 칸의 관계가 불확실합니다. 이름을 직접 연결해 주세요.")


def structured(
    data: Mapping[str, str], rows: Mapping[str, list[Record]], fields: tuple[str, ...],
    layout: Layout, model: Model | None, profile: str, mapping: Mapping[str, Any] | None, schema_id: str,
    accept_header: Callable[[str], bool] | None, aliases: Layout,
) -> tuple[Record, Rows, dict[str, Any]]:
    """Validate everything first. Map a column once and preserve row order and empty cells."""
    values = _record(data)
    if not isinstance(rows, Mapping) or rows.keys() - layout.keys():
        raise Stop("INVALID_TABLE", "호스트에서 양식의 명단 이름을 지정해 주세요.")
    source = {k: _table(rows[k]) for k in layout if k in rows}
    if accept_header is not None:
        # A protected source column must not be reinterpreted as a different
        # editable field. Check all headings before asking the first question.
        incoming = set(values)
        incoming.update(k for rows_in_table in source.values() for row in rows_in_table for k in row)
        if not all(accept_header(k) for k in incoming):
            raise Stop("PROTECTED_INPUT", "입력할 수 없는 칸이나 열이 있습니다.")
    selected = None
    selected_columns: Mapping[str, Record] = {}
    if mapping is not None:
        if (not isinstance(mapping, Mapping) or set(mapping) != {"fields", "tables", "schema"}
                or mapping["schema"] != schema_id
                or not isinstance(mapping["fields"], Mapping)
                or not isinstance(mapping["tables"], Mapping)
                or mapping["tables"].keys() != rows.keys()
                or any(not isinstance(v, Mapping) for v in mapping["tables"].values())):
            raise Stop("MAPPING_CHANGED", "검토했던 이름표 전체를 확인해 주세요.")
        selected = mapping["fields"]
        selected_columns = mapping["tables"]
    fields_map = _match(list(values), fields, model, profile, selected, aliases)
    tables: Rows = {}
    columns = {}
    for name, entries in source.items():
        headers = list(dict.fromkeys(k for row in entries for k in row))
        targets = _match(headers, layout[name], model, profile, selected_columns.get(name), aliases)
        columns[name] = targets
        tables[name] = [{targets[k]: v for k, v in row.items()} for row in entries]
    if model is not None and mapping is None:
        groups = [(fields, fields_map), *((layout[name], column_map) for name, column_map in columns.items())]
        _verify_names(groups, aliases, model, profile)
    return {fields_map[k]: v for k, v in values.items()}, tables, {"fields": fields_map, "tables": columns, "schema": schema_id}


def _extract(
    note: str, labels: tuple[str, ...], layout: Layout, model: Model | None, editing: bool,
) -> dict[str, Any]:
    """Ask for pairs in memo order, or a flat record with explicit arrays of rows."""
    if layout:
        props: dict[str, Any] = dict.fromkeys(labels, _STRING)
        for name, cols in layout.items():
            props[name] = {"type": "array", "items": _object(dict.fromkeys(cols, _STRING))}
        prompt = (
            "새 문서의 빈 칸에 입력할, 메모에 명시된 값만 추출합니다. 수정 지시가 없어도 기록할 사실은 포함하세요. "
            "칸 이름은 허용된 것만 쓰고, 값은 메모 원문에서 정확히 복사합니다. 조사와 바깥 따옴표는 빼고 "
            "이름·기호·숫자·띄어쓰기·단위·문장 끝 마침표를 보존하세요. 추측하거나 없는 칸을 채우지 마세요. JSON만 답하세요.\n"
            '형식 {"칸이름":"원문"} 명단은 "명단이름":[{"열이름":"원문"}]로 같은 객체에 넣으세요. '
            "행 순서와 사람별 정보를 지키세요. 번호는 만들지 않습니다.\n"
            "일반 칸 " + ", ".join(labels) + "\n"
            + "".join(f"명단 {k}의 열 " + ", ".join(cols) + "\n" for k, cols in layout.items())
            + "메모 " + note
        )
        return _question(model, prompt, _object(props))
    # Pairs avoid forcing the model to emit a large series of empty keys
    # or to align the order of the note with the order of the template.
    item = _object({"칸": {"type": "string", "enum": list(labels)}, "값": _STRING}, require_all=True)
    schema = _object({"기록": {"type": "array", "items": item}}, require_all=True)
    goal = (
        "기존 문서를 수정합니다. 지금 반영하라고 확정한 변경만 포함하세요. 예전 값·취소·예시·유지는 제외합니다."
        if editing else "빈 양식에 메모의 사실을 빠짐없이 옮기세요. 명시한 값은 모두 담되 번호나 소속 등을 추측하지 마세요."
    )
    prompt = (
        goal + " 메모의 첫 문장부터 끝까지 순서대로 확인합니다. 좁은 뜻의 칸을 우선하고 구체적인 수식어와 번호를 지키세요. "
        "값은 메모의 연속된 글자를 정확히 복사합니다. 이름, 숫자, 단위, 기호, 띄어쓰기와 인용한 문구를 보존하세요. "
        '바깥 따옴표·조사·말끝은 뺍니다. 형식은 {"기록":[{"칸":"칸 이름","값":"원문"}]}입니다. '
        "모르는 값은 생략하고 넣을 내용이 없으면 기록을 비웁니다. JSON만 답하세요.\n칸 이름 "
        + _json(labels) + "\n메모 " + _json(note)
    )
    raw = _question(model, prompt, schema)
    if set(raw) != {"기록"} or not isinstance(raw["기록"], list):
        raise Stop("INVALID_REPLY", "기록 배열 하나가 필요합니다.")
    result = {}
    for pair in raw["기록"]:
        if (not isinstance(pair, dict) or set(pair) != {"칸", "값"}
                or pair["칸"] not in labels or pair["칸"] in result or not cell(pair["값"])):
            raise Stop("INVALID_TARGET", "칸 또는 값이 잘못됐거나 중복되었습니다.")
        result[pair["칸"]] = pair["값"]
    return result


def _literal(row: Any, labels: tuple[str, ...], note: str) -> Record:
    from ._local_edit import LocalFields

    record = _record(row)
    if not labels or not record:
        raise Stop("INVALID_ROWS", "유효한 칸과 값이 없습니다.")
    checked = LocalFields(labels).parse(_json(record), note)
    if not checked["ok"]:
        raise Stop(checked["error"]["code"], "모델이 제안한 칸이나 원문 값을 확인할 수 없습니다.")
    for value in record.values():
        # No substring of a grouped number, time or hyphenated identifier.
        start = r"(?<!\d)(?<!\d[.,:/-])" if value[0].isdigit() else ""
        end = r"(?!\d|[.,:/-]\d)" if value[-1].isdigit() else ""
        if not re.search(start + re.escape(value) + end, note):
            raise Stop("PARTIAL_NUMBER", "숫자나 번호의 일부만 선택되었습니다.")
    return record


def _second(
    note: str, labels: tuple[str, ...], layout: Layout, model: Model | None, editing: bool,
) -> dict[str, Any]:
    """An independent read. The first answer is intentionally not part of the question."""
    goal = (
        "기존 문서를 고칩니다. 사용자가 이번에 변경하거나 기재할 값만 추출하세요. 취소한 사항, 기존 값 또는 유지할 사항은 제외합니다."
        if editing else "빈 서식을 작성합니다. 사용자가 알려 준 사실을 빠짐없이 추출하세요. 문맥 설명과 작업 지시 자체는 기재하지 마세요."
    )
    rules = (
        "메모를 앞에서부터 끝까지 읽으세요. 인물별 역할과 항목의 수식어를 구별하여 의미가 가장 구체적인 칸에만 적습니다. "
        "원문에 붙어 있는 글자를 그대로 복사하세요. 값 앞뒤의 조사·어미·호칭은 제외하되 이름과 기관의 마지막 음절은 보존합니다. "
        "따옴표로 묶은 값은 내부 문장부호까지 모두 적습니다. 날짜·시간·금액·식별 코드의 기호와 단위, 띄어쓰기를 유지하세요. "
        "숫자 자체가 순서나 번호인 경우 뒤에 붙은 칸 이름과 세는 말은 뺍니다. "
        "모르는 내용과 빈 칸은 생략합니다. 모든 값은 문자열입니다. JSON 하나만 답하세요.\n"
    )
    if layout:
        rules += (
            "한 대상에 대한 정보를 한 행에 모으세요. 원문에서 행의 순서를 유지하고 공통으로 명시한 값은 해당 행마다 반복하세요. "
            '없는 순번이나 비고를 만들지 마세요. 각 표는 "표 이름":[{"열 이름":"값"}] 형식입니다.\n'
        )
    rules += '기본 칸은 {"칸 이름":"값"} 형식입니다.\n'
    props: dict[str, Any] = dict.fromkeys(labels, _STRING)
    for name, cols in layout.items():
        props[name] = {"type": "array", "items": _object(dict.fromkeys(cols, _STRING))}
    domain = "기본 칸 " + _json(labels) + "\n"
    if layout:
        domain += "표와 열 " + _json(layout) + "\n"
    return _question(model, goal + " " + rules + domain + "메모 " + _json(note), _object(props))


def _small(
    note: str, fields: tuple[str, ...], layout: Layout, model: Model | None,
) -> dict[str, Any]:
    """Short sparse answer for CPU inference. One record or one record and arrays of rows."""
    from ._local_edit import LocalFields

    if not layout:
        prompt = LocalFields(fields).prompt(note)
    else:
        prompt = (
            "서식에 옮길 값만 JSON 객체 하나로 답하세요. "
            "일반 칸은 이름과 문자열, 명단은 명단 이름과 행 배열입니다. "
            '형식 {"칸이름":"값","명단이름":[{"열이름":"값"}]}. '
            "일반 칸과 명단 이름을 그대로 쓰세요. 다른 키는 쓰지 마세요. "
            "행 순서와 사람별 값을 지키세요. 모르는 칸과 열은 생략하고 번호를 만들어 내지 마세요. "
            "값은 메모에서 조사와 따옴표를 빼고 그대로 복사하세요. 숫자도 문자열로 쓰고 단위와 공백을 유지하세요.\n"
            + "일반 칸 " + json.dumps(fields, ensure_ascii=False) + "\n"
            + "명단과 열 " + json.dumps(layout, ensure_ascii=False) + "\n"
            + "메모 " + note
        )
    return _question(model, prompt, {"type": "object"})


def _read_values(
    note: str, labels: tuple[str, ...], layout: Layout, model: Model | None, *, grounded: bool,
) -> dict[str, Any]:
    """Read the source in order. Require an exact source fragment before choosing a slot."""
    base = "일반"
    while base in layout:
        base += "_"

    def group(columns: tuple[str, ...]) -> dict[str, Any]:
        if not columns:
            return {"type": "array", "items": _STRING, "maxItems": 0}
        members: dict[str, Any] = {}
        if grounded:
            members["발췌"] = _STRING
        members["값"] = _STRING
        members["칸"] = {"type": "string", "enum": list(columns)}
        return {"type": "array", "items": _object(members, require_all=True)}

    def row(items: list[dict[str, Any]], columns: tuple[str, ...]) -> Record:
        out: Record = {}
        if not isinstance(items, list):
            raise Stop("INVALID_TYPE", "기록 배열이 필요합니다.")
        expected = {"발췌", "값", "칸"} if grounded else {"값", "칸"}
        for record in items:
            if not isinstance(record, dict) or set(record) != expected:
                raise Stop("INVALID_TARGET", "항목을 확인하세요.")
            dest, value = record["칸"], record["값"]
            if dest not in columns or dest in out or not cell(value):
                raise Stop("INVALID_TARGET", "중복 또는 잘못된 값입니다.")
            if grounded:
                fragment = record["발췌"]
                if not isinstance(fragment, str) or fragment not in note or value not in fragment:
                    raise Stop("INVALID_SOURCE", "인용과 원문이 다릅니다.")
            out[dest] = value
        return out

    mode = "새 서식입니다. 메모에서 직접 주어진 사실만 빠짐없이 옮기세요. 설명을 보고 추론한 값은 빼세요."
    style = ('"발췌":"이 값이 쓰인 앞뒤 문구",' if grounded else "") + '"값":"옮길 원문","칸":"대상 칸 이름"'
    prompt = (
        mode + " 원문에서 값을 먼저 찾고 어떤 항목인지 판단합니다. "
        + ("그 값을 포함하여 무엇을 가리키는지 알 수 있게 메모 한 구절을 그대로 발췌합니다. " if grounded else "")
        + "기록할 값은 메모에 있는 연속된 글자입니다. 명칭을 끝까지 적고 조사·어미와 바깥 따옴표는 제외하세요. "
        "번호는 숫자와 식별 기호를, 금액과 시각은 단위까지 원문 그대로 보존합니다. "
        "문맥에서 역할이나 소속에 맞는 가장 구체적인 칸 하나에 배정하세요. 빈 칸은 따로 출력하지 않습니다. "
        'JSON {"' + base + '":[{' + style + '}]} 형식입니다. 한 칸에 여러 번 적지 마세요.\n'
        "일반 칸 " + _json(labels) + "\n"
    )
    properties = {base: group(labels)}
    if layout:
        prompt += (
            '표는 위와 같은 객체 안에 "표 이름":[[{' + style + '}]] 형식으로 넣습니다. '
            "표마다 사람이나 항목 한 건이 한 행입니다. 메모에 나온 순서대로 행을 만드세요. "
            "같은 행 안에서 같은 열은 한 번만 쓰세요. 공통으로 명시된 값은 해당 행마다 넣습니다. "
            "누락이나 공란 이유를 임의로 비고에 넣지 마세요. 없는 번호를 만들지 마세요.\n"
            "표와 열 " + _json(layout) + "\n"
        )
        for name, cols in layout.items():
            properties[name] = {"type": "array", "items": group(cols)}
    prompt += "메모 " + _json(note)
    schema = _object(properties)
    schema["required"] = [base]
    answer = _question(model, prompt, schema)
    if base not in answer or answer.keys() - properties.keys():
        raise Stop("INVALID_TARGET", "잘못된 기록입니다.")
    result: dict[str, Any] = row(answer[base], labels)
    for name, cols in layout.items():
        if name in answer:
            if not isinstance(answer[name], list):
                raise Stop("INVALID_TARGET", "잘못된 표입니다.")
            result[name] = [row(items, cols) for items in answer[name]]
    return result


def _differences(
    fields: tuple[str, ...], layout: Layout, first: tuple[Record, Rows], second: tuple[Record, Rows],
) -> list[dict[str, Any]]:
    """Mark review locations in template order. Never include the unselected content."""
    from itertools import zip_longest

    result: list[dict[str, Any]] = [
        {"field": name} for name in fields if first[0].get(name) != second[0].get(name)
    ]
    empty: Record = {}
    for name, columns in layout.items():
        pairs = zip_longest(first[1].get(name, []), second[1].get(name, []), fillvalue=empty)
        for index, (left, right) in enumerate(pairs, 1):
            for column in columns:
                if left.get(column) != right.get(column):
                    result.append({"table": name, "row": index, "field": column})
    return result


def _choose(
    note: str, fields: tuple[str, ...], layout: Layout, model: Model | None, editing: bool,
    first: tuple[Record, Rows], second: tuple[Record, Rows],
) -> tuple[Record, Rows, str, list[dict[str, Any]]]:
    """Only a complete, checked candidate can be selected. No patching individual cells."""
    if first == second:
        return *first, "agree", []
    differences = _differences(fields, layout, first, second)
    if not all((any(first), any(second))):
        return *(first if any(first) else second), "one_empty", differences
    versions = {"1": first, "2": second}
    candidates = {key: {**values, **rows} for key, (values, rows) in versions.items()}
    prompt = (
        "다음은 업무 메모를 서식의 칸과 대조하여 옮긴 후보입니다. "
        + ("이번에 바꾸라는 항목만 골랐는지 보세요. 유지·취소·참고·조건에 해당하는 값은 빼야 합니다. "
           if editing else "모든 확정 정보를 적절한 칸에 빠짐없이 기입하여 새 문서를 작성합니다. ")
        + "앞에서부터 읽고 사람의 역할, 순서와 항목명, 숫자의 기호와 단위, 정확한 이름과 인용문을 확인하세요. "
        "값에 불필요한 조사·말끝, 설명이 붙어 있으면 잘못입니다. 정보가 가장 정확하게 들어간 후보의 번호 하나를 선택하세요. "
        "모두 크게 어긋나면 보류하세요. JSON 하나만 답하세요.\n"
        "기본 칸 " + _json(fields) + "\n"
        + ("표와 열 " + _json(layout) + "\n" if layout else "")
        + "메모 " + _json(note) + "\n후보 " + _json(candidates)
    )
    schema = _object({"선택": {"type": "string", "enum": [*versions, "보류"]}}, require_all=True)
    reply = _question(model, prompt, schema)
    if set(reply) != {"선택"} or reply["선택"] not in ("1", "2"):
        raise Stop("UNVERIFIED", "두 해석 중 하나를 확정할 수 없습니다. 칸별 값을 확인해 주세요.")
    return *versions[reply["선택"]], "selected", differences


def _action(note: str, model: Model | None) -> bool:
    """Separate new facts from questions, cancellation and partial holds, before showing any fields."""
    options = ["보류", "참고", "취소", "유지", "수정", "기재"]
    prompt = (
        "메모만 보고 이미 작성된 문서의 담당자가 지금 할 일을 구별하세요.\n"
        "수정 = 한 가지 이상 실제로 값을 변경하거나 바로잡기\n"
        "기재 = 새로 적을 사실 또는 확정값을 직접 전달받아서 반영하기\n"
        "유지 = 지시가 없거나 원래대로 두기\n"
        "취소 = 모든 변경을 철회함\n"
        "참고 = 질문, 검토, 대조, 예시, 다른 문서의 이야기뿐임\n"
        "보류 = 나중에 하거나 아직 조건·승인이 필요함\n"
        "명령문이 아니어도 지금 반영할 확정값을 알려주면 기재입니다. 일부를 취소하거나 유지하더라도 나머지를 바꿔야 하면 수정입니다. "
        "반영 여부가 불분명하면 보류입니다. 제시한 여섯 가지 행동에서 하나만 고르세요.\n"
        "메모 " + _json(note) + '\nJSON {"행동":"항목 이름"}'
    )
    schema = _object({"행동": {"type": "string", "enum": options}}, require_all=True)
    reply = _question(model, prompt, schema)
    return set(reply) == {"행동"} and reply["행동"] in ("수정", "기재")


def extract(
    note: str, fields: tuple[str, ...], layout: Layout, model: Model | None,
    profile: str, editing: bool,
) -> tuple[Record, Rows, str | None, list[dict[str, Any]]]:
    """Keep the general JSON mode and the schema-constrained modes equally strict on the host."""
    from ._local_edit import _valid_run_text, edit_intent, edit_requested

    if not note.strip() or not _valid_run_text(note):
        raise Stop("INVALID_TEXT", "빈 메모 또는 잘못된 문자입니다.")
    if editing:
        if profile in ("lite", "compare"):
            now = _action(note, model)
        else:
            prompt, schema = edit_intent(note)
            now = edit_requested(_json(_question(model, prompt, schema)))
        if not now:
            raise Stop("HOLD", "지금 반영할 수정 요청인지 확인해 주세요.")
    if profile == "compare" and not editing:
        first = _checked(note, fields, layout, _read_values(note, fields, layout, model, grounded=False))
        second = _checked(note, fields, layout, _read_values(note, fields, layout, model, grounded=True))
        return _choose(note, fields, layout, model, editing, first, second)
    if profile == "lite":
        candidate = _small(note, fields, layout, model)
        return *_checked(note, fields, layout, candidate, optional_blanks=True), None, []
    data = _extract(note, fields, layout, model, editing)
    first = _checked(note, fields, layout, data)
    if profile != "compare":
        return *first, None, []
    second = _checked(note, fields, layout, _second(note, fields, layout, model, editing), optional_blanks=True)
    return _choose(note, fields, layout, model, editing, first, second)


def _checked(
    note: str, fields: tuple[str, ...], layout: Layout, data: dict[str, Any], *, optional_blanks: bool = False,
) -> tuple[Record, Rows]:
    if data.keys() - set(fields) - layout.keys():
        raise Stop("INVALID_TARGET", "허용하지 않은 칸입니다.")
    # Optional empty slots are common with constrained generation. Only
    # blank placeholders may disappear. Never drop a whole row or unknown key.
    scalar = {k: v for k, v in data.items() if k not in layout and (v != "" or not (layout or optional_blanks))}
    for k, cols in layout.items():
        if k not in data:
            continue
        if not isinstance(data[k], list):
            raise Stop("INVALID_ROWS", "명단에는 행 배열이 필요합니다.")
        for i, record in enumerate(data[k]):
            if not isinstance(record, dict) or record.keys() - set(cols):
                raise Stop("INVALID_TARGET", "명단의 열을 확인해 주세요.")
            data[k][i] = {n: v for n, v in record.items() if v != ""}
    values = _literal(scalar, fields, note) if scalar else {}
    tables = {
        k: [_literal(r, cols, note) for r in _table(data[k])]
        for k, cols in layout.items() if k in data
    }
    return values, tables


def unassigned(note: str, values: Record, tables: Rows) -> list[str]:
    """Display unused quotes and numbers. They may be cancelled or purely contextual."""
    copied = [*values.values(), *(v for rows in tables.values() for row in rows for v in row.values())]
    quoted = re.findall(r"""'([^'\n]+)'|"([^"\n]+)"|‘([^’\n]+)’|“([^”\n]+)”""", note)
    missing = [s for matches in quoted for s in matches if s and not any(s in v for v in copied)]
    numbers = re.compile(r"\d+(?:[,:./~-]\d+)*")
    covered = set(numbers.findall(" ".join(copied + missing)))
    missing.extend(k for k in numbers.findall(note) if k not in covered)
    return list(dict.fromkeys(missing))
