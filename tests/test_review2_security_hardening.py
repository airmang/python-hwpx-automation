# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Round-2 security, workspace confinement, PII masking, and input-limit fixes."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import struct
import zipfile
from pathlib import Path
from types import SimpleNamespace

import mcp.types as mcp_types
import pytest
from hwpx import HwpxDocument

from hwpx_automation import form_fill, mail_merge, server, storage
from hwpx_automation.handlers import _shared, agent_document, read_export
from hwpx_automation.office.agent.blueprint.bundle import write_blueprint_bundle
from hwpx_automation.office.authoring import style_profile
from hwpx_automation.office.authoring.builder import core as builder_core
from hwpx_automation.ops_services import package_validation, preview_export
from hwpx_automation.workflow import render_queue, render_transport
from hwpx_automation.workflow.render_security import HWPX_MEDIA_TYPE, RenderSecurityViolation
from hwpx_automation.workspace import (
    WORKSPACE_ROOTS_ENV,
    WorkspacePathError,
    WorkspaceResolver,
    active_workspace_resolver,
    publish_document_bytes,
)

VALID_PNG_1X1_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
VALID_PNG_1X1_BYTES = base64.b64decode(VALID_PNG_1X1_B64)


def _make_split_run_pii_doc(path: Path) -> Path:
    doc = HwpxDocument.new()
    paragraph = doc.add_paragraph("연락처 010-1234")
    paragraph.add_run("-5678", bold=True)
    doc.save(path)
    return path


# ---------------------------------------------------------------------------
# H-08: Split-run PII masking in query_document_nodes & single-run/truncated get_document_node
# ---------------------------------------------------------------------------


def test_h08_mask_read_result_masks_split_run_nodes_grouped_by_paragraph():
    payload = {
        "nodes": [
            {
                "kind": "run",
                "path": "/section[1]/paragraph[1]/run[1]",
                "summary": {"text": "연락처 010-1234"},
            },
            {
                "kind": "run",
                "path": "/section[1]/paragraph[1]/run[2]",
                "summary": {"text": "-5678"},
            },
            {
                "kind": "run",
                "path": "/section[1]/paragraph[2]/run[1]",
                "summary": {"text": "별도 문단 010-9999"},
            },
        ]
    }
    masked = read_export.mask_read_result(payload, True)
    combined_p1 = masked["nodes"][0]["summary"]["text"] + masked["nodes"][1]["summary"]["text"]
    assert "010-1234-5678" not in combined_p1
    assert "1234" not in masked["nodes"][0]["summary"]["text"]
    assert "*" in combined_p1
    # Different paragraph should not merge with paragraph[1]
    assert masked["nodes"][2]["summary"]["text"] == "별도 문단 010-9999"


def test_h08_query_and_single_run_get_document_node_mask_split_run_pii(tmp_path: Path):
    doc_path = _make_split_run_pii_doc(tmp_path / "split_pii.hwpx")

    # 1) query_document_nodes returning "nodes" of kind="run"
    queried = agent_document.query_document_nodes(
        str(doc_path), selector="run", limit=20, mask=True
    )
    run_texts = [node["summary"]["text"] for node in queried["nodes"]]
    assert "010-1234-5678" not in "".join(run_texts)
    assert all("1234" not in text for text in run_texts)

    # 2) query_document_nodes with limit=1 (only first half of split phone)
    queried_one = agent_document.query_document_nodes(
        str(doc_path), selector="run", limit=1, mask=True
    )
    assert "1234" not in queried_one["nodes"][0]["summary"]["text"]

    # Locate the paragraph and run paths
    unmasked_runs = agent_document.query_document_nodes(
        str(doc_path), selector="run", limit=20, mask=False
    )["nodes"]
    p_run1_path = next(n["path"] for n in unmasked_runs if "010-1234" in n["summary"]["text"])
    p_path = p_run1_path.rsplit("/run[", 1)[0]

    # 3) Single-run get_document_node
    single_run = agent_document.get_document_node(
        str(doc_path), path=p_run1_path, depth=0, mask=True
    )
    assert "1234" not in single_run["summary"]["text"]

    # 4) Truncated paragraph get_document_node (child_limit=1)
    truncated_para = agent_document.get_document_node(
        str(doc_path), path=p_path, depth=1, child_limit=1, mask=True
    )
    assert len(truncated_para["children"]) == 1
    assert "1234" not in truncated_para["children"][0]["summary"]["text"]

    # 5) Text range get_document_node cutting mid-phone
    text_slice = agent_document.get_document_node(
        str(doc_path), path=f"{p_path}/text[0:12]", depth=0, mask=True
    )
    assert "1234" not in text_slice["summary"]["text"]


# ---------------------------------------------------------------------------
# H-09: Workspace confinement TOCTOU & symlink-following writes
# ---------------------------------------------------------------------------


def test_h09_publish_document_bytes_inherits_active_workspace_resolver(tmp_path: Path):
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    victim = outside / "secret.txt"
    victim.write_bytes(b"ORIGINAL")

    link = workspace / "evil.hwpx"
    os.symlink(victim, link)

    resolver = WorkspaceResolver(roots=(workspace,), source="test")
    with active_workspace_resolver(resolver):
        with pytest.raises(WorkspacePathError):
            publish_document_bytes(link, b"OVERWRITTEN")

    assert victim.read_bytes() == b"ORIGINAL"


def test_h09_write_registry_refuses_symlink_escape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    victim = outside / "victim.json"
    victim.write_text("KEEP-ME", encoding="utf-8")

    hwpx_dir = workspace / ".hwpx"
    hwpx_dir.mkdir()
    reg_link = hwpx_dir / "template_registry.json"
    os.symlink(victim, reg_link)

    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    with pytest.raises(WorkspacePathError):
        style_profile._write_registry(reg_link, {"schemaVersion": "v1", "templates": {}})

    assert victim.read_text(encoding="utf-8") == "KEEP-ME"


def test_h09_write_blueprint_bundle_refuses_symlink_escape(tmp_path: Path):
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    victim = outside / "victim.hwpxbp"
    victim.write_bytes(b"KEEP-ME")

    link = workspace / "out.hwpxbp"
    os.symlink(victim, link)

    resolver = WorkspaceResolver(roots=(workspace,), source="test")
    with active_workspace_resolver(resolver):
        with pytest.raises(WorkspacePathError):
            write_blueprint_bundle(link, {}, overwrite=True)
    assert victim.read_bytes() == b"KEEP-ME"

    # Direct non-MCP call also refuses symlink target
    with pytest.raises(Exception):
        write_blueprint_bundle(link, {}, overwrite=True)
    assert victim.read_bytes() == b"KEEP-ME"


def test_h09_mcp_dispatch_binds_active_workspace_resolver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    victim = outside / "victim.hwpx"
    victim.write_bytes(b"ORIGINAL")

    link = workspace / "doc.hwpx"
    os.symlink(victim, link)

    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    req = mcp_types.CallToolRequest(
        method="tools/call",
        params=mcp_types.CallToolRequestParams(
            name="create_document",
            arguments={"filename": "doc.hwpx"},
        ),
    )
    response = asyncio.run(server._strict_call_tool_handler(req))
    assert isinstance(response, mcp_types.ErrorData) or getattr(response.root, "isError", False)
    assert victim.read_bytes() == b"ORIGINAL"


# ---------------------------------------------------------------------------
# H-10: Chunk-boundary & truncation-boundary PII masking bypass
# ---------------------------------------------------------------------------


def test_h10_chunk_and_truncation_boundaries_do_not_bypass_pii_masking(tmp_path: Path):
    doc_path = tmp_path / "pii_chunks.hwpx"
    doc = HwpxDocument.new()
    doc.add_paragraph("연락처: 010-1234-5678 입니다")
    doc.save(doc_path)
    raw_b64 = base64.b64encode(doc_path.read_bytes()).decode("ascii")

    md = read_export.hwpx_to_markdown(
        hwpx_base64=raw_b64,
        output="chunks",
        chunk_strategy="paragraph",
        max_chars_per_chunk=10,
        mask=True,
    )
    joined_md = "".join(md["chunks"])
    assert "1234" not in joined_md
    assert "010-1234-5678" not in joined_md

    html_res = read_export.hwpx_to_html(
        hwpx_base64=raw_b64,
        output="chunks",
        chunk_strategy="paragraph",
        max_chars_per_chunk=12,
        mask=True,
    )
    joined_html = "".join(html_res["chunks"])
    assert "1234" not in joined_html
    assert "010-1234-5678" not in joined_html

    pkg_text = read_export.package_get_text(
        str(doc_path), part_name="Contents/section0.xml", max_chars=12, mask=True
    )
    assert "1234" not in pkg_text.get("text", "")


# ---------------------------------------------------------------------------
# H-11: Unbounded HTTP response reads
# ---------------------------------------------------------------------------


class _FakeHttpResponse:
    def __init__(self, payload: bytes) -> None:
        self._stream = io.BytesIO(payload)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_h11_remote_render_client_bounds_http_response(monkeypatch: pytest.MonkeyPatch):
    client = render_transport.RemoteRenderClientV2(
        "http://127.0.0.1:8765",
        secret=b"test-secret",
        transport_auth="signed_https",
        allow_insecure_loopback=True,
        max_response_bytes=32,
    )
    monkeypatch.setattr(
        render_transport,
        "open_url",
        lambda *a, **k: _FakeHttpResponse(b"{" + b"a" * 128 + b"}"),
    )
    with pytest.raises(render_transport.RenderQueueError) as exc_info:
        client.capabilities()
    assert exc_info.value.code == "REMOTE_RESPONSE_TOO_LARGE"


def test_h11_rest_document_client_bounds_download(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        storage,
        "build_policy_opener",
        lambda _policy: SimpleNamespace(open=lambda *a, **k: _FakeHttpResponse(b"X" * 128)),
    )
    client = storage._RestDocumentClient(
        base_url="https://127.0.0.1:8765",
        timeout=5.0,
        headers={},
        allow_private_network=True,
        max_response_bytes=32,
    )
    with pytest.raises(ValueError, match="maximum size"):
        client.download("sample.hwpx")


# ---------------------------------------------------------------------------
# H-12: Unbounded ZIP member decompression
# ---------------------------------------------------------------------------


def test_h12_docx_and_hwpx_snapshot_bound_zip_decompression(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    docx_path = tmp_path / "big.docx"
    with zipfile.ZipFile(docx_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"<w:document>" + b"A" * 4096 + b"</w:document>")

    monkeypatch.setattr(form_fill, "_MAX_DOCX_DOCUMENT_XML_BYTES", 512)
    with pytest.raises(ValueError, match="exceeds uncompressed size limit"):  # core ArchiveReader
        form_fill._canonical_input_from_docx(str(docx_path))

    hwpx_path = tmp_path / "big.hwpx"
    with zipfile.ZipFile(hwpx_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", HWPX_MEDIA_TYPE)
        zf.writestr("Contents/section0.xml", b"<sec>" + b"B" * 4096 + b"</sec>")

    monkeypatch.setattr(storage, "_MAX_SNAPSHOT_MEMBER_BYTES", 512)
    with pytest.raises(ValueError, match="exceeds uncompressed size limit"):  # core ArchiveReader
        storage._collect_hwpx_snapshot(hwpx_path)


# ---------------------------------------------------------------------------
# M-09: PreviewExportService screenshot capture TOCTOU
# ---------------------------------------------------------------------------


def test_m09_preview_screenshot_stages_in_temp_dir_and_publishes_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    victim = outside / "victim.png"
    victim.write_bytes(b"ORIGINAL-PNG")

    out_dir = workspace / "preview_out"
    out_dir.mkdir()
    html_file = out_dir / "page-001.html"
    html_file.write_text("<html><body>hi</body></html>", encoding="utf-8")

    # Pre-plant symlink at final screenshot path pointing outside workspace
    os.symlink(victim, out_dir / "page-001.png")

    local_storage = storage.LocalDocumentStorage(base_directory=workspace)
    context = SimpleNamespace(
        storage=local_storage,
        _relative_path=lambda p: str(Path(p).relative_to(workspace)),
    )
    service = preview_export.PreviewExportService(context)  # type: ignore[arg-type]

    # Force Chrome CLI branch (no playwright) and capture where Chrome writes
    import builtins

    real_import = builtins.__import__

    def _no_playwright(name, *args, **kwargs):
        if name.startswith("playwright"):
            raise ImportError("playwright disabled in test")
        return real_import(name, *args, **kwargs)

    seen_paths: list[Path] = []

    def _fake_capture(_chrome, _html_path, dest_path: Path, _w, _h, *, flow: bool = False):
        seen_paths.append(dest_path)
        dest_path.write_bytes(VALID_PNG_1X1_BYTES)
        return 100, None

    monkeypatch.setattr(builtins, "__import__", _no_playwright)
    monkeypatch.setattr(preview_export, "_chrome_executable", lambda: "/usr/bin/fake-chrome")
    monkeypatch.setattr(preview_export, "capture_chrome_page", _fake_capture)

    with pytest.raises(WorkspacePathError):
        service._capture_preview_pages(
            page_html_paths=[html_file],
            pages=[{"pageIndex": 0, "widthMm": 210, "heightMm": 297}],
            output_dir=out_dir,
            max_pages=1,
        )

    assert len(seen_paths) == 1
    assert seen_paths[0].parent != out_dir
    assert victim.read_bytes() == b"ORIGINAL-PNG"


# ---------------------------------------------------------------------------
# M-10: inspect_hwpx must not trust spoofed ZIP file_size headers
# ---------------------------------------------------------------------------


def _spoof_zip_uncompressed_size(zip_bytes: bytes, target_name: bytes, spoofed_size: int) -> bytes:
    """Patch local and central directory uncompressed size fields for *target_name*."""
    buf = bytearray(zip_bytes)
    # Patch Local File Header (PK\x03\x04): uncompressed size is at offset +22 (4 bytes)
    lfh = buf.find(b"PK\x03\x04")
    while lfh != -1:
        name_len = struct.unpack_from("<H", buf, lfh + 26)[0]
        name = bytes(buf[lfh + 30 : lfh + 30 + name_len])
        if name == target_name:
            struct.pack_into("<I", buf, lfh + 22, spoofed_size)
        lfh = buf.find(b"PK\x03\x04", lfh + 4)
    # Patch Central Directory Header (PK\x01\x02): uncompressed size is at offset +24 (4 bytes)
    cdh = buf.find(b"PK\x01\x02")
    while cdh != -1:
        name_len = struct.unpack_from("<H", buf, cdh + 28)[0]
        name = bytes(buf[cdh + 46 : cdh + 46 + name_len])
        if name == target_name:
            struct.pack_into("<I", buf, cdh + 24, spoofed_size)
        cdh = buf.find(b"PK\x01\x02", cdh + 4)
    return bytes(buf)


def test_m10_inspect_hwpx_enforces_streaming_cap_despite_spoofed_file_size():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", HWPX_MEDIA_TYPE)
        zf.writestr("Contents/section0.xml", b"<sec>" + b"Z" * 131072 + b"</sec>")
    spoofed = _spoof_zip_uncompressed_size(buf.getvalue(), b"Contents/section0.xml", 10)

    # Verify the header really claims file_size == 10
    with zipfile.ZipFile(io.BytesIO(spoofed)) as zf:
        assert zf.getinfo("Contents/section0.xml").file_size == 10

    # Spoofed file_size header must be rejected during streaming decompression
    with pytest.raises(RenderSecurityViolation) as exc_info:
        render_queue.inspect_hwpx(
            spoofed,
            filename="bomb.hwpx",
            principal_id="user-1",
            max_uncompressed_bytes=1024,
        )
    assert exc_info.value.code in {"ZIP_EXPANDED_SIZE_LIMIT", "INVALID_HWPX_ZIP"}

    # Genuine deflate stream exceeding max_uncompressed_bytes must fail with ZIP_EXPANDED_SIZE_LIMIT
    with pytest.raises(RenderSecurityViolation) as exc_info2:
        render_queue.inspect_hwpx(
            buf.getvalue(),
            filename="large.hwpx",
            principal_id="user-1",
            max_uncompressed_bytes=1024,
        )
    assert exc_info2.value.code == "ZIP_EXPANDED_SIZE_LIMIT"


# ---------------------------------------------------------------------------
# M-11: Caller-controlled ZIP bomb limits in repair_hwpx
# ---------------------------------------------------------------------------


def test_m11_repair_hwpx_clamps_limits_and_rejects_non_positive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    src = workspace / "src.hwpx"
    out = workspace / "out.hwpx"
    HwpxDocument.new().save(src)

    local_storage = storage.LocalDocumentStorage(base_directory=workspace)
    context = SimpleNamespace(
        storage=local_storage,
        _resolve_path=lambda p: str(local_storage.resolve_path(p)),
        _refuse_existing_hwp_output=lambda p: None,
        _relative_path=lambda p: str(Path(p).relative_to(workspace)),
    )
    service = package_validation.PackageValidationService(context)  # type: ignore[arg-type]

    for bad_kwarg in (
        {"max_entry_size": 0},
        {"max_entry_size": -1},
        {"max_total_size": 0},
        {"max_source_size": -5},
        {"max_entry_size": True},
    ):
        with pytest.raises(ValueError, match="positive integer"):
            service.repair_hwpx(str(src), str(out), **bad_kwarg)

    captured: dict[str, int] = {}

    import hwpx.tools.repair as core_repair

    real_repair_repack = core_repair.repair_repack

    def _spy_repair_repack(source, destination, **kwargs):
        captured["max_entry_size"] = kwargs["max_entry_size"]
        captured["max_total_size"] = kwargs["max_total_size"]
        return real_repair_repack(source, destination, **kwargs)

    monkeypatch.setattr(core_repair, "repair_repack", _spy_repair_repack)
    service.repair_hwpx(
        str(src),
        str(out),
        overwrite=True,
        max_entry_size=10**12,
        max_total_size=10**12,
        max_source_size=10**12,
    )
    assert captured["max_entry_size"] == package_validation._MAX_REPAIR_ENTRY_SIZE
    assert captured["max_total_size"] == package_validation._MAX_REPAIR_TOTAL_SIZE


# ---------------------------------------------------------------------------
# M-12: Bounded base64 image decoding & header validation
# ---------------------------------------------------------------------------


def test_m12_decode_image_base64_bounds_size_and_validates_headers():
    # Valid PNG passes
    assert _shared._decode_image_base64(VALID_PNG_1X1_B64, image_format="png") == VALID_PNG_1X1_BYTES
    assert _shared._decode_image_base64(VALID_PNG_1X1_B64) == VALID_PNG_1X1_BYTES

    # Oversized base64 string rejected BEFORE decoding
    oversized = "A" * (builder_core.MAX_IMAGE_BASE64_CHARS + 4)
    with pytest.raises(ValueError, match="maximum allowed size"):
        _shared._decode_image_base64(oversized)

    # Non-image payload rejected
    not_an_image = base64.b64encode(b"<html>not an image</html>").decode("ascii")
    with pytest.raises(ValueError, match="not a supported|does not match"):
        _shared._decode_image_base64(not_an_image)

    # Mismatched image_format rejected
    with pytest.raises(ValueError, match="does not match"):
        _shared._decode_image_base64(VALID_PNG_1X1_B64, image_format="jpeg")


# ---------------------------------------------------------------------------
# L-04: mail_merge filename_pattern format specifier memory DoS
# ---------------------------------------------------------------------------


def test_l04_mail_merge_filename_pattern_rejects_huge_width_and_unsafe_specs():
    assert (
        mail_merge._format_filename("{index:03d}-{name}.hwpx", row={"name": "홍길동"}, index=7)
        == "007-홍길동.hwpx"
    )
    assert (
        mail_merge._format_filename("{name}.hwpx", row={"name": "alice"}, index=1)
        == "alice.hwpx"
    )

    for malicious in (
        "{index:999999999}.hwpx",
        "{index:>1000000}.hwpx",
        "{index:017d}.hwpx",
        "{name.__class__}.hwpx",
        "{name[0]}.hwpx",
        "{index:03d",
    ):
        with pytest.raises(ValueError):
            mail_merge._format_filename(malicious, row={"name": "alice"}, index=1)
