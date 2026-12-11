# SPDX-License-Identifier: Apache-2.0
"""양식 템플릿 엔진 1단계: ``{{변수}}`` 를 dict·JSON·pandas 데이터로 채워 문서를 만든다.

한/글에서 만든 양식에 ``{{이름}}`` 을 적어 두고 데이터를 넘긴다. 변수를 찾는 자리와 바꾸는
방법은 메일 머지(:mod:`hwpx_automation.mail_merge`)와 같다: 본문·표 칸·글상자·캡션·머리말·
꼬리말·주석·바탕쪽·덧말에서 찾고, 서식이 달라 여러 런으로 쪼개진 변수도 찾는다. 변수 꼴도
같다(``{{키}}``, ``${키}``, ``<<키>>``). 여기서 더하는 것은 다음이다.

- 문서 한 개를 만드는 진입점 :func:`render_template` (보고서가 아니라 문서를 돌려준다).
- 중첩 데이터: ``{{학생.이름}}``, ``{{항목.0.값}}``.
- pandas ``Series``·``DataFrame`` 을 그대로 받는다(pandas 를 import 하지 않는다). ``NaN``·
  ``NaT``·``pd.NA``·``None`` 은 빠진 값이다.
- 빠진 변수의 기본 동작은 오류다. 조용히 빈칸으로 두지 않는다.
- 표 줄 반복: 값이 목록(또는 ``DataFrame``)인 이름을 지나는 변수(``{{학생.이름}}``)가 든 표의
  줄은 목록의 항목마다 한 줄씩 되풀이된다.

    from hwpx_automation.template import inspect_template, render_many, render_template

    inspect_template("양식.hwpx")["keys"]
    render_template("양식.hwpx", {"학생": {"이름": "홍길동"}}, output="결과.hwpx")
    render_many("양식.hwpx", df, output_dir="out", filename_pattern="{이름}.hwpx")

조건, 문단 구간 반복, 값 서식(``{{금액|comma}}``)은 아직 없다(python-hwpx-automation #342 의 뒤 단계).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

from hwpx import HwpxDocument, validate_editor_open_safety
from hwpx.errors import HwpxValueError

from .mail_merge import (
    _KEY,
    MailMergeDataError,
    _check_row_count,
    _replace_token,
    _template_text,
    load_mail_merge_rows,
    merge_template_rows,
)
from .upstream import open_seeded_input, stamp_save_dates
from .workspace import current_workspace_resolver, publish_document_bytes

__all__ = [
    "TEMPLATE_REPORT_VERSION",
    "MissingPolicy",
    "TemplateDataError",
    "TemplateMissingVariableError",
    "TemplateRenderResult",
    "inspect_template",
    "render_many",
    "render_template",
]

TEMPLATE_REPORT_VERSION = "hwpx.template.v1"

#: 빠진 변수를 어떻게 할지. ``error`` 는 아무것도 쓰기 전에 멈추고, ``blank`` 는 빈칸으로
#: 바꾸고, ``keep`` 은 ``{{키}}`` 를 그대로 둔다(문서 한 개 렌더에서만).
MissingPolicy = Literal["error", "blank", "keep"]

_MAX_DATA_BYTES = 20 * 1024 * 1024
_MISSING: Any = object()
# 닫히지 않았거나 문법에 맞지 않는 ``{{…`` 를 양식 만든 사람에게 알려 주려고 찾는다.
_BRACE_SPAN_RE = re.compile(r"\{\{[^{}\n]*\}\}|\{\{[^{}\n]{0,40}")
# 메일 머지의 표시 세 가지에, ``{{키|서식}}`` 을 더한 것. 서식은 ``{{ }}`` 표시에만 붙는다.
_MARK_RE = re.compile(
    rf"(?P<brace>\{{\{{\s*(?P<brace_key>{_KEY})\s*(?P<filters>\|[^{{}}\n]*)?\}}\}})"
    rf"|(?P<dollar>\$\{{\s*(?P<dollar_key>{_KEY})\s*\}})"
    rf"|(?P<angle><<\s*(?P<angle_key>{_KEY})\s*>>)"
)


class TemplateDataError(TypeError, ValueError):
    """데이터가 템플릿이 받을 수 있는 모양이 아니다."""


class TemplateMissingVariableError(KeyError, ValueError):
    """양식의 변수에 넣을 값이 데이터에 없다(``missing="error"``). 아무것도 쓰지 않았다.

    ``keys`` 는 빠진 변수 이름, ``row_index`` 는 :func:`render_many` 에서 처음 걸린 행(1부터),
    ``row_count`` 는 걸린 행의 수다. 값은 담지 않는다.
    """

    def __init__(self, keys: Sequence[str], *, row_index: int | None = None, row_count: int = 1) -> None:
        self.keys = tuple(keys)
        self.row_index = row_index
        self.row_count = row_count
        where = "" if row_index is None else f" (row {row_index}; {row_count} row(s) in all)"
        super().__init__(
            f"template variables have no value{where}: {', '.join(self.keys)}. "
            'Give the values, or pass missing="blank" to leave them empty.'
        )

    def __str__(self) -> str:  # KeyError would show the repr of the message
        return str(self.args[0])


@dataclass(frozen=True)
class TemplateRenderResult:
    """:func:`render_template` 의 결과. ``data`` 가 만든 문서의 바이트다."""

    data: bytes
    output_path: Path | None
    keys: tuple[str, ...]
    replaced_count: int
    repeated_rows: int
    tables_set_to_split: int
    missing_keys: tuple[str, ...]
    kept_placeholders: tuple[str, ...]
    unresolved_placeholders: tuple[str, ...]
    open_safety: Mapping[str, Any]

    @property
    def ok(self) -> bool:
        """열기 안전 검사를 통과했고, 일부러 남긴 것 말고는 남은 변수가 없다."""

        return bool(self.open_safety.get("ok")) and not self.unresolved_placeholders

    def to_dict(self) -> dict[str, Any]:
        """변수 이름과 수만 담는다. 값과 문서 바이트는 담지 않는다."""

        return {
            "report_version": TEMPLATE_REPORT_VERSION,
            "ok": self.ok,
            "outputPath": None if self.output_path is None else str(self.output_path),
            "keys": list(self.keys),
            "replacedCount": self.replaced_count,
            "repeatedRows": self.repeated_rows,
            "tablesSetToSplit": self.tables_set_to_split,
            "missingKeys": list(self.missing_keys),
            "keptPlaceholders": list(self.kept_placeholders),
            "unresolvedPlaceholders": list(self.unresolved_placeholders),
            "openSafety": dict(self.open_safety),
        }


def inspect_template(source: str | Path | bytes | HwpxDocument) -> dict[str, Any]:
    """양식에 든 변수를 알려 준다.

    ``keys`` 는 변수 이름, ``roots`` 는 데이터의 맨 위에 있어야 할 이름(``학생.이름`` 의 ``학생``),
    ``placeholders`` 는 찾은 표시와 그 이름이다. ``problems`` 는 ``{{`` 로 시작했지만 변수로
    읽히지 않는 글이다: 닫는 ``}}`` 가 없거나, 이름에 빈칸이 있거나, 줄 바꿈·탭·개체가 표시를
    끊은 경우다. 그런 글은 렌더가 건드리지 않고 문서에 그대로 남는다. 값 서식이 붙은 표시
    (``{{금액|comma}}``)는 ``placeholders`` 의 ``filters`` 에 서식이 담기고, 모르는 서식이나 잘못된
    인자는 ``problems`` 에 ``template-format-unknown`` 으로 나온다(렌더는 그런 양식을 거부한다).
    """

    if isinstance(source, HwpxDocument):
        text = _template_text(source)
    else:
        document = HwpxDocument.open(_template_source(source))
        try:
            text = _template_text(document)
        finally:
            document.close()
    placeholders = _find_marks(text)
    known = {item["token"] for item in placeholders}
    problems: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in placeholders:
        problem = _format_problem(item["token"])
        if problem is not None:
            problems.append({"code": "template-format-unknown", "text": item["token"], "message": problem})
    for match in _BRACE_SPAN_RE.finditer(text):
        span = match.group(0)
        if span in known or span in seen:
            continue
        seen.add(span)
        code = "template-variable-name-invalid" if span.endswith("}}") else "template-variable-unclosed"
        problems.append({"code": code, "text": span})
    keys = sorted({item["key"] for item in placeholders})
    return {
        "report_version": TEMPLATE_REPORT_VERSION,
        "placeholderCount": len(placeholders),
        "keys": keys,
        "roots": sorted({key.split(".", 1)[0] for key in keys}),
        "placeholders": placeholders,
        "problems": problems,
    }


def render_template(
    template: str | Path | bytes,
    data: Any,
    *,
    output: str | Path | None = None,
    missing: MissingPolicy = "error",
) -> TemplateRenderResult:
    """양식 하나와 데이터 하나로 문서 한 개를 만든다.

    *data* 는 dict, ``.json`` 파일 경로(맨 위가 객체), pandas ``Series``, 행이 하나인
    ``DataFrame`` 이다. 변수 ``{{a.b}}`` 는 먼저 ``data["a.b"]`` 를, 없으면 ``data["a"]["b"]`` 를
    읽는다(목록은 ``항목.0`` 처럼 번호로). 값은 글로 바꿔 넣는다: 정수인 실수는 ``85.0`` 이
    아니라 ``85``, 시각이 0시인 날짜·시각은 날짜만(``2026-03-02``), ``True``/``False`` 는 그대로.
    줄 바꿈과 탭은 한/글의 줄 바꿈과 탭으로 들어간다. 값의 글자 모양은 표시의 첫 글자(``{``)를
    따른다. 표시 안에서 글자 모양이 갈려 있어도 값은 한 모양으로 들어간다.

    변수의 길에 목록(dict 의 목록이나 ``DataFrame``)이 있고 그 뒤가 번호가 아니면 표 줄 반복이다:
    ``{{학생.이름}}`` 이 든 표의 줄이 ``data["학생"]`` 의 항목마다 한 줄씩 되풀이되고(칸의 서식과
    다른 글은 그대로 복사된다), 빈 목록이면 그 줄을 지운다. 그런 변수는 표 칸에만 둘 수 있고, 한
    줄에는 한 목록만 쓴다. 줄이 늘어 쪽보다 길어진 본문 표가 한/글에서 잘릴 설정(글자처럼 취급,
    쪽 경계에서 나누지 않음)이면 쪽을 넘어 나뉘게 바꾼다(``result.tables_set_to_split`` 가 그 수다).

    빠진 값(없는 키, ``None``, 빈 글, ``NaN``·``NaT``·``pd.NA``)은 *missing* 을 따른다. 기본
    ``"error"`` 는 아무것도 만들기 전에 :class:`TemplateMissingVariableError` 를 낸다. 값이
    dict 나 목록인 변수, 양식의 다른 변수 표시를 품은 값은
    :class:`TemplateDataError` 로 거부한다(값 안의 표시가 다시 치환되지 않게).

    *output* 을 주면 그 자리에 쓴다(이미 있던 파일은 ``<이름>.bak`` 으로 남는다). 주지 않으면
    쓰지 않고 ``result.data`` 만 돌려준다. 열기 안전 검사가 거부하는 문서는 python-hwpx 의 저장이
    ``SaveError`` 로 막는다. 검사에 걸렸어도 python-hwpx 가 저장을 허용하는 드문 경우(한/글이 여는
    것으로 확인된 오류)는 쓰되 ``result.ok`` 가 ``False`` 다.
    """

    _check_policy(missing, ("error", "blank", "keep"))
    record = _as_record(data)
    document = open_seeded_input(_template_source(template))
    try:
        all_marks = _find_marks(_template_text(document))
        _check_formats(all_marks)
        all_keys = {item["key"] for item in all_marks}
        rows = _repeat_rows(document, record, missing=missing)
        template_text = _template_text(document)
        marks = _fill_order(_find_marks(template_text))
        new_of, missing_keys = _resolve(record, [item for item in marks if item["key"] not in rows.loop_keys])
        missing_keys = sorted({*missing_keys, *rows.missing_keys})
        if missing_keys and missing == "error":
            raise TemplateMissingVariableError(missing_keys)
        _refuse_tokens_in_values(new_of, marks)
        _refuse_marks_made_by_values(template_text, marks, new_of, keep_missing=missing == "keep")
        # A mark that stays (missing="keep") keeps its runs as they are.
        _gather_marks(
            document,
            [item["token"] for item in marks if item["token"] in new_of or missing != "keep"],
        )

        replaced = rows.replaced
        kept: list[str] = []
        for item in marks:
            token = item["token"]
            if token in new_of:
                replaced += _replace_token(document, token, new_of[token])
            elif missing == "keep":
                kept.append(token)
            else:
                replaced += _replace_token(document, token, "")
        split = _let_long_tables_split(document, rows.tables)
        stamp_save_dates(document)
        buffer = BytesIO()
        receipt = document.save(buffer, format="hwpx")
        payload = buffer.getvalue()
    finally:
        document.close()

    safety = receipt.editor_open_safety
    open_safety = (safety if safety is not None else validate_editor_open_safety(payload)).to_dict()
    unresolved = [token for token in _marks_left(payload) if token not in kept]
    output_path: Path | None = None
    if output is not None:
        output_path = publish_document_bytes(output, payload).path
    return TemplateRenderResult(
        data=payload,
        output_path=output_path,
        keys=tuple(sorted(all_keys)),
        replaced_count=replaced,
        repeated_rows=rows.rows,
        tables_set_to_split=split,
        missing_keys=tuple(missing_keys),
        kept_placeholders=tuple(kept),
        unresolved_placeholders=tuple(unresolved),
        open_safety=open_safety,
    )


def render_many(
    template: str | Path,
    rows: Any,
    *,
    output_dir: str | Path | None = None,
    filename_pattern: str = "{index:03d}.hwpx",
    zip_path: str | Path | None = None,
    missing: Literal["error", "blank"] = "error",
) -> dict[str, Any]:
    """행마다 문서 한 개를 만든다. *rows* 는 ``DataFrame``, dict 목록, CSV·JSON·xlsx 경로다.

    행 하나는 :func:`render_template` 의 데이터 하나와 같이 읽는다(중첩 키, 값을 글로 바꾸는
    규칙, 빠진 값). 그 뒤는 메일 머지(:func:`hwpx_automation.mail_merge.merge_template_rows`)가
    한다: 모든 문서를 만들고 검사한 뒤에 쓰고, 같은 파일 이름으로 풀리는 행이 있으면 쓰기 전에
    거부하고, 행·크기 상한을 지킨다. 돌려주는 것도 그 보고서다(값은 담기지 않는다).

    행 안의 목록은 문서 한 개에서처럼 표 줄로 되풀이된다(``{"반": "3-1", "학생": [...]}``). 보고서의
    맨 위와 ``rows[i]`` 에 ``repeatedRows``·``tablesSetToSplit`` 이 더해진다.

    ``missing="error"`` 는 어느 행이든 변수의 값이 빠지면 아무것도 쓰기 전에
    :class:`TemplateMissingVariableError` 를 낸다. ``"blank"`` 는 빈칸으로 만들되 그 행을
    보고서의 ``needsReview`` 에 ``missing_required`` 로 적는다.

    CSV·xlsx 파일의 칸은 메일 머지가 읽은 글 그대로다(값을 글로 바꾸는 규칙은 파이썬 값과
    ``DataFrame`` 에 든다). *filename_pattern* 은 행의 맨 위 이름만 쓴다.
    """

    _check_policy(missing, ("error", "blank"))
    records = _as_rows(rows)
    if not records:
        raise TemplateDataError("render_many needs at least one row")
    template = _template_source(template)
    document = HwpxDocument.open(template)
    try:
        template_text = _template_text(document)
        document_places = _cell_marks(document)
    finally:
        document.close()
    marks = _fill_order(_find_marks(template_text))
    _check_formats(marks)
    plain_keys = {item["key"] for item in marks if "filters" not in item}

    flat_rows: list[dict[str, Any]] = []
    # Mail merge knows the plain marks only; the ones with a format are filled here, row by row.
    formatted_rows: list[dict[str, str]] = []
    formatted_missing: list[list[str]] = []
    first_missing: tuple[int, list[str]] | None = None
    missing_rows = 0
    for index, record in enumerate(records, start=1):
        plan = _plan_rows(document_places, record, row_index=index)
        scalar = [item for item in marks if item["key"] not in plan.loop_keys]
        new_of, missing_keys = _resolve(record, scalar, row_index=index)
        missing_keys = sorted({*missing_keys, *plan.missing_keys})
        values = {item["key"]: new_of[item["token"]] for item in scalar if "filters" not in item and item["token"] in new_of}
        # The row marks are filled before mail merge looks for them; a stand-in keeps it from
        # counting them as missing. One whose value is missing in some item stays missing.
        values.update({key: " " for key in plan.loop_keys if key not in plan.missing_keys})
        new_of.update({item["token"]: " " for item in marks if item["key"] in plan.loop_keys})
        _refuse_tokens_in_values(new_of, marks, row_index=index)
        _refuse_marks_made_by_values(template_text, marks, new_of, keep_missing=False, row_index=index)
        formatted_rows.append({item["token"]: new_of.get(item["token"], "") for item in scalar if "filters" in item})
        formatted_missing.append([key for key in missing_keys if key not in plain_keys])
        if missing_keys:
            missing_rows += 1
            if first_missing is None:
                first_missing = (index, missing_keys)
        # 파일 이름 무늬는 행의 맨 위 값을 쓴다. 변수의 값은 그 위에 덮는다.
        flat = {name: text for name, value in record.items() if (text := _scalar_text(_plain(value))) is not None}
        flat.update(values)
        flat_rows.append(flat)
    if first_missing is not None and missing == "error":
        raise TemplateMissingVariableError(first_missing[1], row_index=first_missing[0], row_count=missing_rows)

    table_rows: dict[int, dict[str, int]] = {}

    def prepare(document: HwpxDocument, index: int) -> dict[str, list[str]]:
        table_rows[index] = _prepare_row_document(document, records[index - 1])
        for token, text in formatted_rows[index - 1].items():
            _replace_token(document, token, text)
        left = [item["token"] for item in _find_marks(_template_text(document)) if "filters" in item]
        return {"missingKeys": formatted_missing[index - 1], "unresolvedPlaceholders": left}

    report = merge_template_rows(
        Path(template),
        flat_rows,
        output_dir=output_dir,
        filename_pattern=filename_pattern,
        zip_path=zip_path,
        _prepare_document=prepare,
    )
    # What the row repeat did, beside mail merge's own row reports (which are left as they are).
    report["repeatedRows"] = sum(done["repeatedRows"] for done in table_rows.values())
    report["tablesSetToSplit"] = sum(done["tablesSetToSplit"] for done in table_rows.values())
    for row in report["rows"]:
        row.update(table_rows.get(row["rowIndex"], {}))
    return report


# A mark is gathered into one run through a one-character stand-in the template does not use.
_STAND_INS = "\u29d6\u29d7\u2982\u2a00\u2a01\u2a02\u27d0\u27e1"


def _gather_marks(document: HwpxDocument, tokens: Sequence[str] | None = None) -> None:
    """Put each variable mark that is split over runs into the run of its first character.

    *tokens* are the marks about to be filled; left out, every mark of the document (each is filled
    in :func:`render_many`). A mark that is not filled is not touched.

    The replacement gives each character of a value the formatting of the character it takes the
    place of, so a mark typed as ``{{`` + bold ``이름`` + ``}}`` would be filled half plain, half
    bold. With the whole mark in one run the value takes one formatting: that of the mark's first
    character. A mark that is already in one run is left as it is.
    """

    text = _template_text(document)
    stand_in = next((ch for ch in _STAND_INS if ch not in text), None)
    if stand_in is None:
        return
    if tokens is None:
        tokens = [item["token"] for item in _find_marks(text)]
    for token in dict.fromkeys(tokens):
        if document.text.replace(token, stand_in, everywhere=True):
            document.text.replace(stand_in, token, everywhere=True)


def _check_policy(missing: object, allowed: tuple[str, ...]) -> None:
    if missing not in allowed:
        raise ValueError(f"unknown missing policy {missing!r}; expected one of {list(allowed)}")


def _is_frame(data: Any) -> bool:
    return hasattr(data, "to_dict") and hasattr(data, "columns") and not isinstance(data, Mapping)


def _is_series(data: Any) -> bool:
    return hasattr(data, "to_dict") and hasattr(data, "index") and not _is_frame(data) and not isinstance(data, Mapping)


def _template_source(template: Any) -> Any:
    """A template path read through the active workspace, as a data path is; bytes pass through."""

    if isinstance(template, (str, Path)):
        resolver = current_workspace_resolver()
        return resolver.resolve(template, must_exist=True) if resolver is not None else Path(template)
    return template


def _as_record(data: Any) -> Mapping[str, Any]:
    """One document's data as a mapping with string keys."""

    if isinstance(data, (str, Path)):
        resolver = current_workspace_resolver()
        path = resolver.resolve(data, must_exist=True) if resolver is not None else Path(data)
        if path.suffix.lower() != ".json":
            raise TemplateDataError(f"template data file must be .json (one object): {path.name}")
        if path.stat().st_size > _MAX_DATA_BYTES:
            raise TemplateDataError(f"template data file is over the limit of {_MAX_DATA_BYTES} bytes")
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise TemplateDataError(f"template data file is not JSON: {path.name}") from exc
    if _is_frame(data):
        if len(data) != 1:  # before the rows are made into dicts
            raise TemplateDataError(
                f"render_template takes one record but the DataFrame has {len(data)} rows; "
                "use render_many for one document per row, or pass df.iloc[i]"
            )
        data = data.to_dict("records")[0]
    elif _is_series(data):
        data = data.to_dict()
    if not isinstance(data, Mapping):
        raise TemplateDataError(
            f"template data must be a mapping, a .json path, a Series or a one-row DataFrame, not {type(data).__name__}"
        )
    return {str(key): value for key, value in data.items()}


def _as_rows(rows: Any) -> list[dict[str, Any]]:
    try:
        if _is_frame(rows):
            _check_row_count(len(rows))  # before the rows are made into dicts
            rows = rows.to_dict("records")
        elif _is_series(rows):
            raise TemplateDataError(
                "render_many takes rows (a DataFrame or a list of mappings); a Series is one record"
            )
        return load_mail_merge_rows(rows)
    except TemplateDataError:
        raise
    except (MailMergeDataError, ValueError) as exc:
        raise TemplateDataError(str(exc)) from exc


def _lookup(record: Mapping[str, Any], key: str) -> Any:
    """``record[key]`` when it is there, else the value at the dotted path, else ``_MISSING``."""

    if key in record:
        return record[key]
    current: Any = record
    for part in key.split("."):
        if isinstance(current, Mapping):
            if part in current:
                current = current[part]
            else:
                return _MISSING
        elif isinstance(current, Sequence) and not isinstance(current, (str, bytes, bytearray)):
            if not part.isdecimal() or int(part) >= len(current):
                return _MISSING
            current = current[int(part)]
        else:
            return _MISSING
    return current


def _plain(value: Any) -> Any:
    """A numpy scalar as the Python value it holds; anything else as it is (an array stays an array)."""

    if type(value).__module__.split(".", 1)[0] != "numpy" or getattr(value, "ndim", None) != 0:
        return value
    if getattr(getattr(value, "dtype", None), "kind", "") == "M":
        # datetime64[ns].item() is an integer; in microseconds it is a datetime (NaT gives None).
        if str(value) == "NaT":
            return None
        value = value.astype("datetime64[us]")
    try:
        return value.item()
    except (TypeError, ValueError):
        return value


def _is_absent(value: Any) -> bool:
    if value is None or value is _MISSING:
        return True
    if type(value).__name__ in ("NAType", "NaTType"):  # pandas.NA, pandas.NaT
        return True
    return isinstance(value, float) and math.isnan(value)


def _scalar_text(value: Any) -> str | None:
    """The text a value goes in as; ``None`` when it is absent or not a single value."""

    if _is_absent(value):
        return None
    if isinstance(value, str):
        return value or None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isinf(value):
            return str(value)
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    if isinstance(value, datetime):
        if value.time() == time(0) and value.tzinfo is None:
            return value.date().isoformat()
        return value.isoformat(sep=" ")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, (Mapping, bytes, bytearray)) or hasattr(value, "__iter__"):
        return None
    return str(value) or None


def _resolve(
    record: Mapping[str, Any], marks: Sequence[Mapping[str, Any]], *, row_index: int | None = None
) -> tuple[dict[str, str], list[str]]:
    """``(token -> text, keys with no value)`` for the template's *marks*."""

    new_of: dict[str, str] = {}
    missing: list[str] = []
    for item in marks:
        key, token = item["key"], item["token"]
        value = _plain(_lookup(record, key))
        text = _mark_text(value, token, key, row_index=row_index)
        if text is not None:
            new_of[token] = text
        elif _is_absent(value) or (isinstance(value, str) and not value):
            if key not in missing:
                missing.append(key)
        else:
            raise TemplateDataError(
                f"template variable {key!r} names a {type(value).__name__}, not a single value; "
                "point at one value ('items.0.name'), or at a field of each item ('items.name') in a table row."
            )
    return new_of, missing


def _refuse_tokens_in_values(
    new_of: Mapping[str, str], marks: Sequence[Mapping[str, Any]], *, row_index: int | None = None
) -> None:
    """Refuse a value holding one of the template's own tokens: a later replacement would fill it."""

    key_of = {item["token"]: item["key"] for item in marks}
    for token, text in new_of.items():
        if any(other in text for other in key_of):
            where = "" if row_index is None else f" (row {row_index})"
            raise TemplateDataError(
                f"the value of {key_of.get(token, token)!r}{where} holds a variable mark of this template; "
                "it would be replaced again. Remove the mark from the value."
            )


def _refuse_marks_made_by_values(
    template_text: str,
    marks: Sequence[Mapping[str, Any]],
    new_of: Mapping[str, str],
    *,
    keep_missing: bool,
    row_index: int | None = None,
) -> None:
    """Refuse values that make a variable mark where they meet each other or the template's text.

    The marks are replaced one after another (in the order of *marks*), so ``{{a}}{{b}}`` filled
    with ``{`` and ``{c}}`` would read ``{{c}}`` by the time ``c`` is replaced and take its value.
    Replacing in the template's text the same way and all at once must give the same text; when it
    does not, nothing is written.
    """

    if not any(ch in text for text in new_of.values() for ch in "{}$<>"):
        return
    filled: dict[str, str] = {}
    for item in marks:
        if item["token"] in new_of:
            filled[item["token"]] = new_of[item["token"]]
        elif not keep_missing:
            filled[item["token"]] = ""
    one_by_one = template_text
    for token, new in filled.items():
        one_by_one = one_by_one.replace(token, new)
    at_once = _MARK_RE.sub(lambda match: filled.get(match.group(0), match.group(0)), template_text)
    if one_by_one != at_once:
        where = "" if row_index is None else f" (row {row_index})"
        raise TemplateDataError(
            f"the values{where} make a variable mark of this template where they are put in "
            "(a '{{', '${' or '<<' completed by a neighbouring value or the template's text); "
            "it would be replaced again. Remove those characters from the values."
        )


# -- marks and value formats ----------------------------------------------------------------


def _find_marks(text: str) -> list[dict[str, Any]]:
    """The variable marks of *text*, each once: ``token``, ``key`` and, when it has any, ``filters``."""

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _MARK_RE.finditer(text):
        token = match.group(0)
        if token in seen:
            continue
        seen.add(token)
        item: dict[str, Any] = {"token": token, "key": _key_of(match)}
        filters = _mark_filters(token)
        if filters:
            item["filters"] = [{"name": name, "arg": arg} for name, arg in filters]
        found.append(item)
    return found


def _fill_order(marks: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The marks with a format first: they are filled before the plain ones in both renders."""

    return sorted(marks, key=lambda item: "filters" not in item)


def _marks_left(payload: bytes) -> list[str]:
    document = HwpxDocument.open(payload)
    try:
        return [item["token"] for item in _find_marks(_template_text(document))]
    finally:
        document.close()


@lru_cache(maxsize=4096)
def _mark_filters(token: str) -> tuple[tuple[str, str], ...]:
    """``((name, argument), ...)`` of the formats written in a mark; empty for a plain mark."""

    match = _MARK_RE.fullmatch(token)
    if match is None or not match.group("filters"):
        return ()
    filters: list[tuple[str, str]] = []
    for part in match.group("filters").split("|")[1:]:
        name, _, arg = part.partition(":")
        filters.append((name.strip(), arg.strip()))
    return tuple(filters)


def _format_problem(token: str) -> str | None:
    """Why the formats of a mark cannot be used, or ``None``."""

    for name, arg in _mark_filters(token):
        if name not in _FORMATS:
            return f"unknown format {name!r}; the formats are {', '.join(sorted(_FORMATS))}"
        if name == "comma" and arg:
            return "'comma' takes no argument"
        if name == "fixed" and not (arg.isdecimal() and arg.isascii() and int(arg) <= _MAX_FIXED_DIGITS):
            return f"'fixed' takes the number of decimal places (0 to {_MAX_FIXED_DIGITS}), as in fixed:1"
        if name == "date" and not arg:
            return "'date' takes a pattern, as in date:YYYY년 M월 D일"
    return None


def _check_formats(marks: Sequence[Mapping[str, Any]]) -> None:
    for item in marks:
        problem = _format_problem(item["token"])
        if problem is not None:
            raise TemplateDataError(f"template mark {item['token']!r}: {problem}")


def _mark_text(value: Any, token: str, key: str, *, row_index: int | None = None) -> str | None:
    """The text a mark is filled with for *value*; ``None`` when there is nothing to put in.

    A plain mark gives :func:`_scalar_text`. A mark with formats passes the value through them in
    the order written; an absent value passes through all but ``default``.
    """

    filters = _mark_filters(token)
    if not filters:
        return _scalar_text(value)
    current: Any = None if _is_absent(value) or (isinstance(value, str) and not value) else value
    for name, arg in filters:
        try:
            current = _FORMATS[name](current, arg)
        except _FormatError as error:
            where = "" if row_index is None else f" (row {row_index})"
            raise TemplateDataError(f"template variable {key!r}{where}: {error} (format {name!r})") from None
    if isinstance(current, str):
        return current  # what a format made, an empty default too
    return _scalar_text(current)


class _FormatError(ValueError):
    """A value a format cannot take. The message names the kind of value, never the value."""


_MAX_FIXED_DIGITS = 10


def _number(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise _FormatError("the value is True/False, not a number")
    if isinstance(value, Decimal):
        number = value
    elif isinstance(value, int):
        number = Decimal(value)
    elif isinstance(value, float):
        number = Decimal(int(value)) if value.is_integer() and abs(value) < 1e15 else Decimal(repr(value))
    elif isinstance(value, str):
        try:
            number = Decimal(value.strip().replace(",", ""))
        except InvalidOperation:
            raise _FormatError("the value is text that is not a number") from None
    else:
        raise _FormatError(f"the value is a {type(value).__name__}, not a number")
    if not number.is_finite():
        raise _FormatError("the value is not a finite number")
    return number


def _format_comma(value: Any, _arg: str) -> Any:
    """``1234567`` → ``1,234,567``. The decimal places stay as they are."""

    return None if value is None else format(_number(value), ",f")


def _format_fixed(value: Any, arg: str) -> Any:
    """``fixed:1`` → one decimal place, halves rounded away from zero (``85.25`` → ``85.3``)."""

    if value is None:
        return None
    number = _number(value).quantize(Decimal(1).scaleb(-int(arg)), rounding=ROUND_HALF_UP)
    return format(abs(number) if number == 0 else number, "f")


_ISO_LIKE_DATE_RE = re.compile(r"(\d{4})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})\.?")
_DATE_PART_RE = re.compile(r"\[([^\]]*)\]|YYYY|YY|MM|M|DD|D|dddd|ddd|HH|H|hh|h|mm|m|ss|s|A")
_WEEKDAYS = "월화수목금토일"


def _moment(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        text = value.strip()
        match = _ISO_LIKE_DATE_RE.fullmatch(text)
        try:
            if match is not None:
                return datetime(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            return datetime.fromisoformat(text)
        except ValueError:
            raise _FormatError("the value is text that is not a date (use 2026-03-02 or 2026-03-02 14:30)") from None
    raise _FormatError(f"the value is a {type(value).__name__}, not a date")


def _format_date(value: Any, arg: str) -> Any:
    """``date:YYYY년 M월 D일`` → ``2026년 3월 2일``. Text in ``[ ]`` is taken as it is."""

    if value is None:
        return None
    moment = _moment(value)
    hour12 = moment.hour % 12 or 12
    parts = {
        "YYYY": f"{moment.year:04d}",
        "YY": f"{moment.year % 100:02d}",
        "MM": f"{moment.month:02d}",
        "M": str(moment.month),
        "DD": f"{moment.day:02d}",
        "D": str(moment.day),
        "dddd": _WEEKDAYS[moment.weekday()] + "요일",
        "ddd": _WEEKDAYS[moment.weekday()],
        "HH": f"{moment.hour:02d}",
        "H": str(moment.hour),
        "hh": f"{hour12:02d}",
        "h": str(hour12),
        "mm": f"{moment.minute:02d}",
        "m": str(moment.minute),
        "ss": f"{moment.second:02d}",
        "s": str(moment.second),
        "A": "오전" if moment.hour < 12 else "오후",
    }
    return _DATE_PART_RE.sub(lambda match: match.group(1) if match.group(0).startswith("[") else parts[match.group(0)], arg)


def _format_default(value: Any, arg: str) -> Any:
    """``default:-`` → ``-`` when there is no value (so the variable is not counted as missing)."""

    return arg if value is None else value


_FORMATS = {"comma": _format_comma, "fixed": _format_fixed, "date": _format_date, "default": _format_default}


# -- table row repeat -----------------------------------------------------------------------


@dataclass(frozen=True)
class _Loop:
    """A variable whose path passes through a list: the list's name, the field in each item, the items."""

    list_key: str
    field: str
    items: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class _CellMark:
    """A variable mark in a paragraph that is directly in a table cell."""

    table: int  # the order of the table among the tables that hold marks
    row: int
    row_span: int
    token: str
    key: str


@dataclass
class _RowPlan:
    """What :func:`_repeat_rows` will do for one record, worked out before anything is changed."""

    loops: dict[tuple[int, int], dict[str, _Loop]]  # (table, row) -> token -> loop
    loop_keys: set[str]
    missing_keys: list[str]


@dataclass
class _RowsDone:
    rows: int = 0
    replaced: int = 0
    missing_keys: tuple[str, ...] = ()
    loop_keys: frozenset[str] = frozenset()
    tables: tuple[Any, ...] = ()  # the tables that had a row repeated


def _find_loop(record: Mapping[str, Any], key: str) -> _Loop | None:
    """*key* as a row loop over *record*, or ``None`` when its path meets no list (or indexes it)."""

    if key in record:
        return None
    parts = key.split(".")
    current: Any = record
    for position, part in enumerate(parts):
        if _is_frame(current):
            items: Any = current.to_dict("records")
        elif isinstance(current, Mapping):
            if part not in current:
                return None
            current = current[part]
            continue
        elif isinstance(current, Sequence) and not isinstance(current, (str, bytes, bytearray)):
            if part.isdecimal():
                if int(part) >= len(current):
                    return None
                current = current[int(part)]
                continue
            items = current
        else:
            return None
        list_key = ".".join(parts[:position])
        _check_row_count(len(items))
        records: list[Mapping[str, Any]] = []
        for item in items:
            if _is_series(item):
                item = item.to_dict()
            if not isinstance(item, Mapping):
                raise TemplateDataError(
                    f"template variable {key!r}: the items of {list_key!r} must be mappings "
                    f"(a list of dicts or a DataFrame), not {type(item).__name__}"
                )
            records.append({str(name): value for name, value in item.items()})
        return _Loop(list_key, ".".join(parts[position:]), tuple(records))
    return None


def _cell_paragraph_places(document: HwpxDocument) -> list[Any]:
    return [place for place in document.text.iter_paragraphs() if place.where == "cell"]


def _cell_marks(document: HwpxDocument) -> tuple[list[_CellMark], set[str]]:
    """``(marks in table cells, keys that have a mark anywhere else)`` of *document*."""

    marks: list[_CellMark] = []
    order: dict[int, int] = {}
    in_cells: dict[str, int] = {}
    for place in _cell_paragraph_places(document):
        seen: set[str] = set()
        for match in _MARK_RE.finditer(place.paragraph.text or ""):
            key, token = _key_of(match), match.group(0)
            in_cells[key] = in_cells.get(key, 0) + 1
            if token in seen:
                continue
            seen.add(token)
            table = order.setdefault(id(place.table.element), len(order))
            row_span = int(place.table.cell(place.row, place.col).span[0])
            marks.append(_CellMark(table, place.row, row_span, token, key))
    everywhere: dict[str, int] = {}
    for match in _MARK_RE.finditer(_template_text(document)):
        everywhere[_key_of(match)] = everywhere.get(_key_of(match), 0) + 1
    return marks, {key for key, count in everywhere.items() if count > in_cells.get(key, 0)}


def _key_of(match: "re.Match[str]") -> str:
    return match.group("brace_key") or match.group("dollar_key") or match.group("angle_key") or ""


def _plan_rows(
    cell_marks: tuple[list[_CellMark], set[str]], record: Mapping[str, Any], *, row_index: int | None = None
) -> _RowPlan:
    """Which rows repeat for *record* and which of their values are missing. Refuses what cannot repeat."""

    marks, outside = cell_marks
    where = "" if row_index is None else f" (row {row_index})"
    loops: dict[tuple[int, int], dict[str, _Loop]] = {}
    loop_keys: set[str] = set()
    missing: list[str] = []
    found: dict[str, _Loop | None] = {}
    for key in {*(mark.key for mark in marks), *outside}:
        found[key] = _find_loop(record, key)
    for key in sorted(outside):
        loop = found[key]
        if loop is not None:
            raise TemplateDataError(
                f"template variable {key!r}{where} goes through a list, so it repeats a table row, "
                "but the template has it outside a table cell. Put it in a table row, or point at one item "
                f"({loop.list_key}.0.{loop.field})."
            )
    for mark in marks:
        loop = found[mark.key]
        if loop is None:
            continue
        if mark.row_span != 1:
            raise TemplateDataError(
                f"template variable {mark.key!r}{where} repeats its table row, but it is in a cell merged "
                "over several rows. Put it in a cell of one row."
            )
        row = loops.setdefault((mark.table, mark.row), {})
        other = next((one for one in row.values() if one.list_key != loop.list_key), None)
        if other is not None:
            raise TemplateDataError(
                f"one table row{where} holds variables of two lists ({other.list_key!r} and {loop.list_key!r}); "
                "a row repeats for one list."
            )
        row[mark.token] = loop
        loop_keys.add(mark.key)
        for item in loop.items:
            value = _plain(_lookup(item, loop.field))
            if _mark_text(value, mark.token, mark.key, row_index=row_index) is None:
                if not (_is_absent(value) or (isinstance(value, str) and not value)):
                    raise TemplateDataError(
                        f"template variable {mark.key!r}{where} names a {type(value).__name__} in an item, "
                        "not a single value"
                    )
                if mark.key not in missing:
                    missing.append(mark.key)
    return _RowPlan(loops, loop_keys, sorted(missing))


def _repeat_rows(document: HwpxDocument, record: Mapping[str, Any], *, missing: str) -> _RowsDone:
    """Repeat each table row that holds list variables, one row per item, and fill those variables.

    Nothing is changed when a value is missing and *missing* is ``"error"``: the caller raises with
    the keys returned. With ``"blank"`` a missing value is empty; with ``"keep"`` its mark stays.
    """

    plan = _plan_rows(_cell_marks(document), record)
    done = _RowsDone(missing_keys=tuple(plan.missing_keys), loop_keys=frozenset(plan.loop_keys))
    if not plan.loops or (plan.missing_keys and missing == "error"):
        return done
    all_tokens = {item["token"] for item in _find_marks(_template_text(document))}

    tables: dict[int, Any] = {}
    order: dict[int, int] = {}
    for place in _cell_paragraph_places(document):
        if _find_marks(place.paragraph.text or ""):
            tables.setdefault(order.setdefault(id(place.table.element), len(order)), place.table)
    # From the last row of each table up, so the rows above keep their numbers.
    for (table_index, row), tokens in sorted(plan.loops.items(), key=lambda entry: (entry[0][0], -entry[0][1])):
        table = tables[table_index]
        items = next(iter(tokens.values())).items
        if not items:
            if table.row_count > 1:
                table.delete_rows(row)
            else:  # a table cannot lose its only row: its marks are emptied instead
                done.replaced += _fill_row(table, row, {token: "" for token in tokens}, all_tokens)
            continue
        if len(items) > 1:
            table.insert_rows(row, len(items) - 1, side="below", copy_content=True)
            _join_copied_rows(document, table, row, len(items))
        for offset, item in enumerate(items):
            new_of: dict[str, str] = {}
            for token, loop in tokens.items():
                text = _mark_text(_plain(_lookup(item, loop.field)), token, loop.list_key + "." + loop.field)
                if text is not None:
                    new_of[token] = text
                elif missing != "keep":
                    new_of[token] = ""
            done.replaced += _fill_row(table, row + offset, new_of, all_tokens)
        done.rows += len(items)
        if not any(table.element is seen.element for seen in done.tables):
            done.tables = (*done.tables, table)
    return done


def _let_long_tables_split(document: HwpxDocument, repeated: Sequence[Any]) -> int:
    """Let the tables a repeat made taller than the page run across pages; returns how many.

    Hancom draws a table that is treated as a character (or set not to split) on one page and cuts
    what does not fit; its own add-row does the same (measured on Hancom 2024, #342: 23 of 40 rows
    shown). python-hwpx's ``doc.tables.fix_page_overflow()`` turns that off for the body tables that
    would be cut. Only the tables whose rows were repeated are changed: one that was already cut in
    the template is put back as it was.
    """

    if not repeated:
        return 0
    before = [(table, table.treat_as_char, table.page_split) for table in document.tables.all]
    count = 0
    for fixed in document.tables.fix_page_overflow():
        if any(fixed.element is table.element for table in repeated):
            count += 1
            continue
        for table, treat_as_char, page_split in before:
            if table.element is fixed.element:
                table.treat_as_char = treat_as_char
                table.page_split = page_split
    return count


def _join_copied_rows(document: HwpxDocument, table: Any, row: int, count: int) -> None:
    """Give the copied rows the lines Hancom gives rows it adds below a row.

    Measured on Hancom 2024 (#342, python-hwpx #980). Inside a table a new row takes the bottom
    line of the row above as its top line: below a row whose top line is the double line under
    the heading, the new rows start with the thin line. Below the table's last row it is the other
    way round: the outermost new row is an unchanged copy, which keeps the table's bottom edge,
    and every row above it takes its own top line as its bottom line. A plain copy does neither.
    python-hwpx does this itself once #980 is fixed; then nothing is left to change here.
    """

    rows = table.rows
    last = row + count == len(rows)  # the template row was the table's last row
    changed, source = ("bottom", "top") if last else ("top", "bottom")
    new_id_of: dict[str, str] = {}
    for offset in range(0, count - 1) if last else range(1, count):
        for cell in rows[row + offset].cells:
            base = str(cell.border_fill_id_ref)
            if base not in new_id_of:
                info = cell.border_fill
                if info is None or info.top == info.bottom:
                    new_id_of[base] = base
                else:
                    line = getattr(info, source)
                    new_id_of[base] = str(
                        document.styles.ensure_border_fill(
                            base_border_fill_id_ref=base,
                            sides={changed: {"type": line.type, "width_mm": line.width_mm, "color": line.color}},
                        )
                    )
            if new_id_of[base] != base:
                cell.border_fill_id_ref = new_id_of[base]


def _fill_row(table: Any, row: int, new_of: Mapping[str, str], all_tokens: set[str]) -> int:
    """Fill the marks *new_of* names in the paragraphs directly in the cells of one table row."""

    count = 0
    for cell in table.rows[row].cells:
        for paragraph in cell.paragraphs:
            before = paragraph.text or ""
            hits = [
                (match.start(), match.end(), new_of[match.group(0)])
                for match in _MARK_RE.finditer(before)
                if match.group(0) in new_of
            ]
            if not hits:
                continue
            for start, end, new in reversed(hits):  # from the right, so the earlier positions stay put
                try:
                    # The mark's first character stays and takes the value: one formatting for the value.
                    if end - start > 1:
                        paragraph.replace_range(start + 1, end, "")
                    paragraph.replace_range(start, start + 1, new)
                except HwpxValueError as error:
                    if getattr(error, "code", None) != "paragraph-range-crosses-element":
                        raise
                    continue  # an object inside the mark: left as it is, and reported as unresolved
                count += 1
            left = [item["token"] for item in _find_marks(paragraph.text or "")]
            expected = [item["token"] for item in _find_marks(before) if item["token"] not in new_of]
            if any(token in all_tokens for token in left if token not in expected):
                raise TemplateDataError(
                    "the values of a repeated table row make a variable mark of this template where they are "
                    "put in; it would be replaced again. Remove those characters from the values."
                )
    return count


def _prepare_row_document(document: HwpxDocument, record: Mapping[str, Any]) -> dict[str, int]:
    """What :func:`render_many` does to each row's copy of the template before mail merge fills it."""

    done = _repeat_rows(document, record, missing="blank")
    split = _let_long_tables_split(document, done.tables)
    _gather_marks(document)
    return {"repeatedRows": done.rows, "tablesSetToSplit": split}
