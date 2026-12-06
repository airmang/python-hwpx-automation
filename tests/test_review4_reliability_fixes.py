# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Round-4 reliability, transport, evalplan ZIP, and launcher fixes."""

from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from hwpx import HwpxDocument
from hwpx_automation.hwpx_ops import HwpxOps
from hwpx_automation.office.evalplan import runtime as evalplan_runtime
from hwpx_automation.ops_services import context as ops_context
from hwpx_automation.workflow import render_transport
from hwpx_automation.workflow.render_queue import DurableRenderQueue, RenderQueueError
from hwpx_automation.workflow.render_security import RenderSecurityPolicy
from hwpx_automation.workflow.rendering import RenderJobV2
from hwpx_automation.workflow.store import WorkflowStore


def _minimal_hwpx_bytes() -> bytes:
    with HwpxDocument.new() as document:
        document.add_paragraph("hello")
        return document.to_bytes()


# ---------------------------------------------------------------------------
# H-05: Bounded ZIP reads in evalplan/runtime.py
# ---------------------------------------------------------------------------


def test_evalplan_zip_readers_reject_traversal_and_oversized_or_spoofed_members(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    valid_bytes = _minimal_hwpx_bytes()
    assert evalplan_runtime._placeholder_paragraphs(valid_bytes) == []
    assert evalplan_runtime._changed_part_names(valid_bytes, valid_bytes) == []
    cleaned, _report = evalplan_runtime.finalize_evalplan(
        valid_bytes, evalplan_runtime.EvalPlanContent()
    )
    assert isinstance(cleaned, (bytes, bytearray))

    traversal_buf = io.BytesIO()
    with zipfile.ZipFile(traversal_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        zout.writestr("../evil.xml", "<evil/>")
        zout.writestr("Contents/section0.xml", "<sec/>")
        zout.writestr("Contents/header.xml", "<hdr/>")
    traversal_bytes = traversal_buf.getvalue()

    with pytest.raises(ValueError, match="Unsafe ZIP member path"):
        evalplan_runtime._placeholder_paragraphs(traversal_bytes)
    with pytest.raises(ValueError, match="Unsafe ZIP member path"):
        evalplan_runtime._clean_placeholder_lines(traversal_bytes, "생성")
    with pytest.raises(ValueError, match="Unsafe ZIP member path"):
        evalplan_runtime._changed_part_names(valid_bytes, traversal_bytes)
    with pytest.raises(ValueError, match="Unsafe ZIP member path"):
        evalplan_runtime.finalize_evalplan(
            traversal_bytes, evalplan_runtime.EvalPlanContent()
        )

    # Spoofed header file_size=0 or compressed stream expanding past _MAX_ZIP_MEMBER_BYTES
    monkeypatch.setattr(evalplan_runtime, "_MAX_ZIP_MEMBER_BYTES", 256)
    monkeypatch.setattr(evalplan_runtime, "_ZIP_READ_CHUNK_BYTES", 64)
    bomb_buf = io.BytesIO()
    with zipfile.ZipFile(bomb_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        info = zipfile.ZipInfo("Contents/section0.xml")
        info.compress_type = zipfile.ZIP_DEFLATED
        zout.writestr(info, b"<p>" + (b"A" * 1024) + b"</p>")
        zout.writestr("Contents/header.xml", "<hh:head/>")
    bomb_bytes = bomb_buf.getvalue()

    with pytest.raises(ValueError, match="exceeds"):
        evalplan_runtime._placeholder_paragraphs(bomb_bytes)
    with pytest.raises(ValueError, match="exceeds"):
        evalplan_runtime._clean_placeholder_lines(bomb_bytes, "생성")
    with pytest.raises(ValueError, match="exceeds"):
        evalplan_runtime._changed_part_names(valid_bytes, bomb_bytes)
    with pytest.raises(ValueError, match="exceeds"):
        evalplan_runtime.finalize_evalplan(
            bomb_bytes, evalplan_runtime.EvalPlanContent()
        )


# ---------------------------------------------------------------------------
# M-04: Render transport timeout, POST replay rejection, and upload cap
# ---------------------------------------------------------------------------


def test_render_transport_handler_timeout_replay_protection_and_upload_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = b"render-secret-round4"
    root = tmp_path / "queue"
    queue = DurableRenderQueue(
        root,
        secret=secret,
        policy=RenderSecurityPolicy(sandbox_root=root / "sandboxes"),
    )

    handler_cls = render_transport.make_queue_handler(queue, secret=secret)
    assert handler_cls.timeout == 30.0
    custom_handler = render_transport.make_queue_handler(
        queue, secret=secret, request_timeout=12.5
    )
    assert custom_handler.timeout == 12.5
    with pytest.raises(ValueError, match="request_timeout must be positive"):
        render_transport.make_queue_handler(queue, secret=secret, request_timeout=0)

    try:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    except PermissionError as exc:
        pytest.skip(f"local socket binding is unavailable in this test sandbox: {exc}")

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_port}"
        client = render_transport.RemoteRenderClientV2(
            base_url,
            secret=secret,
            allow_insecure_loopback=True,
        )

        # Oversized upload fails closed before reading full file into memory.
        capped_client = render_transport.RemoteRenderClientV2(
            base_url,
            secret=secret,
            allow_insecure_loopback=True,
            max_upload_bytes=16,
        )
        small_data = _minimal_hwpx_bytes()
        src = tmp_path / "input.hwpx"
        src.write_bytes(small_data)
        digest = "sha256:" + hashlib.sha256(small_data).hexdigest()

        def fail_read_bytes(_self: Path) -> bytes:
            raise AssertionError("submit() must check size without calling read_bytes()")

        job = RenderJobV2(
            job_id="job-round4-0001",
            workflow_id="wf-round4-0001",
            idempotency_key="idem-round4-0001",
            source_content_hash=digest,
            source_size_bytes=len(small_data),
            submitted_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
        )
        with monkeypatch.context() as mp:
            mp.setattr(Path, "read_bytes", fail_read_bytes)
            with pytest.raises(RenderQueueError) as exc_info:
                capped_client.submit(job, src)
            assert exc_info.value.code == "REMOTE_REQUEST_TOO_LARGE"

        # Two legitimate client submissions in the same second both succeed via fresh nonces.
        r1 = client.submit(job, src)
        r2 = client.submit(job, src)
        assert r1.job_id == r2.job_id == job.job_id

        # Exact replay of a signed POST request (with nonce) is rejected with 401 REMOTE_AUTH_REPLAY.
        ts = str(int(time.time()))
        nonce = "fixed-replay-nonce"
        body = json.dumps({}, separators=(",", ":")).encode()
        path = f"/v1/jobs/{job.job_id}/cancel"
        sig = render_transport.request_signature(
            secret, "POST", path, ts, body, nonce=nonce
        )
        headers = {
            "Content-Type": "application/json",
            "X-HWPX-Timestamp": ts,
            "X-HWPX-Nonce": nonce,
            "X-HWPX-Signature": sig,
        }
        req1 = urllib.request.Request(base_url + path, data=body, method="POST", headers=headers)
        with urllib.request.urlopen(req1, timeout=5) as resp1:
            assert resp1.status == 200

        req2 = urllib.request.Request(base_url + path, data=body, method="POST", headers=headers)
        with pytest.raises(urllib.error.HTTPError) as http_err:
            urllib.request.urlopen(req2, timeout=5)
        assert http_err.value.code == 401
        assert json.loads(http_err.value.read()) == {"errorCode": "REMOTE_AUTH_REPLAY"}

        # Legacy signed POST without X-HWPX-Nonce is also blocked on replay.
        legacy_sig = render_transport.request_signature(secret, "POST", path, ts, body)
        legacy_headers = {
            "Content-Type": "application/json",
            "X-HWPX-Timestamp": ts,
            "X-HWPX-Signature": legacy_sig,
        }
        req3 = urllib.request.Request(
            base_url + path, data=body, method="POST", headers=legacy_headers
        )
        with urllib.request.urlopen(req3, timeout=5) as resp3:
            assert resp3.status == 200
        req4 = urllib.request.Request(
            base_url + path, data=body, method="POST", headers=legacy_headers
        )
        with pytest.raises(urllib.error.HTTPError) as legacy_err:
            urllib.request.urlopen(req4, timeout=5)
        assert legacy_err.value.code == 401
        assert json.loads(legacy_err.value.read()) == {"errorCode": "REMOTE_AUTH_REPLAY"}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------------------
# L-02: WorkflowStore._connect() closes connection without no-op `with connection:`
# ---------------------------------------------------------------------------


def test_workflow_store_connect_autocommits_and_closes_on_exit_and_error(
    tmp_path: Path,
) -> None:
    store = WorkflowStore(tmp_path / "workflow.sqlite3", encryption_key=b"r" * 32)
    captured_conn: sqlite3.Connection | None = None
    with store._connect() as conn:
        captured_conn = conn
        assert conn.isolation_level is None
        assert conn.execute("SELECT 1").fetchone()[0] == 1
    assert captured_conn is not None
    with pytest.raises(sqlite3.ProgrammingError):
        captured_conn.execute("SELECT 1")

    errored_conn: sqlite3.Connection | None = None
    with pytest.raises(RuntimeError, match="boom"), store._connect() as conn:
        errored_conn = conn
        raise RuntimeError("boom")
    assert errored_conn is not None
    with pytest.raises(sqlite3.ProgrammingError):
        errored_conn.execute("SELECT 1")


# ---------------------------------------------------------------------------
# L-03: ops_services closes temporary .hwp ZipFile across callers
# ---------------------------------------------------------------------------


def test_ops_services_open_text_source_closes_temporary_hwp_zipfile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    hwp_path = ws / "sample.hwp"
    hwpx_path = ws / "sample.hwpx"
    valid_bytes = _minimal_hwpx_bytes()
    hwp_path.write_bytes(b"placeholder-hwp")
    hwpx_path.write_bytes(valid_bytes)

    opened_zips: list[zipfile.ZipFile] = []
    real_hwpx_view_bytes = ops_context.hwpx_view_bytes

    def fake_hwpx_view_bytes(_path: Path) -> bytes:
        return valid_bytes

    real_zipfile = ops_context.ZipFile

    class TrackedZipFile(real_zipfile):
        def __init__(self, *args: object, **kwargs: object) -> None:
            super().__init__(*args, **kwargs)
            opened_zips.append(self)

    monkeypatch.setattr(ops_context, "hwpx_view_bytes", fake_hwpx_view_bytes)
    monkeypatch.setattr(ops_context, "ZipFile", TrackedZipFile)
    assert real_hwpx_view_bytes is not None

    ops = HwpxOps(base_directory=ws)
    ctx = ops._services.context

    with ctx._open_text_source(hwpx_path) as source:
        assert isinstance(source, Path) and source == hwpx_path

    with ctx._open_text_source(hwp_path) as source:
        assert isinstance(source, TrackedZipFile)
        assert source.fp is not None
    assert opened_zips[-1].fp is None

    with pytest.raises(RuntimeError, match="inner failure"), ctx._open_text_source(hwp_path) as source:
        assert isinstance(source, TrackedZipFile)
        raise RuntimeError("inner failure")
    assert opened_zips[-1].fp is None

    # End-to-end ReadQueryService calls close temporary .hwp ZipFiles.
    before_count = len(opened_zips)
    ops._services.read_query.text_extract_report("sample.hwp")
    ops._services.read_query.object_find_by_tag("sample.hwp", "p")
    ops._services.read_query.object_find_by_attr("sample.hwp", "p", "id", None)
    assert len(opened_zips) - before_count == 3
    assert all(zf.fp is None for zf in opened_zips[before_count:])


# ---------------------------------------------------------------------------
# M-08: Launcher handles leading-zero intervals without bash octal error
# ---------------------------------------------------------------------------


def test_launcher_handles_leading_zero_update_intervals() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    template = repo_root / "plugins-src" / "packaging" / "templates" / "hwpx-automation-mcp"

    syntax = subprocess.run(
        ["bash", "-n", str(template)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert syntax.returncode == 0, syntax.stderr

    text = template.read_text(encoding="utf-8")
    assert 'STACK_UPDATE_INTERVAL_HOURS="$((10#${STACK_UPDATE_INTERVAL_HOURS}))"' in text
    assert '$((10#${STACK_UPDATE_INTERVAL_HOURS} * 60))' in text

    script = """
set -euo pipefail
STAMP_FILE="/nonexistent-stamp-file"
for raw in "08" "09" "00" "00000008" "99999999999999999999" "abc"; do
  STACK_UPDATE_INTERVAL_HOURS="${raw}"
  case "${STACK_UPDATE_INTERVAL_HOURS}" in ''|*[!0-9]*) STACK_UPDATE_INTERVAL_HOURS=24 ;; esac
  STACK_UPDATE_INTERVAL_HOURS="${STACK_UPDATE_INTERVAL_HOURS#"${STACK_UPDATE_INTERVAL_HOURS%%[!0]*}"}"
  STACK_UPDATE_INTERVAL_HOURS="${STACK_UPDATE_INTERVAL_HOURS:-0}"
  if [ "${#STACK_UPDATE_INTERVAL_HOURS}" -gt 6 ]; then
    STACK_UPDATE_INTERVAL_HOURS=24
  fi
  STACK_UPDATE_INTERVAL_HOURS="$((10#${STACK_UPDATE_INTERVAL_HOURS}))"
  mins=$((10#${STACK_UPDATE_INTERVAL_HOURS} * 60))
  printf '%s:%s\\n' "${STACK_UPDATE_INTERVAL_HOURS}" "${mins}"
done
"""
    res = subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == [
        "8:480",
        "9:540",
        "0:0",
        "8:480",
        "24:1440",
        "24:1440",
    ]
