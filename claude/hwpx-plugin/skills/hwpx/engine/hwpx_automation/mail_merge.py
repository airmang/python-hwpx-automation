# SPDX-License-Identifier: Apache-2.0
"""Batch document generation from a placeholder template (mail merge).

Moved from python-hwpx 6.x (``hwpx.tools.mail_merge`` and the top-level
``hwpx.merge_template_rows`` / ``load_mail_merge_rows`` /
``inspect_mail_merge_placeholders`` / ``MAIL_MERGE_REPORT_VERSION``). Native mail
merge *fields* (``add_mail_merge_field``) and cell fitting (``hwpx.form_fit``) stay
in python-hwpx. This module imports only python-hwpx and the standard library.
"""

from __future__ import annotations

import csv
import json
import os
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from hwpx import HwpxDocument, validate_editor_open_safety

from .configuration import env_int
from .upstream import open_seeded_input, stamp_save_dates
from .workspace import current_workspace_resolver, publish_document_bytes

MAIL_MERGE_REPORT_VERSION = "mail-merge-v1"

# A key starts with a letter of any script (or "_"), so ``{{성명}}`` is a placeholder like ``{{name}}``.
_KEY = r"[^\W\d][\w.-]*"
_PLACEHOLDER_RE = re.compile(
    rf"(?P<brace>\{{\{{\s*(?P<brace_key>{_KEY})\s*\}}\}})"
    rf"|(?P<dollar>\$\{{\s*(?P<dollar_key>{_KEY})\s*\}})"
    rf"|(?P<angle><<\s*(?P<angle_key>{_KEY})\s*>>)"
)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9가-힣._ -]+")

# One run is bounded where data comes in and where results pile up: every document of a
# run is made in memory before the first is written, so these keep one call from taking
# all of the memory. Each can be raised through HWPX_AUTOMATION_MAIL_MERGE_MAX_*.
_DEFAULT_MAX_DATA_BYTES = 20 * 1024 * 1024
_DEFAULT_MAX_ROWS = 10_000
_DEFAULT_MAX_OUTPUT_BYTES = 512 * 1024 * 1024


def _limit(suffix: str, default: int) -> int:
    return max(1, env_int(suffix, default))

ValueSanitizer = Callable[[str], str]


class MailMergeDataError(TypeError, ValueError):
    """Mail-merge data of the wrong shape. A ``ValueError`` too, so the MCP tool reports it as an
    argument error (``INVALID_ARGUMENT``); a ``TypeError`` as it always was for Python callers."""


class MailMergeFilenameCollisionError(ValueError):
    """Two or more outputs of one run would be the same file. Nothing was written.

    ``collisions`` has one entry per file: ``filename`` (as the first row spells it),
    ``rowIndexes`` (1-based, as in the report), ``filenames`` when the rows spell the name
    differently (case), and ``archive: True`` when the ZIP archive itself goes to that name.
    The MCP tool reports it under ``code`` with the collisions in ``details``.
    """

    code = "MAIL_MERGE_FILENAME_COLLISION"

    def __init__(self, collisions: list[dict[str, Any]], *, total: int | None = None) -> None:
        self.collisions = collisions
        self.details: dict[str, Any] = {"collisions": collisions}
        if total is not None and total > len(collisions):
            self.details["collisionCount"] = total
        first = collisions[0]
        rows = ", ".join(str(index) for index in first["rowIndexes"])
        target = "the archive and row" if first.get("archive") else "rows"
        more = f" (and {(total or len(collisions)) - 1} more)" if (total or len(collisions)) > 1 else ""
        super().__init__(
            f"mail merge would write {target} {rows} to the same file {first['filename']!r}{more}; "
            "nothing was written. Put a value that differs in every row into filename_pattern, "
            "for example {index:03d}_{name}.hwpx"
        )


class MailMergePartialWriteError(RuntimeError):
    """Writing the documents of a run stopped part way (a full disk, a file held open).

    Every document was made and checked before the first was written, so this happens only
    while publishing. ``details`` names the files this run did write (``written``; ``replaced``
    are those that replaced a file already there, kept as ``<name>.bak``), the row whose file
    failed (``failedRowIndex``, None for the ZIP archive) and its path.
    """

    code = "MAIL_MERGE_PARTIAL_WRITE"

    def __init__(
        self,
        *,
        written: list[Path],
        replaced: list[Path],
        failed_row: int | None,
        failed_path: Path,
        total: int,
    ) -> None:
        self.details: dict[str, Any] = {
            "written": [str(path) for path in written],
            "writtenCount": len(written),
            "replaced": [str(path) for path in replaced],
            "failedRowIndex": failed_row,
            "failedPath": str(failed_path),
            "plannedCount": total,
        }
        super().__init__(
            f"mail merge wrote {len(written)} of {total} files, then failed to write {failed_path}"
        )


def load_mail_merge_rows(
    data: str | Path | Sequence[Mapping[str, Any]] | Mapping[str, Any],
    *,
    _allow_path: bool = True,
) -> list[dict[str, Any]]:
    """Load mail-merge rows from CSV, JSON, .xlsx/.xlsm, or in-memory mappings."""

    if isinstance(data, (str, Path)):
        if not _allow_path:
            raise MailMergeDataError(
                "nested mail merge data must be rows (a list of mappings), not a file path"
            )
        resolver = current_workspace_resolver()
        path = resolver.resolve(data, must_exist=True) if resolver is not None else Path(data)
        suffix = path.suffix.lower()
        if suffix not in (".csv", ".json", ".xlsx", ".xlsm"):
            raise ValueError(f"unsupported mail merge data file: {path}")
        max_bytes = _limit("MAIL_MERGE_MAX_DATA_BYTES", _DEFAULT_MAX_DATA_BYTES)
        size = path.stat().st_size
        if size > max_bytes:
            raise ValueError(
                f"mail merge data file is {size} bytes, over the limit of {max_bytes} bytes "
                "(HWPX_AUTOMATION_MAIL_MERGE_MAX_DATA_BYTES)"
            )
        if suffix == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as stream:
                return _bounded_rows(dict(row) for row in csv.DictReader(stream))
        if suffix == ".json":
            with path.open("r", encoding="utf-8") as stream:
                payload = json.loads(stream.read(max_bytes + 1))
            return load_mail_merge_rows(payload, _allow_path=False)
        return _load_xlsx_rows(path)

    if isinstance(data, Mapping):
        payload_rows = data.get("rows", data.get("data"))
        if payload_rows is None:
            raise ValueError("mail merge data mapping must contain rows or data")
        return load_mail_merge_rows(payload_rows, _allow_path=False)

    if not isinstance(data, Sequence) or isinstance(data, (bytes, bytearray)):
        raise MailMergeDataError("mail merge data must be rows (a list of mappings), a mapping or a file path")
    _check_row_count(len(data))
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(data):
        if not isinstance(row, Mapping):
            raise MailMergeDataError(f"mail merge row {index} must be a mapping")
        rows.append({str(key): value for key, value in row.items()})
    return rows


def _check_row_count(count: int) -> None:
    max_rows = _limit("MAIL_MERGE_MAX_ROWS", _DEFAULT_MAX_ROWS)
    if count > max_rows:
        raise ValueError(
            f"mail merge data has more than {max_rows} rows "
            "(HWPX_AUTOMATION_MAIL_MERGE_MAX_ROWS)"
        )


def _bounded_rows(rows: Any) -> list[dict[str, Any]]:
    """Collect rows from a reader, stopping as soon as there are more than the limit allows."""

    collected: list[dict[str, Any]] = []
    for row in rows:
        collected.append(row)
        _check_row_count(len(collected))
    return collected


def _load_xlsx_rows(path: Path) -> list[dict[str, Any]]:
    """Read a roster (명부) from the first sheet of an .xlsx/.xlsm workbook.

    The first non-empty row is the header (placeholder keys); each later row is a
    record. Cells are coerced to ``str`` (so ``{{no}}`` from an integer cell merges
    cleanly) and fully-empty rows are dropped. ``openpyxl`` is an optional dependency
    — absent, a clear ImportError tells the caller to install it.
    """

    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - exercised only without openpyxl
        raise ImportError(
            "reading .xlsx rosters requires openpyxl — "
            'install it with: pip install "python-hwpx-automation[xlsx]"'
        ) from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        if sheet is None:
            raise ValueError(f"mail merge workbook has no active sheet: {path}")
        header: list[str] | None = None
        rows: list[dict[str, Any]] = []
        for raw in sheet.iter_rows(values_only=True):
            if raw is None or all(cell is None for cell in raw):
                continue
            if header is None:
                header = [str(cell).strip() if cell is not None else "" for cell in raw]
                continue
            record: dict[str, Any] = {}
            for key, cell in zip(header, raw):
                if not key:
                    continue
                record[key] = "" if cell is None else str(cell)
            rows.append(record)
            _check_row_count(len(rows))
    finally:
        workbook.close()
    return rows


def inspect_mail_merge_placeholders(source: str | Path | HwpxDocument) -> dict[str, Any]:
    """Return placeholders found in a template document."""

    close_doc = False
    if isinstance(source, HwpxDocument):
        document = source
    else:
        document = HwpxDocument.open(source)
        close_doc = True
    try:
        text = _template_text(document)
    finally:
        if close_doc:
            document.close()
    placeholders = _find_placeholders(text)
    keys = sorted({item["key"] for item in placeholders})
    return {
        "report_version": MAIL_MERGE_REPORT_VERSION,
        "placeholderCount": len(placeholders),
        "keys": keys,
        "placeholders": placeholders,
    }


def _iter_cells(document: HwpxDocument) -> list[Any]:
    """Every table cell in *document*, descending into nested tables."""

    cells: list[Any] = []

    def _walk_para(paragraph: Any) -> None:
        for table in getattr(paragraph, "tables", None) or []:
            for row in getattr(table, "rows", None) or []:
                for cell in getattr(row, "cells", None) or []:
                    cells.append(cell)
                    for cell_para in getattr(cell, "paragraphs", None) or []:
                        _walk_para(cell_para)

    for paragraph in document.paragraphs:
        _walk_para(paragraph)
    return cells


def _measure_placeholder_slots(
    document: HwpxDocument,
    placeholders: Sequence[Mapping[str, Any]],
    *,
    max_lines: int,
) -> dict[str, Any]:
    """Template-once-measure: each placeholder token -> its *narrowest* containing
    cell's :class:`hwpx.form_fit.SlotMetrics` (advance-model, no oracle). Tokens that
    live outside a measurable cell (free body text) get no slot, so their fit stays
    *unverified* (never a hard fail) — the same honesty as ``fill_form_field`` with no
    box_width.
    """

    from hwpx.form_fit import resolve_slot_metrics

    cells = _iter_cells(document)
    slots: dict[str, Any] = {}
    for placeholder in placeholders:
        token = str(placeholder["token"])
        best = None
        for cell in cells:
            try:
                cell_text = cell.text
            except Exception:  # pragma: no cover - defensive on odd cells
                continue
            if token in cell_text:
                metrics = resolve_slot_metrics(cell, document, max_lines=max_lines)
                if best is None or metrics.available_width < best.available_width:
                    best = metrics
        if best is not None:
            slots[token] = best
    return slots


def merge_template_rows(
    template: str | Path,
    data: str | Path | Sequence[Mapping[str, Any]] | Mapping[str, Any],
    *,
    output_dir: str | Path | None = None,
    filename_pattern: str = "{index:03d}.hwpx",
    zip_path: str | Path | None = None,
    strict: bool = False,
    split_newlines: bool = True,
    fit_policy: Any | None = None,
    max_lines: int = 1,
    value_sanitizer: ValueSanitizer | None = None,
    _prepare_document: Callable[[HwpxDocument, int], Mapping[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Generate one HWPX per row from a placeholder template.

    Supported placeholder forms are ``{{field}}``, ``${field}``, and
    ``<<field>>``. Missing values are reported per row; by default documents are
    still generated so an operator can inspect the partial output. Set
    ``strict=True`` to skip rows with missing required data.

    When *fit_policy* (a :class:`hwpx.form_fit.FitPolicy`) is given the batch
    is **fit-aware**: each placeholder's slot is measured **once** from the template
    (advance-model, no per-record oracle) and every record's value is fit against it.
    A value that would overflow its slot, or a row missing a required field, is
    isolated into ``needsReview[]`` / ``skipped[]`` with a reason — never silently
    truncated, never corrupting the rest of the batch (FR-004).

    Every row's output name is worked out first. When two rows that would be written (or a row
    and *zip_path*) name the same file — the same name, or names that differ only in case —
    :class:`MailMergeFilenameCollisionError` is raised and nothing is written: the second
    document would replace the first. A file that was already in the output folder is kept as
    ``<name>.bak`` and replaced.
    """

    template_path = Path(template)
    rows = load_mail_merge_rows(data)
    if not rows:
        raise ValueError("mail merge requires at least one data row")

    resolver = current_workspace_resolver()
    output_root = Path(output_dir) if output_dir is not None else template_path.with_suffix("").parent / "mail_merge_out"
    if resolver is not None:
        output_root = resolver.resolve(output_root, must_exist=False)

    placeholder_report = inspect_mail_merge_placeholders(template_path)
    placeholders = list(placeholder_report["placeholders"])
    required_keys = sorted({str(item["key"]) for item in placeholders})

    # template-once-measure: one slot measurement reused across every record.
    slots: dict[str, Any] = {}
    if fit_policy is not None:
        measure_doc = HwpxDocument.open(template_path)
        try:
            slots = _measure_placeholder_slots(measure_doc, placeholders, max_lines=max_lines)
        finally:
            measure_doc.close()

    # Every output name of the run is worked out before anything is written.
    planned: list[tuple[int, dict[str, Any], list[str], Path]] = []
    for index, row in enumerate(rows, start=1):
        missing_keys = [key for key in required_keys if _is_missing(row.get(key))]
        filename = _format_filename(filename_pattern, row=row, index=index)
        out_path = output_root / filename
        if out_path.suffix.lower() != ".hwpx":
            out_path = out_path.with_suffix(".hwpx")
        if out_path.parent != output_root:  # every output lies in the folder asked for, nowhere else
            raise ValueError(f"row {index}: the output name does not name a file in output_dir")
        planned.append((index, row, missing_keys, out_path))
    zip_target = Path(zip_path) if zip_path is not None else None
    if zip_target is not None and resolver is not None:
        zip_target = resolver.resolve(zip_target, must_exist=False)
    _refuse_filename_collisions(
        [(index, out_path) for index, _row, missing_keys, out_path in planned if not (strict and missing_keys)],
        zip_path=zip_target,
    )
    # The output folder is made by the first publish: a run that fails before it leaves none.

    row_reports: list[dict[str, Any]] = []
    generated: list[tuple[int, Path, bytes]] = []
    max_output_bytes = _limit("MAIL_MERGE_MAX_OUTPUT_BYTES", _DEFAULT_MAX_OUTPUT_BYTES)
    output_bytes = 0
    for index, row, missing_keys, out_path in planned:
        if strict and missing_keys:
            row_reports.append(
                {
                    "rowIndex": index,
                    "filename": str(out_path),
                    "created": False,
                    "replacedCount": 0,
                    "missingKeys": missing_keys,
                    "unresolvedPlaceholders": [item["token"] for item in placeholders if item["key"] in missing_keys],
                    "openSafety": None,
                    "fitFields": [],
                    "maskedFields": [],
                    "reasons": ["missing_required"],
                    "ok": False,
                }
            )
            continue

        # Every record opens the template with its seed: same template and rows, same files.
        document = open_seeded_input(template_path)
        replaced_count = 0
        if _prepare_document is not None:
            # hwpx_automation.template readies each row's copy of the template; mail merge passes none.
            # What it filled itself and found missing or left over is added to the row's report.
            try:
                prepared = _prepare_document(document, index) or {}
            except BaseException:
                document.close()
                raise
            missing_keys = [*missing_keys, *(key for key in prepared.get("missingKeys", ()) if key not in missing_keys)]
            left_by_prepare = list(prepared.get("unresolvedPlaceholders", ()))
            replaced_count += int(prepared.get("replacedCount", 0))
        else:
            left_by_prepare = []
        fit_fields: list[dict[str, Any]] = []
        masked_fields: list[str] = []
        try:
            for placeholder in placeholders:
                key = str(placeholder["key"])
                token = str(placeholder["token"])
                value = "" if _is_missing(row.get(key)) else str(row.get(key))
                if value_sanitizer is not None:
                    sanitized_value = value_sanitizer(value)
                    if sanitized_value != value and key not in masked_fields:
                        masked_fields.append(key)
                    value = sanitized_value
                if not split_newlines:
                    value = value.replace("\r\n", " ").replace("\n", " ")
                apply_value = value
                if fit_policy is not None and value and token in slots:
                    fit_result = _fit_value(value, slots[token], fit_policy, field_id=key)
                    apply_value = fit_result.applied_value
                    if (not fit_result.ok) or fit_result.overflow_detected:
                        fit_fields.append(_fit_field_report(key, fit_result))
                replaced_count += _replace_token(document, token, apply_value)
            stamp_save_dates(document)  # Hangul's save dates: ModifiedDate now, CreatedDate kept
            # Every document of the run is made in memory first: a row that fails leaves no file.
            buffer = BytesIO()
            receipt = document.save(buffer, format="hwpx")
            payload = buffer.getvalue()
        finally:
            document.close()
        output_bytes += len(payload)
        if output_bytes > max_output_bytes:
            # Nothing has been written yet: the run stops before its documents use all memory.
            raise ValueError(
                f"mail merge documents reach {output_bytes} bytes by row {index}, over the limit of "
                f"{max_output_bytes} bytes (HWPX_AUTOMATION_MAIL_MERGE_MAX_OUTPUT_BYTES); nothing was written"
            )

        # The save's receipt carries the editor-open safety report it reached for the bytes it
        # wrote (python-hwpx 7.0); the bytes are checked again only when the receipt has none.
        safety = receipt.editor_open_safety
        open_safety = (safety if safety is not None else validate_editor_open_safety(payload)).to_dict()
        unresolved = [*_unresolved_placeholders(payload), *left_by_prepare]
        reasons: list[str] = []
        if missing_keys:
            reasons.append("missing_required")
        if fit_fields:
            reasons.append("overflow")
        if unresolved:
            reasons.append("unresolved_placeholder")
        if not bool(open_safety["ok"]):
            reasons.append("open_safety")
        row_ok = not reasons
        row_reports.append(
            {
                "rowIndex": index,
                "filename": str(out_path),
                "created": True,
                "replacedCount": replaced_count,
                "missingKeys": missing_keys,
                "unresolvedPlaceholders": unresolved,
                "openSafety": open_safety,
                "fitFields": fit_fields,
                "maskedFields": masked_fields,
                "reasons": reasons,
                "ok": row_ok,
            }
        )
        generated.append((index, out_path, payload))

    # Then they are published, one by one, through the publish module (a document already at a
    # name stays as .bak). A failure part way names the files this run did write.
    generated_paths: list[Path] = []
    replaced_paths: list[Path] = []
    for index, out_path, payload in generated:
        try:
            guard = resolver.capture_output(out_path, create_parents=True) if resolver is not None else None
            receipt_ = publish_document_bytes(out_path, payload, resolver=resolver, guard=guard)
        except Exception as exc:
            raise MailMergePartialWriteError(
                written=generated_paths,
                replaced=replaced_paths,
                failed_row=index,
                failed_path=out_path,
                total=len(generated),
            ) from exc
        generated_paths.append(out_path)
        if receipt_.replaced:
            replaced_paths.append(out_path)

    zip_result: dict[str, Any] | None = None
    if zip_target is not None:
        zip_file = zip_target
        stream = BytesIO()
        with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
            for _index, path, payload in generated:
                archive.writestr(path.name, payload)
        try:
            # A file already at the archive's name stays as .bak too.
            zip_guard = resolver.capture_output(zip_file, create_parents=True) if resolver is not None else None
            publish_document_bytes(zip_file, stream.getvalue(), resolver=resolver, guard=zip_guard)
        except Exception as exc:
            raise MailMergePartialWriteError(
                written=generated_paths,
                replaced=replaced_paths,
                failed_row=None,
                failed_path=zip_file,
                total=len(generated),
            ) from exc
        zip_result = {
            "path": str(zip_file),
            "entryCount": len(generated_paths),
            "entries": [path.name for path in generated_paths],
        }

    rows_with_issues = [
        report["rowIndex"] for report in row_reports if report.get("reasons")
    ]
    # per-record isolation (FR-004): skipped = never generated; needsReview = generated
    # but flagged. Reasons let an operator act without scanning the whole batch.
    skipped = [
        {
            "rowIndex": report["rowIndex"],
            "reasons": report.get("reasons", []),
            "missingKeys": report.get("missingKeys", []),
        }
        for report in row_reports
        if not report["created"]
    ]
    needs_review = [
        {
            "rowIndex": report["rowIndex"],
            "filename": report["filename"],
            "reasons": report.get("reasons", []),
            "fitFields": report.get("fitFields", []),
            "missingKeys": report.get("missingKeys", []),
            "unresolvedPlaceholders": report.get("unresolvedPlaceholders", []),
        }
        for report in row_reports
        if report["created"] and report.get("reasons")
    ]
    open_safety_summary = _open_safety_summary(row_reports, created_count=len(generated_paths))
    return {
        "report_version": MAIL_MERGE_REPORT_VERSION,
        "template": str(template_path),
        "outputDir": str(output_root),
        "filenamePattern": filename_pattern,
        "placeholderKeys": required_keys,
        "fitAware": fit_policy is not None,
        "measuredSlots": sorted(slots.keys()),
        "rowCount": len(rows),
        # Files this run wrote (each row that was not skipped wrote exactly one).
        "createdCount": len(generated_paths),
        # Of those, the ones that replaced a file already there (kept as <name>.bak).
        "replacedCount": len(replaced_paths),
        "rowsWithIssues": rows_with_issues,
        "needsReview": needs_review,
        "skipped": skipped,
        "ok": not rows_with_issues and len(generated_paths) == len(rows),
        "openSafety": open_safety_summary,
        "verification": {
            "openSafety": open_safety_summary,
            "createdCount": len(generated_paths),
            "rowCount": len(rows),
            "rowsWithIssues": rows_with_issues,
            "zip": zip_result,
        },
        "rows": row_reports,
        "zip": zip_result,
    }


_MAX_REPORTED_COLLISIONS = 20


def _same_file_key(path: Path) -> str:
    """One key for the paths that are one file on Windows, whatever system this runs on.

    Windows file names do not tell upper case from lower case, and a document sent to a Windows
    user lands there. The Unicode form is folded too (macOS does not tell the forms apart).
    """

    return unicodedata.normalize("NFC", os.path.normpath(os.path.abspath(path))).casefold()


def _refuse_filename_collisions(outputs: Sequence[tuple[int, Path]], *, zip_path: Path | None) -> None:
    """Raise when two rows of this run, or a row and the archive, would be written to one file.

    Called before the output folder is made, so a refused run leaves nothing behind. A file that
    was already in the folder is not a collision: it is kept as ``.bak`` when its name is written.
    """

    by_file: dict[str, list[tuple[int, Path]]] = {}
    for index, out_path in outputs:
        by_file.setdefault(_same_file_key(out_path), []).append((index, out_path))
    archive_key = _same_file_key(zip_path) if zip_path is not None else None

    collisions: list[dict[str, Any]] = []
    for key, writers in by_file.items():
        archive_here = key == archive_key
        if len(writers) < 2 and not archive_here:
            continue
        spellings = list(dict.fromkeys(path.name for _index, path in writers))
        if archive_here and zip_path is not None and zip_path.name not in spellings:
            spellings.append(zip_path.name)
        collision: dict[str, Any] = {"filename": spellings[0]}
        if len(spellings) > 1:
            collision["filenames"] = spellings
        collision["rowIndexes"] = [index for index, _path in writers]
        if archive_here:
            collision["archive"] = True
        collisions.append(collision)
    if collisions:
        raise MailMergeFilenameCollisionError(
            collisions[:_MAX_REPORTED_COLLISIONS], total=len(collisions)
        )


def _find_placeholders(text: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for match in _PLACEHOLDER_RE.finditer(text):
        key = match.group("brace_key") or match.group("dollar_key") or match.group("angle_key")
        token = match.group(0)
        if not key or (token, key) in seen:
            continue
        seen.add((token, key))
        found.append({"token": token, "key": key})
    return found


def _unresolved_placeholders(path: Path | bytes) -> list[str]:
    document = HwpxDocument.open(path)
    try:
        text = _template_text(document)
    finally:
        document.close()
    return [item["token"] for item in _find_placeholders(text)]


def _template_text(document: HwpxDocument) -> str:
    """The text of every place :func:`_replace_token` replaces in, one paragraph per line.

    That is what ``doc.text.replace(..., everywhere=True)`` reaches — body, table cells (nested
    too), text boxes, captions, headers, footers, notes, master pages — plus 덧말 main/sub text.
    Finding placeholders and counting the ones left over over the same places keeps a token in a
    header from going unseen (and the row from passing while it is still there).

    Each part (a section, then each master page) gives its paragraphs, then its 덧말 text.
    """

    parts = [*document.sections, *document.parts.master_pages]
    # A section and a master page object is the same object wherever it is reached from.
    lines_of: dict[int, list[str]] = {id(part): [] for part in parts}
    rubies_of: dict[int, list[str]] = {id(part): [] for part in parts}
    for place in document.text.iter_paragraphs():
        if place.where == "memo":
            continue
        # A paragraph's text is its own runs only: nested paragraphs come on their own.
        lines_of[id(place.paragraph.section)].append(place.paragraph.text)
    for part, ruby in _ruby_places(document):
        rubies_of[part].extend(text for text in (ruby.text, ruby.ruby_text) if text)

    lines: list[str] = []
    for part in parts:
        lines.extend(lines_of[id(part)])
        lines.extend(rubies_of[id(part)])
    return "\n".join(lines)


def _open_safety_summary(row_reports: Sequence[Mapping[str, Any]], *, created_count: int) -> dict[str, Any]:
    checked = 0
    failures: list[dict[str, Any]] = []
    for row in row_reports:
        open_safety = row.get("openSafety")
        if not isinstance(open_safety, Mapping):
            continue
        checked += 1
        if not bool(open_safety.get("ok")):
            failures.append(
                {
                    "rowIndex": row.get("rowIndex"),
                    "filename": row.get("filename"),
                    "summary": open_safety.get("summary"),
                }
            )
    return {
        "ok": checked == created_count and not failures,
        "checkedCount": checked,
        "failureCount": len(failures),
        "failures": failures,
    }


def _replace_token(document: HwpxDocument, token: str, value: str) -> int:
    """Replace *token* wherever the export that finds placeholders reads text.

    ``doc.text.replace(..., everywhere=True)`` reaches what Hancom's find and
    replace reaches: body text, table cells (nested ones too), text boxes,
    captions, headers, footers and notes, and a token split over runs of
    different formatting. A 덧말's main and sub text are plain element text, so
    they are replaced here. The unresolved-placeholder check reads the export,
    so a token left in any of these would fail the row.
    """

    count = document.text.replace(token, value, everywhere=True)
    for _part, ruby in _ruby_places(document):
        if token in ruby.text:
            count += ruby.text.count(token)
            ruby.text = ruby.text.replace(token, value)
        if token in ruby.ruby_text:
            count += ruby.ruby_text.count(token)
            ruby.ruby_text = ruby.ruby_text.replace(token, value)
    return int(count)


def _ruby_places(document: HwpxDocument) -> list[tuple[int, Any]]:
    """Every 덧말 of the document with the part (section or master page) it is in.

    The one list both :func:`_template_text` (finding and counting placeholders) and
    :func:`_replace_token` (replacing them) read, so the two cannot reach different places.
    A 덧말 in a memo body counts too (it is in the part); the memo's own text does not.
    """

    return [
        (id(place.paragraph.section), ruby)
        for place in document.text.iter_paragraphs()
        for ruby in place.paragraph.rubies
    ]


def _fit_value(value: str, slot: Any, fit_policy: Any, *, field_id: str) -> Any:
    """Fit *value* into *slot* under *fit_policy* (advance-model FitEngine)."""

    from hwpx.form_fit import FitEngine

    return FitEngine().fit(value, slot, fit_policy, field_id=field_id)


def _fit_field_report(key: str, fit_result: Any) -> dict[str, Any]:
    """Compact per-field overflow record for ``needsReview`` (with retry advice)."""

    return {
        "key": key,
        "overflowDetected": bool(getattr(fit_result, "overflow_detected", False)),
        "confidence": getattr(fit_result, "confidence", "high"),
        "appliedValue": getattr(fit_result, "applied_value", None),
        "advice": fit_result.suggested_retry(),
    }


def _is_missing(value: Any) -> bool:
    return value is None or str(value) == ""


_FILENAME_PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
_SAFE_FORMAT_SPEC_RE = re.compile(r"^(0)?([1-9]\d?)d?$")
_MAX_FORMAT_WIDTH = 16


def _format_filename(pattern: str, *, row: Mapping[str, Any], index: int) -> str:
    values = _FormatValues(row, index=index)

    def _replace(match: re.Match[str]) -> str:
        expr = match.group(1)
        if not expr:
            raise ValueError("empty placeholder in filename_pattern")
        if ":" in expr:
            key, spec = expr.split(":", 1)
        else:
            key, spec = expr, ""
        if not key or any(ch in key for ch in ".[]!"):
            raise ValueError(f"unsupported placeholder key in filename_pattern: {key!r}")
        raw_value = values[key]
        if not spec:
            return str(raw_value)
        spec_match = _SAFE_FORMAT_SPEC_RE.fullmatch(spec)
        if spec_match is None:
            raise ValueError(f"unsupported format specifier in filename_pattern: {spec!r}")
        zero_pad = bool(spec_match.group(1))
        width = int(spec_match.group(2))
        if width < 1 or width > _MAX_FORMAT_WIDTH:
            raise ValueError(f"filename_pattern format width must be 1..{_MAX_FORMAT_WIDTH}")
        try:
            numeric = int(raw_value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"numeric format specifier requires integer value for {key!r}") from exc
        return f"{numeric:0{width}d}" if zero_pad else f"{numeric:{width}d}"

    filename = _FILENAME_PLACEHOLDER_RE.sub(_replace, pattern)
    if "{" in filename or "}" in filename:
        raise ValueError("unmatched brace in filename_pattern")
    name = _SAFE_FILENAME_RE.sub("_", Path(str(filename)).name.strip())
    # Only dots or blanks names no file: "." is the folder itself and ".." its parent (``out/.`` with
    # the suffix added became ``out.hwpx`` beside the folder). The row's number stands in.
    return name if name.strip(". ") else f"{index:03d}.hwpx"


class _FormatValues(dict[str, Any]):
    def __init__(self, row: Mapping[str, Any], *, index: int) -> None:
        super().__init__({str(key): value for key, value in row.items()})
        self["index"] = index
        self["index0"] = index - 1

    def __missing__(self, key: str) -> str:
        return ""


__all__ = [
    "MAIL_MERGE_REPORT_VERSION",
    "MailMergeFilenameCollisionError",
    "ValueSanitizer",
    "inspect_mail_merge_placeholders",
    "load_mail_merge_rows",
    "merge_template_rows",
]
