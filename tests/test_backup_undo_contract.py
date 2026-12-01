# SPDX-License-Identifier: Apache-2.0
"""The backup and undo contract (#242).

* A write backs up the file it replaces only after its new bytes passed every check and are in
  place, so a refused or failed write leaves neither a ``.bak`` nor any other file.
* Every write in place keeps the same ``.bak`` (with its undo record, ``<name>.bak.json``).
* ``undo_last_edit`` refuses a ``.bak`` that is not the state from just before the current file
  (``UNDO_BACKUP_STALE``) and says which revisions it swapped.
* For every tool that writes in place: edit A, then edit B with that tool, then undo -> the
  document is exactly as it was after A.

Every document here is synthetic.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable

import pytest
from test_existing_outputs import PNG, _edit_plan, _run, _set_command, _source

from hwpx_automation import server
from hwpx_automation import storage as storage_module
from hwpx_automation.office.rendering import oracle as rendering_oracle
from hwpx_automation.workspace import undo_record_path_for


@pytest.fixture(autouse=True)
def _no_live_renderer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rendering_oracle.WindowsComOracle, "available", lambda self: False)
    monkeypatch.setattr(rendering_oracle.MacHancomOracle, "available", lambda self: False)


def _revision(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _names(folder: Path) -> list[str]:
    return sorted(entry.name for entry in folder.iterdir())


def _contents(folder: Path) -> dict[str, bytes]:
    return {entry.name: entry.read_bytes() for entry in folder.iterdir() if entry.is_file()}


def _document(tmp_path: Path) -> Path:
    folder = tmp_path / "documents"
    folder.mkdir()
    return _source(folder / "form.hwpx")


def _ok(result: Any) -> dict[str, Any]:
    if hasattr(result, "model_dump"):
        result = result.model_dump(by_alias=True)
    assert isinstance(result, dict)
    assert result.get("ok", True) is not False, result
    return result


FILL = [{"op": "fill_cell", "tableIndex": 0, "row": 1, "col": 1, "text": "ZETA cell"}]

# Each tool writes the document in place. Edit A is always add_paragraph.
IN_PLACE_TOOLS: dict[str, Callable[[Path], Any]] = {
    "add_paragraph": lambda s: server.add_paragraph(str(s), "ZETA synthetic paragraph"),
    "insert_paragraph": lambda s: server.insert_paragraph(str(s), 0, "ZETA synthetic paragraph"),
    "delete_paragraph": lambda s: server.delete_paragraph(str(s), 1),
    "add_heading": lambda s: server.add_heading(str(s), "ZETA synthetic heading", 1),
    "add_page_break": lambda s: server.add_page_break(str(s)),
    "add_table": lambda s: server.add_table(str(s), 1, 1),
    "set_table_cell_text": lambda s: server.set_table_cell_text(str(s), 0, 1, 1, "ZETA cell"),
    "search_and_replace": lambda s: server.search_and_replace(str(s), "ALPHA", "ZETA"),
    "replace_in_paragraph": lambda s: server.replace_in_paragraph(str(s), "ALPHA", "ZETA", paragraph_index=0),
    "format_text": lambda s: server.format_text(str(s), 0, 0, 5, bold=True),
    "set_paragraph_format": lambda s: server.set_paragraph_format(str(s), paragraph_index=0, alignment="CENTER"),
    "set_page_setup": lambda s: server.set_page_setup(str(s), orientation="landscape"),
    "set_header_footer": lambda s: server.set_header_footer(str(s), "header", text="ZETA header"),
    "set_page_number": lambda s: server.set_page_number(str(s)),
    "add_memo": lambda s: server.add_memo(str(s), paragraph_index=0, text="ZETA memo"),
    "insert_picture": lambda s: server.insert_picture(str(s), PNG),
    "replace_picture": lambda s: server.replace_picture(str(s), image_base64=PNG),
    "add_form_field": lambda s: server.add_form_field(str(s), "zeta", paragraph_index=0),
    "merge_table_cells": lambda s: server.merge_table_cells(str(s), 0, 0, 0, 0, 1),
    "create_custom_style": lambda s: server.create_custom_style(str(s), "ZetaStyle", bold=True),
    "set_list_format": lambda s: server.set_list_format(str(s), paragraph_index=0),
    "apply_table_ops": lambda s: server.apply_table_ops(str(s), FILL),
    "apply_body_ops": lambda s: server.apply_body_ops(
        str(s), [{"op": "replace_text", "find": "ALPHA", "replace": "ZETA"}]
    ),
    "byte_preserving_patch": lambda s: server.byte_preserving_patch(
        str(s), [{"paragraphIndex": 0, "text": "ZETA synthetic patch"}]
    ),
    "run_edit_plan(output=source)": lambda s: server.run_edit_plan(_edit_plan(s, s)),
    "apply_document_commands(output=input)": lambda s: server.apply_document_commands(
        str(s), str(s), _set_command(s), overwrite=True
    ),
}


@pytest.mark.parametrize("tool", list(IN_PLACE_TOOLS))
def test_edit_a_then_b_then_undo_is_the_state_after_a(tmp_path: Path, tool: str) -> None:
    document = _document(tmp_path)
    folder = document.parent
    _ok(server.add_paragraph(str(document), "EPSILON synthetic edit A"))
    after_a = document.read_bytes()
    before_b = set(_names(folder))

    _ok(IN_PLACE_TOOLS[tool](document))
    after_b = document.read_bytes()
    assert after_b != after_a, "edit B changed nothing"
    # The write in place kept the bytes it replaced as .bak, with its undo record; nothing else.
    assert (folder / "form.hwpx.bak").read_bytes() == after_a
    assert set(_names(folder)) - before_b <= {"form.hwpx.bak.1", "form.hwpx.bak.2"}
    record = json.loads(undo_record_path_for(document).read_text(encoding="utf-8"))
    assert record["backupRevision"] == _revision(after_a)
    assert record["successorRevision"] == _revision(after_b)

    undone = server.undo_last_edit(str(document))

    assert undone["restored"] is True
    assert document.read_bytes() == after_a
    assert undone["restoredRevision"] == _revision(after_a)
    assert undone["undoneRevision"] == _revision(after_b)
    # A second undo puts edit B back (the .bak now holds it).
    redone = server.undo_last_edit(str(document))
    assert document.read_bytes() == after_b
    assert redone["restoredRevision"] == _revision(after_b)


def test_a_refused_save_makes_no_backup_and_undo_still_undoes_the_last_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _document(tmp_path)
    folder = document.parent
    original = document.read_bytes()
    _ok(server.add_paragraph(str(document), "EPSILON synthetic edit A"))
    after_a = document.read_bytes()
    before = _contents(folder)

    real_report = storage_module.build_hwpx_verification_report

    def refusing_gate(source: Any, *args: Any, **kwargs: Any) -> dict[str, Any]:
        report = real_report(source, *args, **kwargs)
        report["openSafety"] = {**report["openSafety"], "ok": False, "summary": "refused by the test"}
        return report

    with monkeypatch.context() as patched:
        patched.setattr(storage_module, "build_hwpx_verification_report", refusing_gate)
        for _attempt in range(3):
            _result, error = _run(lambda: server.add_paragraph(str(document), "ETA refused edit"))
            assert error is not None
            # Refused: the document, its .bak and the folder are as they were.
            assert _contents(folder) == before

    server.undo_last_edit(str(document))
    assert document.read_bytes() == original  # edit A undone, not a no-op "restore"
    assert (folder / "form.hwpx.bak").read_bytes() == after_a


def test_a_failed_publish_leaves_no_backup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hwpx_automation import workspace as workspace_module

    document = _document(tmp_path)
    folder = document.parent
    _ok(server.add_paragraph(str(document), "EPSILON synthetic edit A"))
    before = _contents(folder)

    def full_disk(self: Any, guard: Any, data: bytes, *, mode: int | None = None) -> Any:
        raise OSError("disk full")

    monkeypatch.setattr(workspace_module.WorkspaceResolver, "atomic_publish_bytes", full_disk)
    _result, error = _run(lambda: server.add_paragraph(str(document), "ETA failed edit"))
    assert error is not None
    assert _contents(folder) == before


def test_undo_refuses_a_backup_no_write_of_this_package_made(tmp_path: Path) -> None:
    document = _document(tmp_path)
    folder = document.parent
    other = _source(folder / "other.hwpx")
    (folder / "form.hwpx.bak").write_bytes(other.read_bytes())  # a .bak from somewhere else
    before = _contents(folder)

    _result, error = _run(lambda: server.undo_last_edit(str(document)))

    assert error is not None and error["code"] == "UNDO_BACKUP_STALE"
    assert error["details"]["reason"] == "no_record"
    assert _contents(folder) == before


def test_undo_refuses_when_the_document_changed_after_its_backup(tmp_path: Path) -> None:
    document = _document(tmp_path)
    folder = document.parent
    _ok(server.add_paragraph(str(document), "EPSILON synthetic edit A"))
    # Another program writes the document after that (no backup of its own).
    with server_document(document) as changed:
        changed.add_paragraph("written by another program")
    before = _contents(folder)

    _result, error = _run(lambda: server.undo_last_edit(str(document)))

    assert error is not None and error["code"] == "UNDO_BACKUP_STALE"
    assert error["details"]["reason"] == "document_changed"
    assert _contents(folder) == before


def test_undo_refuses_a_backup_that_changed(tmp_path: Path) -> None:
    document = _document(tmp_path)
    folder = document.parent
    _ok(server.add_paragraph(str(document), "EPSILON synthetic edit A"))
    other = _source(folder / "other.hwpx")
    (folder / "form.hwpx.bak").write_bytes(other.read_bytes())
    before = _contents(folder)

    _result, error = _run(lambda: server.undo_last_edit(str(document)))

    assert error is not None and error["code"] == "UNDO_BACKUP_STALE"
    assert error["details"]["reason"] == "backup_changed"
    assert _contents(folder) == before


class server_document:  # noqa: N801 - a small context manager, named for what it opens
    """Open *path* with python-hwpx, save it back in place on exit (another program's write)."""

    def __init__(self, path: Path) -> None:
        from hwpx_automation.upstream import HwpxDocument

        self._path = path
        self._document = HwpxDocument.open(path)

    def __enter__(self) -> Any:
        return self._document

    def __exit__(self, *exc: object) -> None:
        try:
            self._document.save(self._path)
        finally:
            self._document.close()
