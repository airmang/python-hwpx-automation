# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Round-4 regex, network, PII masking, mail merge, and ZIP hardening."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from hwpx import HwpxDocument
from hwpx.opc import security as opc_security

from hwpx_automation import mail_merge, mixed_form
from hwpx_automation.handlers import read_export
from hwpx_automation.network_policy import NetworkPolicy, NetworkPolicyError, build_policy_opener
from hwpx_automation.preview import layout_preview
from hwpx_automation.utils.helpers import compile_safe_regex
from hwpx_automation.workspace import (
    WORKSPACE_ROOTS_ENV,
    WorkspacePathError,
    WorkspaceResolver,
    active_workspace_resolver,
)


def _make_doc(path: Path, text: str) -> Path:
    doc = HwpxDocument.new()
    doc.add_paragraph(text)
    doc.save(path)
    return path


def test_compile_safe_regex_blocks_alternation_backreference_and_sequential_redos() -> None:
    assert compile_safe_regex(r"^\s*(?:Q?\d+)[.)]\s+").pattern == r"^\s*(?:Q?\d+)[.)]\s+"
    assert compile_safe_regex(r"(?:foo|bar)+").pattern == r"(?:foo|bar)+"

    for evil in (
        "(a|a)+$",
        "(a|ab)+$",
        "([a-z]x|[a-c]x)+$",
        "(a|b?)+$",
        r"([a-z]+)\1+$",
        ".*.*.*.*.*b",
        "[a-z]*[a-z]*[a-z]*b",
    ):
        with pytest.raises(ValueError, match="backtracking"):
            compile_safe_regex(evil)


def test_network_policy_blocks_nat64_and_ambient_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    strict = NetworkPolicy(allow_private_network=False)
    for bad_ip in (
        "64:ff9b::a9fe:a9fe",
        "64:ff9b::7f00:1",
        "64:ff9b:1::1",
        "::ffff:169.254.169.254",
        "2002:7f00:1::1",
    ):
        with pytest.raises(NetworkPolicyError):
            strict.validate_connected_address(bad_ip)

    strict.validate_connected_address("64:ff9b::0808:0808")

    allow_private = NetworkPolicy(allow_private_network=True)
    with pytest.raises(NetworkPolicyError):
        allow_private.validate_connected_address("64:ff9b::a9fe:a9fe")
    allow_private.validate_connected_address("64:ff9b:1::1")

    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:8080")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:8080")
    opener = build_policy_opener(strict)
    assert not any("Proxy" in type(handler).__name__ for handler in opener.handlers)


def test_get_document_map_masks_pii_before_truncation_and_xml_fallback_masks_split_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(ws))

    raw = "담당자 직통 연락처 안내 문구입니다: " + ("가" * 50) + "010-1234-5678"
    doc_path = _make_doc(ws / "pii.hwpx", raw)
    result = read_export.get_document_map(str(doc_path), max_preview_chars=80, mask=True)
    previews = [anchor["textPreview"] for anchor in result["anchors"]["paragraphs"]]
    assert any("010-****" in item for item in previews)
    assert all("010-123" not in item for item in previews)

    broken_xml = "<hp:p><hp:run><hp:t>010-12</hp:t></hp:run><hp:run><hp:t>34-5678</hp:t></hp:run></hp:p><unclosed>"
    masked = read_export._mask_xml_split_runs(broken_xml)
    assert "34-5678" not in masked
    assert "010-****-****" in masked


def test_mail_merge_confinement_dot_filename_limits_and_master_page_ruby(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_doc = _make_doc(outside / "secret.hwpx", "{{name}}")

    with active_workspace_resolver(WorkspaceResolver((ws.resolve(),), "test")):
        with pytest.raises(WorkspacePathError):
            mail_merge.inspect_mail_merge_placeholders(outside_doc)
        with pytest.raises(WorkspacePathError):
            mail_merge.merge_template_rows(outside_doc, [{"name": "Kim"}], output_dir=ws / "out")

    template_path = _make_doc(ws / "tmpl.hwpx", "이름: {{name}}")
    out_dir = ws / "out"
    with active_workspace_resolver(WorkspaceResolver((ws.resolve(),), "test")):
        report = mail_merge.merge_template_rows(
            template_path,
            [{"name": ". "}, {"name": ".. "}],
            output_dir=out_dir,
            filename_pattern="{name}",
        )
    assert report["ok"] is True
    assert not (ws / "out.hwpx").exists()
    assert (out_dir / "001.hwpx").is_file()
    assert (out_dir / "002.hwpx").is_file()

    # Row cap and file-size cap enforcement
    with pytest.raises(ValueError, match="maximum row limit"):
        mail_merge.load_mail_merge_rows([{"name": "x"}] * (mail_merge._MAX_MAIL_MERGE_ROWS + 1))

    big_csv = ws / "big.csv"
    big_csv.write_text("name\nAlice\n", encoding="utf-8")
    monkeypatch.setattr(mail_merge, "_MAX_DATA_FILE_BYTES", 5)
    with active_workspace_resolver(WorkspaceResolver((ws.resolve(),), "test")), pytest.raises(
        ValueError, match="maximum size"
    ):
        mail_merge.load_mail_merge_rows(big_csv)

    # Master-page ruby placeholder consistency: _replace_token matches _template_text
    doc = HwpxDocument.new()
    master_page = doc.parts.add_master_page()
    mp_para = master_page.add_paragraph("바탕")
    mp_para.add_dutmal("{{title}}", "{{sub}}")
    assert mail_merge._template_text(doc).count("{{title}}") == 1
    assert mail_merge._template_text(doc).count("{{sub}}") == 1
    replaced = mail_merge._replace_token(doc, "{{title}}", "제목")
    replaced += mail_merge._replace_token(doc, "{{sub}}", "부제")
    assert replaced == 2
    assert "{{title}}" not in mail_merge._template_text(doc)
    assert "{{sub}}" not in mail_merge._template_text(doc)


def test_mail_merge_xlsx_runs_zip_guard_before_openpyxl(tmp_path: Path) -> None:
    bad_xlsx = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(bad_xlsx, "w") as zout:
        zout.writestr("../escape.xml", b"<x/>")
    with pytest.raises(opc_security.HwpxSecurityError):
        mail_merge.load_mail_merge_rows(bad_xlsx)


def test_mixed_form_and_layout_preview_enforce_zip_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        zout.writestr("a.xml", b"a" * 60)
        zout.writestr("b.xml", b"b" * 60)
    archive_bytes = buf.getvalue()

    monkeypatch.setattr(mixed_form, "MAX_ZIP_TOTAL_UNCOMPRESSED_BYTES", 80)
    diff = mixed_form._member_diff(archive_bytes, archive_bytes)
    assert diff["ok"] is False
    assert diff["diffComputed"] is False
    assert diff["errorCode"] == "HwpxSecurityError"

    monkeypatch.setattr(opc_security, "MAX_ZIP_TOTAL_UNCOMPRESSED_BYTES", 80)
    with pytest.raises(opc_security.HwpxSecurityError):
        layout_preview._read_package_parts(archive_bytes)
