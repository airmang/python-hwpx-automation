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

    from hwpx_automation.template import inspect_template, render_many, render_template

    inspect_template("양식.hwpx")["keys"]
    render_template("양식.hwpx", {"학생": {"이름": "홍길동"}}, output="결과.hwpx")
    render_many("양식.hwpx", df, output_dir="out", filename_pattern="{이름}.hwpx")

표 줄 반복, 조건, 값 서식(``{{금액|comma}}``)은 아직 없다(python-hwpx-automation #342 의 뒤 단계).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from io import BytesIO
from pathlib import Path
from typing import Any, Literal

from hwpx import HwpxDocument, validate_editor_open_safety

from .mail_merge import (
    _PLACEHOLDER_RE,
    MailMergeDataError,
    _check_row_count,
    _find_placeholders,
    _replace_token,
    _template_text,
    _unresolved_placeholders,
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
    끊은 경우다. 그런 글은 렌더가 건드리지 않고 문서에 그대로 남는다.
    """

    if isinstance(source, HwpxDocument):
        text = _template_text(source)
    else:
        document = HwpxDocument.open(_template_source(source))
        try:
            text = _template_text(document)
        finally:
            document.close()
    placeholders = _find_placeholders(text)
    known = {item["token"] for item in placeholders}
    problems: list[dict[str, str]] = []
    seen: set[str] = set()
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

    빠진 값(없는 키, ``None``, 빈 글, ``NaN``·``NaT``·``pd.NA``)은 *missing* 을 따른다. 기본
    ``"error"`` 는 아무것도 만들기 전에 :class:`TemplateMissingVariableError` 를 낸다. 값이
    dict 나 목록인 변수(표 줄 반복은 아직 없다), 양식의 다른 변수 표시를 품은 값은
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
        template_text = _template_text(document)
        placeholders = _find_placeholders(template_text)
        keys = sorted({item["key"] for item in placeholders})
        values, missing_keys = _resolve(record, keys)
        if missing_keys and missing == "error":
            raise TemplateMissingVariableError(missing_keys)
        _refuse_tokens_in_values(values, placeholders)
        _refuse_marks_made_by_values(template_text, placeholders, values, keep_missing=missing == "keep")
        # A mark that stays (missing="keep") keeps its runs as they are.
        _gather_marks(
            document,
            [item["token"] for item in placeholders if item["key"] in values or missing != "keep"],
        )

        replaced = 0
        kept: list[str] = []
        for item in placeholders:
            key, token = item["key"], item["token"]
            if key in values:
                replaced += _replace_token(document, token, values[key])
            elif missing == "keep":
                kept.append(token)
            else:
                replaced += _replace_token(document, token, "")
        stamp_save_dates(document)
        buffer = BytesIO()
        receipt = document.save(buffer, format="hwpx")
        payload = buffer.getvalue()
    finally:
        document.close()

    safety = receipt.editor_open_safety
    open_safety = (safety if safety is not None else validate_editor_open_safety(payload)).to_dict()
    unresolved = [token for token in _unresolved_placeholders(payload) if token not in kept]
    output_path: Path | None = None
    if output is not None:
        output_path = publish_document_bytes(output, payload).path
    return TemplateRenderResult(
        data=payload,
        output_path=output_path,
        keys=tuple(keys),
        replaced_count=replaced,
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
    finally:
        document.close()
    placeholders = _find_placeholders(template_text)
    keys = sorted({item["key"] for item in placeholders})

    flat_rows: list[dict[str, Any]] = []
    first_missing: tuple[int, list[str]] | None = None
    missing_rows = 0
    for index, record in enumerate(records, start=1):
        values, missing_keys = _resolve(record, keys)
        _refuse_tokens_in_values(values, placeholders, row_index=index)
        _refuse_marks_made_by_values(template_text, placeholders, values, keep_missing=False, row_index=index)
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

    return merge_template_rows(
        Path(template),
        flat_rows,
        output_dir=output_dir,
        filename_pattern=filename_pattern,
        zip_path=zip_path,
        _prepare_document=_gather_marks,
    )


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
        tokens = [item["token"] for item in _find_placeholders(text)]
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


def _resolve(record: Mapping[str, Any], keys: Sequence[str]) -> tuple[dict[str, str], list[str]]:
    """``(key -> text, keys with no value)`` for the template's *keys*."""

    values: dict[str, str] = {}
    missing: list[str] = []
    for key in keys:
        value = _plain(_lookup(record, key))
        text = _scalar_text(value)
        if text is not None:
            values[key] = text
        elif _is_absent(value) or (isinstance(value, str) and not value):
            missing.append(key)
        else:
            raise TemplateDataError(
                f"template variable {key!r} names a {type(value).__name__}, not a single value; "
                "point at one value (for example 'items.0.name'). Row loops are not supported yet."
            )
    return values, missing


def _refuse_tokens_in_values(
    values: Mapping[str, str], placeholders: Sequence[Mapping[str, str]], *, row_index: int | None = None
) -> None:
    """Refuse a value holding one of the template's own tokens: a later replacement would fill it."""

    tokens = [item["token"] for item in placeholders]
    for key, text in values.items():
        if any(token in text for token in tokens):
            where = "" if row_index is None else f" (row {row_index})"
            raise TemplateDataError(
                f"the value of {key!r}{where} holds a variable mark of this template; "
                "it would be replaced again. Remove the mark from the value."
            )


def _refuse_marks_made_by_values(
    template_text: str,
    placeholders: Sequence[Mapping[str, str]],
    values: Mapping[str, str],
    *,
    keep_missing: bool,
    row_index: int | None = None,
) -> None:
    """Refuse values that make a variable mark where they meet each other or the template's text.

    The marks are replaced one after another, so ``{{a}}{{b}}`` filled with ``{`` and ``{c}}`` would
    read ``{{c}}`` by the time ``c`` is replaced and take its value. Replacing in the template's text
    the same way and all at once must give the same text; when it does not, nothing is written.
    """

    if not any(ch in text for text in values.values() for ch in "{}$<>"):
        return
    new_of: dict[str, str] = {}
    for item in placeholders:
        if item["key"] in values:
            new_of[item["token"]] = values[item["key"]]
        elif not keep_missing:
            new_of[item["token"]] = ""
    one_by_one = template_text
    for token, new in new_of.items():
        one_by_one = one_by_one.replace(token, new)
    at_once = _PLACEHOLDER_RE.sub(lambda match: new_of.get(match.group(0), match.group(0)), template_text)
    if one_by_one != at_once:
        where = "" if row_index is None else f" (row {row_index})"
        raise TemplateDataError(
            f"the values{where} make a variable mark of this template where they are put in "
            "(a '{{', '${' or '<<' completed by a neighbouring value or the template's text); "
            "it would be replaced again. Remove those characters from the values."
        )
