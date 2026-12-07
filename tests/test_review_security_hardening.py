# SPDX-License-Identifier: Apache-2.0
"""Security hardening tests for workspace confinement, split-run masking, and limits."""

from __future__ import annotations

import io
import json
import zipfile

from hwpx.opc.security import ArchiveReader
from pathlib import Path
from types import SimpleNamespace

import pytest
from hwpx import HwpxDocument

from hwpx_automation import server
from hwpx_automation.errors import HwpDocumentError
from hwpx_automation.handlers import (
    agent_document,
    authoring,
    form_fill,
    quality_render,
    read_export,
    specialized,
)
from hwpx_automation.hwpx_ops import HwpxOps
from hwpx_automation.office.agent.blueprint import bundle as bp_bundle
from hwpx_automation.office.agent.blueprint.model import MAX_MANIFEST_BYTES
from hwpx_automation.storage import LocalDocumentStorage
from hwpx_automation.workflow import render_queue, render_transport
from hwpx_automation.workspace import WorkspacePathError, WorkspaceResolver


def _make_template(path: Path, text: str = "이름: {{name}}") -> None:
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph(text)
        doc.save(path)
    finally:
        doc.close()


def test_mail_merge_blocks_symlink_exfiltration_and_default_dir_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws.mkdir()
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("TOP_SECRET_DATA", encoding="utf-8")
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(ws))

    template = ws / "tpl.hwpx"
    _make_template(template)

    out_dir = ws / "out"
    out_dir.mkdir()
    (out_dir / "001.hwpx").symlink_to(secret)

    with pytest.raises((HwpDocumentError, WorkspacePathError)):
        specialized.mail_merge(
            str(template),
            data_rows=[{"name": "홍길동"}],
            output_dir=str(out_dir),
        )
    assert not (out_dir / "001.hwpx.bak").exists()
    assert secret.read_text(encoding="utf-8") == "TOP_SECRET_DATA"

    # Default output_dir (None -> <template_dir>/mail_merge_out) must also reject symlink escape.
    (ws / "mail_merge_out").symlink_to(outside)
    with pytest.raises((HwpDocumentError, WorkspacePathError)):
        specialized.mail_merge(
            str(template),
            data_rows=[{"name": "홍길동"}],
        )
    assert not (outside / "001.hwpx").exists()


def test_render_status_and_render_preview_refuse_symlink_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws.mkdir()
    outside.mkdir()
    victim_pdf = outside / "victim.pdf"
    victim_pdf.write_bytes(b"ORIGINAL_PDF")
    victim_html = outside / "victim.html"
    victim_html.write_text("KEEP", encoding="utf-8")
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(ws))

    # 1) render_status symlink target refusal
    out_dir = ws / "render_out"
    out_dir.mkdir()
    (out_dir / "document.pdf").symlink_to(victim_pdf)

    receipt = SimpleNamespace(
        status=SimpleNamespace(value="succeeded"),
        artifacts=[SimpleNamespace(kind=SimpleNamespace(value="pdf"), page_number=1, content_hash="abc")],
        model_dump=lambda mode="json": {"status": "succeeded"},
    )
    fake_client = SimpleNamespace(
        get=lambda _job_id: receipt,
        fetch_artifact=lambda _job_id, _h: b"%PDF-OVERWRITTEN",
    )
    monkeypatch.setattr(quality_render, "_render_client", lambda: fake_client)

    with pytest.raises(WorkspacePathError):
        quality_render.render_status("job-1", output_dir=str(out_dir))
    assert victim_pdf.read_bytes() == b"ORIGINAL_PDF"

    # 2) render_preview symlinked file and symlinked default preview dir refusal
    doc_path = ws / "sample.hwpx"
    _make_template(doc_path, "Preview body")
    server._replace_ops(
        HwpxOps(
            storage=LocalDocumentStorage(
                workspace_resolver=WorkspaceResolver.from_environment(),
                auto_backup=False,
            )
        )
    )

    preview_dir = ws / "custom-preview"
    preview_dir.mkdir()
    (preview_dir / "preview.html").symlink_to(victim_html)
    with pytest.raises(WorkspacePathError):
        server._OPS.render_preview(str(doc_path), output_dir=str(preview_dir), screenshot="off")
    assert victim_html.read_text(encoding="utf-8") == "KEEP"

    (ws / "sample-preview").symlink_to(outside)
    with pytest.raises(WorkspacePathError):
        server._OPS.render_preview(str(doc_path), output_dir=None, screenshot="off")
    assert not (outside / "preview.html").exists()


def test_authoring_and_baseline_guard_against_symlink_and_existence_oracle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    outside = tmp_path / "outside"
    ws.mkdir()
    outside.mkdir()
    outside_existing = outside / "exists.dat"
    outside_existing.write_text("x", encoding="utf-8")
    outside_target = outside / "target.hwpx"
    outside_target.write_bytes(b"KEEP")
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(ws))

    # Existence oracle check: outside path without .json must raise WorkspacePathError rather than returning bare text.
    with pytest.raises(WorkspacePathError):
        form_fill._template_formfit_baseline_arg(str(outside_existing))

    # Symlink target refusal in _save_generated_document
    symlink_doc = ws / "link.hwpx"
    symlink_doc.symlink_to(outside_target)
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph("test")
        with pytest.raises(WorkspacePathError):
            authoring._save_generated_document(doc, str(symlink_doc))
    finally:
        doc.close()
    assert outside_target.read_bytes() == b"KEEP"

    # repair_hwpx must refuse symlink target even with overwrite=True, and refuse existing file when overwrite=False.
    repair_src = ws / "repair_src.hwpx"
    _make_template(repair_src, "repair source")
    ops = HwpxOps(
        storage=LocalDocumentStorage(
            workspace_resolver=WorkspaceResolver.from_environment(),
            auto_backup=False,
        )
    )
    with pytest.raises(WorkspacePathError):
        ops.repair_hwpx(str(repair_src), str(symlink_doc), overwrite=True)
    assert outside_target.read_bytes() == b"KEEP"

    existing_repair = ws / "existing_repair.hwpx"
    existing_repair.write_bytes(b"KEEP_EXISTING")
    with pytest.raises(FileExistsError):
        ops.repair_hwpx(str(repair_src), str(existing_repair), overwrite=False)
    assert existing_repair.read_bytes() == b"KEEP_EXISTING"


def test_mask_read_result_masks_split_run_children_and_keeps_unmasked_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(ws))

    # 1) Direct dict structure matching get_document_node(depth=1)
    payload = {
        "kind": "paragraph",
        "path": "/sections/0/paragraphs/0",
        "nodeId": "node-1",
        "summary": {"text": "연락처 010-5550-0131 끝"},
        "children": [
            {"kind": "run", "path": "/sections/0/paragraphs/0/runs/0", "summary": {"text": "연락처 010-5550-"}},
            {"kind": "run", "path": "/sections/0/paragraphs/0/runs/1", "summary": {"text": "0131 끝"}},
        ],
    }
    masked = read_export.mask_read_result(payload, True)
    joined_children = "".join(c["summary"]["text"] for c in masked["children"])
    assert "5550" not in joined_children
    assert "0131" not in joined_children
    assert masked["path"] == "/sections/0/paragraphs/0"
    assert masked["nodeId"] == "node-1"

    # 2) Real HwpxDocument split across two formatted runs read via get_document_node & query_document_nodes
    doc = HwpxDocument.new()
    try:
        p = doc.add_paragraph("연락처 010-5550-")
        p.add_run("0131 끝", bold=True)
        doc_path = ws / "split.hwpx"
        doc.save(doc_path)
    finally:
        doc.close()

    root = agent_document.get_document_node(str(doc_path), path="/", depth=2, mask=False)
    para_node = next(
        child
        for child in root["children"][0]["children"]
        if child.get("kind") == "paragraph" and "연락처" in child.get("summary", {}).get("text", "")
    )
    para_path = para_node["path"]

    node_resp = agent_document.get_document_node(
        str(doc_path), path=para_path, depth=1, mask=True
    )
    assert node_resp.get("kind") == "paragraph"
    assert "error" not in node_resp
    run_children = [child for child in node_resp["children"] if child.get("kind") == "run"]
    assert len(run_children) >= 2
    node_children_text = "".join(child["summary"]["text"] for child in run_children)
    assert "5550" not in node_children_text
    assert "0131" not in node_children_text
    assert "연락처" in node_children_text
    assert "끝" in node_children_text

    query_resp = agent_document.query_document_nodes(
        str(doc_path), selector="paragraph", node_depth=1, mask=True
    )
    matching = [n for n in query_resp["nodes"] if n.get("path") == para_path]
    assert len(matching) == 1
    q_text = matching[0]["summary"]["text"] + "".join(
        child["summary"]["text"]
        for child in matching[0]["children"]
        if child.get("kind") == "run"
    )
    assert "5550" not in q_text
    assert "0131" not in q_text


def test_render_transport_rejects_negative_content_length_and_bundle_caps_inflate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1) Negative and non-numeric Content-Length must fail cleanly rather than calling rfile.read(-1).
    calls: list[int] = []

    class _FakeHandler:
        def __init__(self, header_value: str) -> None:
            self.headers = {"Content-Length": header_value}
            self.rfile = SimpleNamespace(read=lambda n: calls.append(n) or b"")

    handler_cls = render_transport.make_queue_handler(
        SimpleNamespace(policy=SimpleNamespace(max_input_bytes=1024)),  # type: ignore[arg-type]
        secret=b"s" * 32,
    )
    for bad in ("-1", "abc"):
        fake = _FakeHandler(bad)
        with pytest.raises(render_queue.RenderQueueError) as excinfo:
            handler_cls._body(fake)  # type: ignore[arg-type]
        assert excinfo.value.code == "INVALID_CONTENT_LENGTH"
    assert calls == []

    # 2) Blueprint bundle refuses oversized file via stat before reading and bounds inflated manifest.
    big_file = tmp_path / "too_big.hwpxbp"
    with open(big_file, "wb") as handle:
        handle.truncate(bp_bundle.MAX_BUNDLE_BYTES + 1)
    with pytest.raises(bp_bundle.AgentContractError) as exc_big:
        bp_bundle.read_blueprint_bundle(big_file)
    assert exc_big.value.code == "resource_limit"

    # Spoofed/bounded member stream check: lower MAX_MANIFEST_BYTES to verify streaming cap hits on inflate.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("blueprint.json", json.dumps({"schemaVersion": "x", "pad": "A" * 4096}))
    monkeypatch.setattr(bp_bundle, "MAX_MANIFEST_BYTES", 256)
    # Bypass _validate_zip_info header check via direct _read_zip_member_bounded test
    with zipfile.ZipFile(io.BytesIO(buf.getvalue()), "r") as zf:
        info = zf.getinfo("blueprint.json")
        with pytest.raises(bp_bundle.AgentContractError) as exc_stream:
            bp_bundle._read_zip_member_bounded(ArchiveReader(zf), info, 256, target="blueprint.json")
        assert exc_stream.value.code == "resource_limit"
    monkeypatch.setattr(bp_bundle, "MAX_MANIFEST_BYTES", MAX_MANIFEST_BYTES)
