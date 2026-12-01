# SPDX-License-Identifier: Apache-2.0
"""Mail merge counts the files it wrote and says so when a batch stops part way (#242).

Every document of a run is made and checked in memory before the first one is written. A row
that fails while it is being made leaves nothing behind (no file, no output folder). A write
that fails part way (a full disk, a file held open) raises ``MAIL_MERGE_PARTIAL_WRITE`` naming
the files the run did write. ``createdCount`` is the number of files written and
``replacedCount`` how many of them replaced a file already there (kept as ``.bak``).
Every document here is synthetic.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from hwpx_automation import mail_merge as mail_merge_module
from hwpx_automation import server
from hwpx_automation.mail_merge import MailMergePartialWriteError, merge_template_rows
from hwpx_automation.runtime import _classified_error_payload
from hwpx_automation.upstream import HwpxDocument

ROWS = [{"name": "kim"}, {"name": "lee"}, {"name": "park"}]


def _template(path: Path) -> Path:
    with HwpxDocument.new() as document:
        document.add_paragraph("name: {{name}}")
        document.save(path)
    return path


def _listing(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def test_a_row_that_fails_while_made_leaves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    template = _template(tmp_path / "template.hwpx")
    before = _listing(tmp_path)
    real = mail_merge_module._replace_token
    calls = {"n": 0}

    def fail_on_second_row(document: Any, token: str, value: str) -> int:
        calls["n"] += 1
        if value == "lee":
            raise RuntimeError("injected failure while making row 2")
        return real(document, token, value)

    monkeypatch.setattr(mail_merge_module, "_replace_token", fail_on_second_row)
    with pytest.raises(RuntimeError, match="row 2"):
        merge_template_rows(template, ROWS, output_dir=tmp_path / "out", filename_pattern="{name}.hwpx")

    assert _listing(tmp_path) == before
    assert not (tmp_path / "out").exists()


def test_a_write_that_fails_part_way_names_the_files_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    template = _template(tmp_path / "template.hwpx")
    out = tmp_path / "out"
    real = mail_merge_module.publish_document_bytes
    written: list[Path] = []

    def full_disk_on_the_second(target: Any, data: bytes, **options: Any) -> Any:
        if written:
            raise OSError("disk full")
        written.append(Path(target))
        return real(target, data, **options)

    monkeypatch.setattr(mail_merge_module, "publish_document_bytes", full_disk_on_the_second)
    with pytest.raises(MailMergePartialWriteError) as caught:
        merge_template_rows(template, ROWS, output_dir=out, filename_pattern="{name}.hwpx")

    details = caught.value.details
    assert details["written"] == [str(out / "kim.hwpx")]
    assert details["writtenCount"] == 1 and details["plannedCount"] == 3
    assert details["failedRowIndex"] == 2 and details["failedPath"] == str(out / "lee.hwpx")
    assert sorted(path.name for path in out.iterdir()) == ["kim.hwpx"]

    # The MCP tool reports the same, with a code.
    for path in out.iterdir():
        path.unlink()
    written.clear()
    with pytest.raises(Exception) as tool_error:  # noqa: PT011 - the payload is what is checked
        server.mail_merge(str(template), data_rows=ROWS, output_dir=str(out), filename_pattern="{name}.hwpx")
    payload = _classified_error_payload(tool_error.value)
    assert payload["code"] == "MAIL_MERGE_PARTIAL_WRITE"
    assert payload["details"]["written"] == [str(out / "kim.hwpx")]


def test_created_and_replaced_counts_are_the_files_written(tmp_path: Path) -> None:
    template = _template(tmp_path / "template.hwpx")
    out = tmp_path / "out"
    out.mkdir()
    (out / "kim.hwpx").write_bytes(_template(tmp_path / "other.hwpx").read_bytes())

    report = merge_template_rows(template, ROWS, output_dir=out, filename_pattern="{name}.hwpx")

    assert report["createdCount"] == 3
    assert report["replacedCount"] == 1
    assert sorted(path.name for path in out.iterdir()) == [
        "kim.hwpx",
        "kim.hwpx.bak",
        "kim.hwpx.bak.json",
        "lee.hwpx",
        "park.hwpx",
    ]
