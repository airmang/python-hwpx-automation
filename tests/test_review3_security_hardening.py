# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Round-3 automation security, sandbox, PII, and input-limit fixes."""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import io
import json
import re
import socket
import ssl
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from hwpx import HwpxDocument

from hwpx_automation import agent_document as agent_doc_mod
from hwpx_automation import mail_merge, quality as quality_contract
from hwpx_automation.configuration import canonical_env_name
from hwpx_automation.errors import HwpDocumentError
from hwpx_automation.handlers import (
    agent_document as agent_handler,
    quality_render,
    read_export,
    specialized,
)
from hwpx_automation.network_policy import (
    NetworkPolicy,
    NetworkPolicyError,
    _PolicyHTTPConnection,
    _PolicyHTTPSConnection,
)
from hwpx_automation.office.compliance.pii import PIIPolicy, detect_pii, mask_pii
from hwpx_automation.runtime_services import RUNTIME_SERVICES
from hwpx_automation.utils.helpers import compile_safe_regex
from hwpx_automation.workflow import render_queue
from hwpx_automation.workflow.models import WorkOrder, WorkflowPolicy, WorkflowRecord, WorkflowState
from hwpx_automation.workflow.render_security import HWPX_MEDIA_TYPE, RenderSecurityViolation
from hwpx_automation.workflow.service import WorkflowService
from hwpx_automation.workflow.store import WorkflowStore
from hwpx_automation.workspace import (
    WORKSPACE_ROOTS_ENV,
    WorkspacePathError,
    WorkspaceResolver,
    active_workspace_resolver,
)

VALID_PNG_1X1_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _make_simple_doc(path: Path, text: str = "테스트 본문") -> Path:
    doc = HwpxDocument.new()
    doc.add_paragraph(text)
    doc.save(path)
    return path


def _make_hwpx_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", HWPX_MEDIA_TYPE)
        zf.writestr("Contents/section0.xml", b"<hs:sec/>")
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# C-02: Recursive load_mail_merge_rows arbitrary outside-workspace file read
# ---------------------------------------------------------------------------


def test_c02_load_mail_merge_rows_blocks_nested_paths_in_mapping_and_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    secret_csv = outside / "secret.csv"
    secret_csv.write_text("name\nsecret_user\n", encoding="utf-8")

    # Mapping with nested path string under "rows" or "data" must be rejected.
    with pytest.raises(mail_merge.MailMergeDataError):
        mail_merge.load_mail_merge_rows({"rows": str(secret_csv)})
    with pytest.raises(mail_merge.MailMergeDataError):
        mail_merge.load_mail_merge_rows({"data": str(secret_csv)})

    # JSON file containing a path string or mapping-to-path must also be rejected.
    nested_json = workspace / "nested.json"
    nested_json.write_text(json.dumps({"rows": str(secret_csv)}), encoding="utf-8")
    with pytest.raises(mail_merge.MailMergeDataError):
        mail_merge.load_mail_merge_rows(nested_json)

    string_json = workspace / "string.json"
    string_json.write_text(json.dumps(str(secret_csv)), encoding="utf-8")
    with pytest.raises(mail_merge.MailMergeDataError):
        mail_merge.load_mail_merge_rows(string_json)

    # Active workspace resolver must block direct outside-workspace path reads.
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    with active_workspace_resolver(WorkspaceResolver.from_environment()):
        with pytest.raises(WorkspacePathError):
            mail_merge.load_mail_merge_rows(str(secret_csv))

    # Handler-level mail_merge must also block mapping-to-path and raw string data_rows.
    template = _make_simple_doc(workspace / "tpl.hwpx", "안녕 {{name}}")
    with pytest.raises(mail_merge.MailMergeDataError):
        specialized.mail_merge(
            str(template),
            data_rows={"rows": str(secret_csv)},
            output_dir=str(workspace / "out"),
        )
    with pytest.raises(ValueError, match="not a file path"):
        specialized.mail_merge(
            str(template),
            data_rows=str(secret_csv),  # type: ignore[arg-type]
            output_dir=str(workspace / "out"),
        )


# ---------------------------------------------------------------------------
# H-08: Arbitrary outside-workspace file read (SHA-256 oracle & OOM) in agent/blueprint errors
# ---------------------------------------------------------------------------


def test_h08_agent_and_blueprint_error_handlers_never_hash_unconfined_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    secret = outside / "secret.bin"
    secret.write_bytes(b"super-secret-contents")
    secret_hash = "sha256:" + hashlib.sha256(b"super-secret-contents").hexdigest()

    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))

    # Handler functions must re-raise WorkspacePathError rather than hashing the file.
    with pytest.raises(WorkspacePathError):
        agent_handler.apply_document_commands(
            filename=str(secret),
            output=str(workspace / "out.hwpx"),
            commands=[{"commandId": "c1", "op": "set", "path": "/section[1]/paragraph[1]", "properties": {"text": "x"}}],
        )

    with pytest.raises(WorkspacePathError):
        agent_handler.replay_document_blueprint(
            {
                "bundle": {"filename": str(workspace / "bundle.hwpxbp")},
                "target": {"input": str(secret), "output": str(workspace / "out.hwpx")},
            }
        )

    # Direct error payload helpers default to input_confined=False and never read the file.
    batch_err = agent_doc_mod.batch_error_payload(
        RuntimeError("boom"),
        input_filename=str(secret),
        output_filename=str(workspace / "out.hwpx"),
        dry_run=False,
    )
    assert batch_err["inputRevision"] == agent_doc_mod._EMPTY_REVISION
    assert batch_err["inputRevision"] != secret_hash

    replay_err = agent_doc_mod.blueprint_replay_error_payload(
        RuntimeError("boom"),
        request={"target": {"input": str(secret), "output": str(workspace / "out.hwpx")}, "bundle": {}},
    )
    assert replay_err["inputRevision"] == agent_doc_mod._EMPTY_REVISION
    assert replay_err["inputRevision"] != secret_hash

    # Even when confined, files exceeding the byte cap are not hashed into memory.
    big_file = workspace / "big.bin"
    big_file.write_bytes(b"x" * 64)
    assert (
        agent_doc_mod._bounded_file_revision(str(big_file), confined=True, max_bytes=32)
        == agent_doc_mod._EMPTY_REVISION
    )
    assert (
        agent_doc_mod._bounded_file_revision(str(big_file), confined=True, max_bytes=128)
        == "sha256:" + hashlib.sha256(b"x" * 64).hexdigest()
    )


# ---------------------------------------------------------------------------
# M-08: Unbounded base64.b64decode before MAX_INPUT_BYTES check
# ---------------------------------------------------------------------------


def test_m08_load_hwpx_payload_rejects_oversized_base64_before_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(canonical_env_name("MAX_INPUT_BYTES"), "16")
    # 16 bytes -> max_b64_chars = ((16 + 2) // 3) * 4 = 24 chars.
    oversized = "A" * 28

    def _fail_if_called(*args, **kwargs):
        raise AssertionError("base64.b64decode must not be called for oversized input")

    monkeypatch.setattr(base64, "b64decode", _fail_if_called)
    with pytest.raises(ValueError, match="input is too large"):
        read_export._load_hwpx_payload(f"  {oversized}  ", None)


# ---------------------------------------------------------------------------
# M-09: PII masking bypasses & partial leaks under mask=True
# ---------------------------------------------------------------------------


def test_m09_agent_masking_masks_before_truncation_and_blocks_query_oracle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))

    # PII crossing the 512-char _bounded_text truncation boundary (both single and split run).
    doc_path = workspace / "long_pii.hwpx"
    doc = HwpxDocument.new()
    prefix = "가" * 505
    p1 = doc.add_paragraph(f"{prefix} 010-1234-5678 끝")
    _ = p1
    p2 = doc.add_paragraph(f"{'나' * 508}010-")
    p2.add_run("9876-5432", bold=True)
    doc.save(doc_path)

    root = agent_handler.get_document_node(str(doc_path), path="/", depth=3, mask=True)
    assert root.get("ok") is not False
    serialized = json.dumps(root, ensure_ascii=False)
    # The node carries SHA-256 digests of the saved file, which differ on every run and now
    # and then hold one of the four-digit groups below. Only the text is checked for them.
    serialized = re.sub(r"\b[0-9a-f]{64}\b", "", serialized)
    assert "010-1234-5678" not in serialized
    assert "010-12" not in serialized
    assert "1234" not in serialized
    assert "9876" not in serialized
    assert "5432" not in serialized
    assert "010-98" not in serialized

    # Query oracle must not match raw PII when mask=True.
    oracle = agent_handler.query_document_nodes(
        str(doc_path),
        selector='paragraph:contains("010-1234-5678")',
        mask=True,
    )
    assert oracle["nodes"] == []

    # Querying non-PII still works and returns masked text.
    safe_query = agent_handler.query_document_nodes(
        str(doc_path),
        selector='paragraph:contains("가가가")',
        mask=True,
    )
    assert len(safe_query["nodes"]) == 1
    assert "1234" not in safe_query["nodes"][0]["summary"]["text"]
    assert "010-12" not in safe_query["nodes"][0]["summary"]["text"]


def test_m09_find_text_and_package_get_xml_block_pii_oracle_and_split_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))

    doc_path = workspace / "split_pii.hwpx"
    doc = HwpxDocument.new()
    p = doc.add_paragraph("담당자 연락처 010-4321")
    p.add_run("-8765 입니다", bold=True)
    doc.save(doc_path)

    # find_text with mask=True must search masked text (no boolean/count oracle).
    oracle_res = read_export.find_text(str(doc_path), "010-4321-8765", mask=True)
    assert oracle_res["total_matches"] == 0
    assert oracle_res["matches"] == []
    assert oracle_res["outOfScopeMatches"] == 0

    safe_res = read_export.find_text(str(doc_path), "연락처", mask=True)
    assert safe_res["total_matches"] == 1
    assert "4321" not in safe_res["matches"][0]["context"]
    assert "8765" not in safe_res["matches"][0]["context"]

    # package_get_xml with mask=True must mask PII split across sibling <hp:run>/<hp:t> nodes.
    xml_res = read_export.package_get_xml(
        str(doc_path), "Contents/section0.xml", max_chars=20000, mask=True
    )
    xml_text = xml_res["text"]
    assert "4321" not in xml_text
    assert "8765" not in xml_text
    assert "010-****-****" in xml_text


# ---------------------------------------------------------------------------
# M-10: compose_exam write capability, max_rounds bound, .hwp guard, atomic staging/publish
# ---------------------------------------------------------------------------


def test_m10_compose_exam_guards_and_atomic_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    form_path = _make_simple_doc(workspace / "form.hwpx", "양식")
    out_hwpx = workspace / "out.hwpx"

    # Unbounded / invalid max_rounds rejected.
    for bad_rounds in (0, -1, 6, 999, True):
        with pytest.raises(ValueError, match="max_rounds"):
            specialized.compose_exam(
                str(form_path),
                str(out_hwpx),
                exam_md="# 1. 문제",
                max_rounds=bad_rounds,  # type: ignore[arg-type]
                verify=False,
            )

    # Write capability enforced.
    monkeypatch.setattr(
        quality_contract,
        "assert_write_capability",
        lambda: (_ for _ in ()).throw(RuntimeError("write capability blocked")),
    )
    with pytest.raises(RuntimeError, match="write capability blocked"):
        specialized.compose_exam(
            str(form_path), str(out_hwpx), exam_md="# 1. 문제", verify=False
        )
    monkeypatch.setattr(quality_contract, "assert_write_capability", lambda: None)

    # Existing .hwp output refused before compose_exam_into_form runs.
    existing_hwp = workspace / "existing.hwp"
    existing_hwp.write_bytes(b"fake-hwp")
    with pytest.raises(HwpDocumentError) as exc_info:
        specialized.compose_exam(
            str(form_path), str(existing_hwp), exam_md="# 1. 문제", verify=False
        )
    assert exc_info.value.code == "HWP_OVERWRITE_EXISTING"

    # Output is staged in a TemporaryDirectory and published atomically.
    seen_targets: list[Path] = []

    def _fake_compose(form, md, out, **kwargs):
        staged = Path(out)
        seen_targets.append(staged)
        assert staged.resolve() != out_hwpx.resolve()
        _make_simple_doc(staged, "조판 결과")
        return SimpleNamespace(
            render_checked=False,
            splits=None,
            overflow=None,
            placeholders_ok=True,
            rounds=1,
            needs_review=False,
            notes=[],
        )

    monkeypatch.setattr(specialized, "compose_exam_into_form", _fake_compose)
    res = specialized.compose_exam(
        str(form_path), str(out_hwpx), exam_md="# 1. 문제", max_rounds=2, verify=False
    )
    assert res["ok"] is True
    assert len(seen_targets) == 1
    assert out_hwpx.exists()


# ---------------------------------------------------------------------------
# M-11: Bounded read in render_submit & pre-limit ZIP entry check in inspect_hwpx
# ---------------------------------------------------------------------------


def test_m11_render_submit_bounds_read_and_inspect_hwpx_checks_entry_limit_before_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))

    doc_path = workspace / "large.hwpx"
    doc_path.write_bytes(b"A" * 1024)

    fake_client = SimpleNamespace(
        queue=SimpleNamespace(policy=SimpleNamespace(max_input_bytes=128))
    )
    monkeypatch.setattr(quality_render, "_render_client", lambda: fake_client)

    def _fail_read_bytes(self):
        raise AssertionError("render_submit must not call unbounded Path.read_bytes()")

    monkeypatch.setattr(Path, "read_bytes", _fail_read_bytes)

    with pytest.raises(RenderSecurityViolation) as exc_info:
        quality_render.render_submit(str(doc_path), idempotency_key="k1")
    assert exc_info.value.code == "INPUT_TOO_LARGE"

    # inspect_hwpx must check entry count BEFORE opening/decompressing any ZIP member.
    payload = _make_hwpx_zip({f"Contents/extra_{i}.xml": b"<x/>" for i in range(10)})

    def _fail_zip_open(self, *args, **kwargs):
        raise AssertionError("ZipFile.open must not be called when entry count exceeds limit")

    monkeypatch.setattr(zipfile.ZipFile, "open", _fail_zip_open)
    with pytest.raises(RenderSecurityViolation) as zip_exc:
        render_queue.inspect_hwpx(
            payload,
            filename="many.hwpx",
            principal_id="tester",
            max_zip_entries=5,
        )
    assert zip_exc.value.code == "ZIP_ENTRY_LIMIT"


# ---------------------------------------------------------------------------
# L-04: place_seal passes image_format to _decode_image_base64
# ---------------------------------------------------------------------------


def test_l04_place_seal_validates_image_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    doc_path = _make_simple_doc(workspace / "seal.hwpx", "발신명의")

    # PNG bytes with mismatched image_format="jpeg" must fail validation.
    with pytest.raises(ValueError):
        specialized.place_seal(
            str(doc_path),
            image_base64=VALID_PNG_1X1_B64,
            sender_text="발신명의",
            image_format="jpeg",
            anchor_x=100.0,
            anchor_y=100.0,
        )

    # Unsupported image_format must also fail validation.
    with pytest.raises(ValueError):
        specialized.place_seal(
            str(doc_path),
            image_base64=VALID_PNG_1X1_B64,
            sender_text="발신명의",
            image_format="svg",
            anchor_x=100.0,
            anchor_y=100.0,
        )


# ---------------------------------------------------------------------------
# L-05: Shared ReDoS regex guard in verify_question_splits & lint_text_conventions
# ---------------------------------------------------------------------------


def test_l05_regex_safety_guard_blocks_redos_patterns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    doc_path = _make_simple_doc(workspace / "exam.hwpx", "1. 문제 본문")

    # Safe regexes still compile.
    assert compile_safe_regex(r"^\s*(?:Q?\d+)[.)]\s+").pattern == r"^\s*(?:Q?\d+)[.)]\s+"

    # Overlong and nested-quantifier patterns are rejected.
    with pytest.raises(ValueError, match="maximum length"):
        compile_safe_regex("a" * 257)
    for evil in ("(a+)+", "(a*)*", "(.+)+", "(a?)+", "([a-z]+){2,}"):
        with pytest.raises(ValueError, match="nested quantifiers"):
            compile_safe_regex(evil)

    # verify_question_splits returns structured INVALID_ARGUMENT error.
    split_res = specialized.verify_question_splits(str(doc_path), marker_regex="(a+)+")
    assert split_res["ok"] is False
    assert split_res["errorCode"] == "INVALID_ARGUMENT"
    assert split_res["error"] == "InvalidRegex"

    # lint_text_conventions raises ValueError before compiling unsafe regexes.
    with pytest.raises(ValueError, match="nested quantifiers"):
        RUNTIME_SERVICES.ops.lint_text_conventions(str(doc_path), forbid_patterns=["(a+)+"])


# ---------------------------------------------------------------------------
# L-06: DNS-rebinding TCP/TLS handshake prevented before peer IP validation
# ---------------------------------------------------------------------------


def test_l06_policy_connections_validate_dns_before_socket_and_preserve_sni(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    policy = NetworkPolicy(allow_private_network=False, allow_http=True)

    # 1) Disallowed IP (or mixed public + loopback) fails BEFORE socket.socket is called.
    def _evil_dns(_host, port, *, type):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port)),
        ]

    def _fail_socket(*args, **kwargs):
        raise AssertionError("socket.socket must not be called when any resolved IP is denied")

    monkeypatch.setattr(socket, "getaddrinfo", _evil_dns)
    monkeypatch.setattr(socket, "socket", _fail_socket)

    with pytest.raises(NetworkPolicyError):
        _PolicyHTTPConnection("rebind.example", port=80, policy=policy).connect()
    with pytest.raises(NetworkPolicyError):
        _PolicyHTTPSConnection("rebind.example", port=443, policy=policy).connect()

    # 2) Validated public IP connects directly to IP sockaddr and wraps TLS with server_hostname.
    dns_calls: list[tuple[str, int]] = []
    connected_addrs: list[tuple[str, int]] = []
    wrapped_hostnames: list[str | None] = []

    def _good_dns(host, port, *, type):
        dns_calls.append((host, port))
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    class _FakeSocket:
        def settimeout(self, _timeout):
            pass

        def bind(self, _addr):
            pass

        def connect(self, addr):
            connected_addrs.append(addr)

        def getpeername(self):
            return ("93.184.216.34", 443)

        def close(self):
            pass

    class _FakeContext:
        verify_mode = ssl.CERT_REQUIRED
        check_hostname = True

        def wrap_socket(self, sock, *, server_hostname=None):
            wrapped_hostnames.append(server_hostname)
            return sock

    monkeypatch.setattr(socket, "getaddrinfo", _good_dns)
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: _FakeSocket())

    conn = _PolicyHTTPSConnection(
        "example.test", port=443, policy=policy, context=_FakeContext()  # type: ignore[arg-type]
    )
    conn.connect()
    assert dns_calls == [("example.test", 443)]
    assert connected_addrs == [("93.184.216.34", 443)]
    assert wrapped_hostnames == ["example.test"]


# ---------------------------------------------------------------------------
# L-07: Cross-workspace _render_job confinement & full-width contextual account PII
# ---------------------------------------------------------------------------


def test_l07_workflow_render_job_requires_confined_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "ws"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    secret_out = outside / "secret.hwpx"
    secret_out.write_bytes(b"outside-secret-bytes")

    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    svc = WorkflowService({}, store=WorkflowStore(workspace / "workflows.sqlite3"))
    now = datetime.now(timezone.utc)
    record = WorkflowRecord(
        workflow_id="wf-cross-ws",
        state=WorkflowState.VERIFY,
        state_version=1,
        created_at=now,
        updated_at=now,
        work_order=WorkOrder(
            family="known_template_fill",
            idempotency_key="k-cross-ws",
            source_path=str(outside / "source.hwpx"),
            output_path=str(secret_out),
            policy=WorkflowPolicy(require_real_hancom_render=True),
        ),
    )

    with pytest.raises(WorkspacePathError):
        svc._render_job(record)


def test_l07_contextual_account_pii_detects_fullwidth_digits_and_dashes() -> None:
    policy = PIIPolicy(machine_enabled=True, contextual_enabled=True)
    text = "입금 계좌번호: １１０－１２３－４５６７８９ 으로 송금하세요."
    spans = detect_pii(text, policy)
    account_spans = [s for s in spans if s["type"] == "account"]
    assert len(account_spans) == 1
    assert account_spans[0]["value"] == "１１０－１２３－４５６７８９"

    masked = mask_pii(text, policy)
    assert "４５６７８９" not in masked
    assert "１２３" not in masked
