# SPDX-License-Identifier: Apache-2.0
"""One preview and save contract for local document tasks."""

from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import secrets
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ._local_input import (
    Model,
    ProfiledModel,
    Record,
    Rows,
    Stop,
    cell,
    extract,
    names,
    structured,
    text,
    unassigned,
)

if TYPE_CHECKING:
    from ._local_edit import LocalEdit, LocalSlotEdit

Writer = Callable[[Record, Rows, Path], dict[str, Any]]
Save = Callable[[Path], dict[str, Any]]


def _failure(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


@dataclass(frozen=True)
class LocalDraft:
    """An immutable proposal. Preview data is a copy, never the write payload.

    Pass the ID shown for this proposal after a person reviews the changes.
    It detects crossed reviews. It cannot establish human consent.
    """

    _data: str = field(repr=False)
    _save: Save | None = field(repr=False)

    @property
    def ok(self) -> bool:
        return self._save is not None

    def preview(self) -> dict[str, Any]:
        """Return a JSON-compatible snapshot including errors or the review ID."""
        return json.loads(self._data)

    def save_copy(self, output: str | Path, *, review_id: str) -> dict[str, Any]:
        """Recheck the reviewed proposal and publish only a verified copy."""
        from ...errors import HwpDocumentError
        from ...workspace import WorkspaceResolver, publish_document_file
        from ._operations import validate_document

        if self._save is None:
            return self.preview()
        if review_id != self.preview()["reviewId"]:
            return _failure("REVIEW_CHANGED", "검토한 초안과 다릅니다.")
        resolver = WorkspaceResolver.from_environment()
        path = Path(output)
        failed = _failure("INVALID_OUTPUT", "기존 파일을 덮어쓸 수 없습니다. 새 .hwpx 경로를 골라 주세요.")
        if path.suffix.lower() != ".hwpx" or path.is_symlink():
            return failed
        dest = resolver.resolve_output(path)
        if dest.exists() or dest.is_symlink() or dest.suffix.lower() != ".hwpx":
            return failed
        with tempfile.TemporaryDirectory(dir=dest.parent) as folder:
            staged = Path(folder) / "draft.hwpx"
            try:
                result = self._save(staged)
            except ValueError as exc:
                return _failure("INVALID_DRAFT", str(exc))
            if result.get("ok") is not True:
                if "error" in result:
                    return result
                return _failure("SAVE_FAILED", "원본과 저장 결과를 다시 확인해 주세요.")
            if staged.is_symlink() or not staged.is_file() or not validate_document(str(staged))["ok"]:
                return _failure("INVALID_DOCUMENT", "초안 파일을 다시 열어 검증하지 못했습니다.")
            try:
                publish_document_file(dest, staged, resolver=resolver, if_exists="refuse")
            except HwpDocumentError as exc:
                if exc.code != "OUTPUT_ALREADY_EXISTS":
                    raise
                return failed
        return {**result, "saved": True, "output": str(dest), "reviewRequired": True}


def _document(title: str, values: Record, tables: Rows, layout: dict[str, tuple[str, ...]], path: Path) -> dict[str, Any]:
    """Create a compact human-readable record. Write strings as text, never markup."""
    from unicodedata import east_asian_width

    from hwpx import HwpxDocument
    from hwpx.objects import CellMargins

    from ._operations import _save

    def weight(label: str, entries: list[Record]) -> int:
        samples = [label, *(r.get(label, "") for r in entries)]
        longest = max(sum(2 if east_asian_width(c) in "WF" else 1 for c in s) for s in samples)
        return min(24, max(6, longest + 2))

    with HwpxDocument.new() as doc:
        heading = doc.add_paragraph()
        heading.add_run(title, bold=True, size=19, color="#154B57")
        heading.spacing_after_pt = 12
        heading.keep_with_next = True
        for label, value in values.items():
            p = doc.add_paragraph()
            p.spacing_after_pt = 4
            p.alignment = "LEFT"
            p.add_run(label + "   ", bold=True, size=10, color="#205B64")
            p.add_run(value, size=11)
        for name, rows in tables.items():
            caption = doc.add_paragraph()
            caption.add_run(name, bold=True, size=13, color="#154B57")
            caption.spacing_before_pt = 12
            caption.spacing_after_pt = 5
            caption.keep_with_next = True
            cols = layout[name]
            table = doc.add_table(
                rows=len(rows) + 1, cols=len(cols), header_rows=1, height=2250 * (len(rows) + 1),
                in_margins=CellMargins(560, 560, 320, 320),
            )
            table.set_column_widths([weight(col, rows) for col in cols])
            table.set_borders(color="#9CB6B8")
            for j, col in enumerate(cols):
                header = table.cell(0, j)
                header.text = col
                table.set_cell_shading(0, j, "#E2F0F0")
                header.paragraphs[0].runs[0].set_format(bold=True, color="#205B64")
                for i, row in enumerate(rows, 1):
                    table.cell(i, j).text = row.get(col, "")
        doc.tables.fix_page_overflow()
        expected = [(b.id, b.text) for b in doc.text.iter_blocks()]
        if not _save(doc, path):
            return _failure("SAVE_FAILED", "작성한 사본을 안전하게 열 수 없습니다.")
    with HwpxDocument.open(path) as saved:
        if expected != [(b.id, b.text) for b in saved.text.iter_blocks()]:
            return _failure("MISMATCH", "저장된 본문이 초안과 다릅니다.")
        if len(saved.tables.with_nested) != len(tables):
            return _failure("MISMATCH", "표 개수가 달라졌습니다.")
        for table, (name, rows) in zip(saved.tables.with_nested, tables.items()):
            cols = layout[name]
            if (table.row_count, table.column_count) != (len(rows) + 1, len(cols)) or any(
                table.cell(i, j).text != row.get(k, "")
                for i, row in enumerate(rows, 1) for j, k in enumerate(cols)
            ):
                return _failure("MISMATCH", "표의 행이나 값이 달라졌습니다.")
    return {"ok": True, "openSafe": True, "fieldsWritten": len(values),
            "rowsWritten": sum(map(len, tables.values()))}


class LocalTask:
    """A host-defined schema with one workflow for new records and edits.

    A note asks for literal strings. A mapping copies structured values
    without inference. A model can map unfamiliar headers without seeing any
    cell values. Tables passed explicitly to propose are always host data.

    An optional accept_header(name) decides which structured input names may be
    used, even with a previously reviewed mapping. It never receives text values.

    An optional check_values(fields, tables) gets independent copies of the
    proposed strings and rows. Return None to allow a review, or a nonempty
    explanation to stop before asking for approval. It cannot rewrite data.

    A custom writer gets fresh dictionaries and a temporary path. It must
    validate the values at their destinations and report {"ok": True} only on
    success. Choose the writer, file names and schema in trusted host code.
    """

    def __init__(
        self,
        fields: Sequence[str] = (),
        *,
        tables: Mapping[str, Sequence[str]] | None = None,
        required: Sequence[str] = (),
        required_columns: Mapping[str, Sequence[str]] | None = None,
        title: str = "입력 내역",
        writer: Writer | None = None,
        accept_header: Callable[[str], bool] | None = None,
        check_values: Callable[[Record, Rows], str | None] | None = None,
        aliases: Mapping[str, Sequence[str]] | None = None,
    ) -> None:
        if any(v is not None and not isinstance(v, Mapping) for v in (tables, required_columns)):
            raise TypeError("tables and required_columns must map table names to columns")
        self._fields = names(fields)
        self._tables = {k: names(cols) for k, cols in (tables or {}).items()}
        if aliases is not None and not isinstance(aliases, Mapping):
            raise TypeError("aliases must map field names to alternative names")
        self._aliases = {k: names(v) for k, v in (aliases or {}).items()}
        if self._aliases.keys() - set(self._fields).union(*self._tables.values()):
            raise ValueError("aliases must refer to fields or columns in the layout")
        self._required = names(required)
        self._columns = {key: names(cols) for key, cols in (required_columns or {}).items()}
        if any(k not in self._tables or set(v) - set(self._tables[k]) for k, v in self._columns.items()):
            raise ValueError("only registered table columns may be required")
        schema = set(names((*self._fields, *self._tables)))
        if (not schema or not all(self._tables.values()) or not text(title)
                or set(self._required) - schema or (writer is not None and not callable(writer))):
            raise ValueError("check title, fields, tables, writer and required names")
        self._title = title
        if accept_header is not None and not callable(accept_header):
            raise TypeError("accept_header must be callable")
        if check_values is not None and not callable(check_values):
            raise TypeError("check_values must be callable")
        self._check_values = check_values
        self._accept_header = accept_header
        self._writer = writer
        self._editor: LocalEdit | None = None
        self._slots: LocalSlotEdit | None = None
        self._prefixes: Record = {}

    @classmethod
    def edit(
        cls, path: str | Path, fields: Mapping[str, str], *,
        prefixes: Mapping[str, str] | None = None, required: Sequence[str] = (),
    ) -> LocalTask:
        """Bind whole paragraphs or table cells using {block_id: field_name}."""
        from ._local_edit import LocalEdit
        job = cls(tuple(fields.values()), title=Path(path).name, required=required)
        job._editor = LocalEdit(str(path), fields, profile="standard")
        job._prefixes = dict(prefixes or {})
        if job._prefixes.keys() - fields.keys() or any(
            not isinstance(prefix, str) or not job._editor.before[key].startswith(prefix)
            for key, prefix in job._prefixes.items()
        ):
            raise ValueError("fixed prefixes must match the actual source")
        return job

    @classmethod
    def slots(cls, editor: LocalSlotEdit, *, required: Sequence[str] = ()) -> LocalTask:
        """Reuse a host-bound template including repeated slots and protected text."""
        job = cls(editor.fields.labels, title=editor._edit.source.name, required=required,
                  accept_header=editor.accept_header)
        job._slots = editor
        return job

    def schema(self) -> dict[str, Any]:
        """Describe the input layout without source paths, cell values or mutable references."""
        return {
            "fields": list(self._fields),
            "tables": {k: list(v) for k, v in self._tables.items()},
            "required": list(self._required),
            "required_columns": {k: list(v) for k, v in self._columns.items()},
            **({"aliases": {k: list(v) for k, v in self._aliases.items()}} if self._aliases else {}),
        }

    @staticmethod
    def read_fields(source: str) -> Record:
        """Read one literal name=value per line. Keep spaces and additional '=' in values."""
        result: Record = {}
        for i, line in enumerate(source.removeprefix("\ufeff").splitlines(), 1):
            key, equals, value = line.partition("=")
            if not equals or not text(key) or key in result or not cell(value):
                raise ValueError(f"check field line {i}")
            result[key] = value
        if not result:
            raise ValueError("expected one name=value per line")
        return result

    @staticmethod
    def tsv_fields(source: str) -> Record:
        """Read two spreadsheet columns without a header. Quoted values can span lines."""
        content = source.removeprefix("\ufeff").replace("\r\n", "\n")
        reader = csv.reader(io.StringIO(content, newline=""), delimiter="\t", strict=True)
        result: Record = {}
        try:
            for row in reader:
                if len(row) != 2 or not text(row[0]) or row[0] in result or not cell(row[1]):
                    raise ValueError(f"check TSV line {reader.line_num}")
                result[row[0]] = row[1]
        except csv.Error as exc:
            raise ValueError(f"check TSV line {reader.line_num}") from exc
        if not result:
            raise ValueError("expected two columns of field names and values")
        return result

    @staticmethod
    def csv_rows(source: str) -> list[Record]:
        """Read literal CSV with a header. Keep leading zeroes; refuse ragged or blank rows."""
        reader = csv.reader(io.StringIO(source.removeprefix("\ufeff"), newline=""), strict=True)
        try:
            header = names(next(reader, ()))
            rows: list[Record] = []
            for line in reader:
                if len(line) != len(header) or not any(line) or not all(cell(v) for v in line if v):
                    raise ValueError(f"check CSV line {reader.line_num}")
                rows.append({k: v for k, v in zip(header, line) if v})
        except csv.Error as exc:
            raise ValueError(f"check CSV line {reader.line_num}") from exc
        if not rows:
            raise ValueError("expected a header and at least one row")
        return rows

    def _schema_id(self) -> str:
        editing = self._slots is not None or self._editor is not None
        encoded = json.dumps([editing, self.schema()], sort_keys=True)
        return hashlib.sha256(encoded.encode()).hexdigest()

    def bind_headers(
        self, fields: Mapping[str, str], *, tables: Mapping[str, Mapping[str, str]] | None = None,
    ) -> dict[str, Any]:
        """Build a reusable header mapping from explicit human choices, without a model.

        Include every source column, even where names already match. Only
        header names are needed. Restrictions on protected, fixed, and duplicate
        fields are identical to propose(). Check the actual values separately.
        """
        if not isinstance(fields, Mapping) or tables is not None and not isinstance(tables, Mapping):
            raise TypeError("expected field and table mappings")
        columns = {} if tables is None else dict(tables)
        if not all(isinstance(row, Mapping) for row in columns.values()):
            raise TypeError("expected a column mapping per table")
        if not fields and not columns:
            raise ValueError("at least one source header is required")
        schema_id = self._schema_id()
        request = {"fields": dict(fields), "tables": {k: dict(v) for k, v in columns.items()}, "schema": schema_id}
        # Reuse the validation path without receiving real values or filling a document.
        _, _, checked = structured(
            {k: "x" for k in fields},
            {name: [{k: "x" for k in row}] for name, row in columns.items()},
            self._fields, self._tables, None, "lite", request, schema_id, self._accept_header, self._aliases,
        )
        return checked

    def propose(
        self, data: str | Mapping[str, str], *, model: Model | None = None,
        tables: Mapping[str, list[Record]] | None = None, profile: str | None = None,
        mapping: Mapping[str, Any] | None = None, header_profile: str | None = None,
        selected_fields: Sequence[str] | None = None,
    ) -> LocalDraft:
        """Return a review or an explicit refusal. No model receives a path or a write tool.

        The callback receives (prompt, JSON schema) and returns *complete* JSON
        text. The transport must raise on errors, timeouts and truncated replies.
        Pass tables={} to handle all rows outside a free-text request.
        For notes, selected_fields restricts ordinary fields and requires each
        selected field. It does not select any rows, hide the note or change
        table handling. An omitted required field is always an error.
        A previously reviewed mapping can be reused on identical input keys.
        Its headers are checked again and no model is used for those keys.
        LocalChat provides strategies for known models. Other callbacks
        default to lite for text and standard for prefilled fields.
        Use header_profile to choose a different method for unfamiliar headers
        in separate tables, without changing the way a memo is interpreted.
        For a lite memo the callback can receive the generic object schema.
        Only literal values in the host-defined fields can be proposed.
        The compare profile reads a memo twice. It can only select a whole,
        validated answer if the two differ. Every answer still needs review.
        """
        if profile is None:
            if isinstance(model, ProfiledModel):
                memo_strategy, header_strategy = model.profiles
                profile = memo_strategy if isinstance(data, str) else header_strategy
                if header_profile is None:
                    header_profile = header_strategy
            else:
                profile = "lite" if isinstance(data, str) else "standard"
        if profile not in ("lite", "standard", "compare"):
            raise ValueError("choose lite, standard or compare")
        if header_profile is None:
            header_profile = profile
        if header_profile not in ("lite", "standard", "compare"):
            raise ValueError("choose lite, standard or compare for header_profile")
        editing = self._slots is not None or self._editor is not None
        note = data if isinstance(data, str) else None
        try:
            targets = self._fields
            if selected_fields is not None:
                if note is None:
                    raise Stop("INVALID_SELECTION", "일반 칸 선택은 메모에서만 사용하세요.")
                try:
                    selected = set(names(selected_fields))
                except (TypeError, ValueError) as exc:
                    raise Stop("INVALID_SELECTION", "일반 칸 이름을 중복 없이 선택하세요.") from exc
                if not selected or selected.difference(self._fields):
                    raise Stop("INVALID_SELECTION", "양식에 있는 일반 칸을 하나 이상 선택하세요.")
                if (set(self._required) & set(self._fields)) - selected:
                    raise Stop("INVALID_SELECTION", "필수 일반 칸도 선택해야 합니다.")
                targets = tuple(k for k in self._fields if k in selected)
            schema_id = self._schema_id()
            values, records, mapping = structured(
                {} if isinstance(data, str) else data, {} if tables is None else tables,
                self._fields, self._tables, model, header_profile, mapping, schema_id, self._accept_header, self._aliases,
            )
            unused: list[str] = []
            comparison = None
            differences: list[dict[str, Any]] = []
            if note is not None:
                auto = self._tables if tables is None else {}
                if not self._fields and not auto:
                    raise Stop("NO_FIELDS", "입력할 일반 칸이 없습니다. 빈 사전과 명단을 넘겨 주세요.")
                values, extracted, comparison, differences = extract(
                    note, targets, auto, model, profile, editing,
                )
                records.update(extracted)
                unused = unassigned(note, values, extracted)
            missing = set(self._required) - values.keys() - records.keys()
            if selected_fields is not None:
                missing.update(set(targets) - values.keys())
            if missing or not (values or records):
                raise Stop("INCOMPLETE", "채울 값이 부족합니다. " + ", ".join(sorted(missing)))
            for name, columns in self._columns.items():
                for i, row in enumerate(records.get(name, []), 1):
                    absent = set(columns) - row.keys()
                    if absent:
                        raise Stop("INCOMPLETE_ROW", f"{name} {i}행에 필요한 열 " + ", ".join(sorted(absent)))
            values = {k: values[k] for k in self._fields if k in values}
            records = {k: records[k] for k in self._tables if k in records}
            if self._check_values is not None:
                reason = self._check_values(values.copy(), copy.deepcopy(records))
                if reason is not None:
                    if not isinstance(reason, str) or not reason.strip():
                        raise TypeError("check_values must return None or a nonempty message")
                    raise Stop("INVALID_VALUES", reason)
            details: dict[str, Any] = {
                "ok": True, "title": self._title, "operation": "edit" if editing else "new",
                "values": values, "tables": records, "mapping": mapping, "reviewRequired": True,
                "source": "memo" if note is not None else "fields", "unassigned": unused,
            }
            if selected_fields is not None:
                details["selectedFields"] = list(targets)
            if comparison is not None:
                details["comparison"] = comparison
                details["reviewDifferences"] = differences
            info = model.calibration_info() if isinstance(model, ProfiledModel) else None
            if info:
                details["autoModel"] = info
                if note is not None and info["memoMatches"] == 1:
                    details["autoWarning"] = "시험 메모 2건 중 1건만 정확했습니다. 빠진 값과 칸의 의미를 확인하세요."
            save = self._prepare(values, records, details)
        except Stop as exc:
            return LocalDraft(json.dumps(_failure(exc.code, str(exc))), None)
        details["reviewId"] = secrets.token_hex(16)
        return LocalDraft(json.dumps(details, ensure_ascii=False), save)

    def _prepare(self, values: Record, records: Rows, details: dict[str, Any]) -> Save:
        if self._slots is not None:
            editor = self._slots
            # The literal check against the original note happened at extraction.
            # Host-provided values are independent of model output.
            reply = json.dumps(values)
            source = "\n".join(values.values())
            view = editor.preview(reply, source)
            if not view["ok"]:
                raise Stop(view["error"]["code"], view["error"]["message"])
            details["changes"] = view["fields"]
            return lambda p: editor.apply(reply, source, output=str(p), review_id=view["reviewId"])
        if self._editor is not None:
            doc = self._editor
            if hashlib.sha256(doc.source.read_bytes()).digest() != doc.digest:
                raise Stop("STALE", "원본이 바뀌었습니다. 새로 열어 주세요.")
            edits = {
                key: self._prefixes.get(key, "") + values[label]
                for key, label in doc.fields.items() if label in values
            }
            details["changes"] = [
                {"field": doc.fields[key], "before": [doc.before[key]], "after": after}
                for key, after in edits.items() if doc.before[key] != after
            ]
            if not details["changes"]:
                raise Stop("NO_CHANGE", "바뀐 값이 없습니다.")
            payload = json.dumps({"changes": edits})
            return lambda p: doc.apply(payload, output=str(p))
        writer = self._writer
        if writer is not None:
            snapshot = json.dumps((values, records))
            def render(path: Path) -> dict[str, Any]:
                scalar, rows = json.loads(snapshot)
                return writer(scalar, rows, path)
            return render
        title, layout = self._title, self._tables.copy()
        return lambda p: _document(title, values, records, layout, p)
