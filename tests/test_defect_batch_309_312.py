# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the defect batch #309-#312.

#309 regex safety, #310 outbound network policy, #311 mail merge bounds and
master-page 덧말, #312 render transport replay, upload size and socket timeout.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import ipaddress
import json
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from hwpx import HwpxDocument
from hwpx_automation.mail_merge import merge_template_rows
from hwpx_automation.network_policy import (
    NetworkPolicy,
    NetworkPolicyError,
    build_policy_opener,
)
from hwpx_automation.utils.helpers import compile_safe_regex
from hwpx_automation.workflow import render_transport
from hwpx_automation.workflow.render_queue import DurableRenderQueue, RenderQueueError
from hwpx_automation.workflow.render_security import RenderSecurityPolicy
from hwpx_automation.workflow.render_transport import (
    RemoteRenderClientV2,
    request_signature,
    serve_private_queue,
)
from hwpx_automation.workflow.rendering import RenderJobV2

# ---------------------------------------------------------------------------
# #309: one rule for patterns that can backtrack exponentially
# ---------------------------------------------------------------------------

_UNSAFE_PATTERNS = [
    # nested quantifiers (kept from before)
    r"(a+)+",
    r"(a*)*b",
    r"([a-z]+){2,}",
    # alternation whose branches can start alike, inside a repetition
    r"(a|a)*$",
    r"(a|ab)*c",
    r"(ab|[a-z]c)*x",
    r"(.|a)*$",
    r"([^b]|a)*$",
    r"(x(a|a))*y",
    r"(?i:(Ab|aC))*x",
    r"(\w\w|\d\d)+$",
    # a branch that can match nothing, inside a repetition
    r"(a|)*b",
    r"(foo|(?:bar)?)+$",
]

_SAFE_PATTERNS = [
    r"^\s*(?:Q?\d+)[.)]\s+",
    r"(a|b)*c",
    r"(ab|cd)*$",
    r"(\d\d|\D\D)+$",
    r"(foo|bar)+",
    r"제\s*\d+\s*(조|항)",
    r"(가|나)*끝",
    r"(a|a)",  # alternation outside any repetition
    r"(?:[0-9]+[.)])|(?:[A-Z][.)])",
]


@pytest.mark.parametrize("pattern", _UNSAFE_PATTERNS)
def test_309_patterns_that_can_backtrack_exponentially_are_refused(pattern: str) -> None:
    with pytest.raises(ValueError, match="unsafe"):
        compile_safe_regex(pattern)


@pytest.mark.parametrize("pattern", _SAFE_PATTERNS)
def test_309_patterns_with_one_way_to_match_still_compile(pattern: str) -> None:
    assert compile_safe_regex(pattern).pattern == pattern


# ---------------------------------------------------------------------------
# #310: IPv4 carried in IPv6, and environment proxies
# ---------------------------------------------------------------------------

_PRIVATE_IN_IPV6 = [
    "::ffff:127.0.0.1",  # IPv4-mapped
    "::ffff:10.0.0.1",
    "64:ff9b::a00:1",  # NAT64 well-known prefix, 10.0.0.1
    "64:ff9b::7f00:1",  # NAT64, 127.0.0.1
    "64:ff9b::a9fe:a9fe",  # NAT64, 169.254.169.254 (metadata)
    "::7f00:1",  # IPv4-compatible, 127.0.0.1
    "2002:7f00:1::",  # 6to4, 127.0.0.1
    "2002:a00:1::1",  # 6to4, 10.0.0.1
    "2001:0:4136:e378:8000:63bf:80ff:fffe",  # Teredo, client 127.0.0.1
]


@pytest.mark.parametrize("address", _PRIVATE_IN_IPV6)
def test_310_ipv6_forms_of_private_ipv4_are_judged_by_the_ipv4(address: str) -> None:
    policy = NetworkPolicy()
    assert not policy._address_allowed(ipaddress.ip_address(address))
    with pytest.raises(NetworkPolicyError):
        policy.validate_connected_address(address)
    with pytest.raises(NetworkPolicyError):
        policy.validate_url(f"https://[{address}]/document.hwpx")


@pytest.mark.parametrize("address", ["64:ff9b::808:808", "::ffff:8.8.8.8", "2606:4700::1111"])
def test_310_ipv6_forms_of_public_addresses_stay_allowed(address: str) -> None:
    assert NetworkPolicy()._address_allowed(ipaddress.ip_address(address))


def test_310_metadata_stays_denied_even_with_private_network_allowed() -> None:
    policy = NetworkPolicy(allow_private_network=True)
    assert policy._address_allowed(ipaddress.ip_address("64:ff9b::a00:1"))
    assert not policy._address_allowed(ipaddress.ip_address("64:ff9b::a9fe:a9fe"))


def test_310_policy_opener_ignores_environment_proxies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    # urllib's own opener would pick the proxy up from the environment ...
    assert any(
        isinstance(handler, ProxyHandler) and handler.proxies
        for handler in build_opener().handlers
    )
    # ... the policy opener has no handler that sends a request through one.
    opener = build_policy_opener(NetworkPolicy())
    assert not any(
        isinstance(handler, ProxyHandler) and handler.proxies for handler in opener.handlers
    )


# ---------------------------------------------------------------------------
# #311: mail merge limits and 덧말 on master pages
# ---------------------------------------------------------------------------


def _template(path: Path) -> Path:
    doc = HwpxDocument.new(empty_first_line=True)
    doc.add_paragraph("이름: {{name}}")
    doc.save(path)
    return path


def _template_with_master_page_ruby(path: Path) -> Path:
    doc = HwpxDocument.new(empty_first_line=True)
    doc.add_paragraph("이름: {{name}}")
    holder = doc.add_paragraph("")
    doc.shapes.add_ruby("{{who}}", "{{sub}}", paragraph=holder)
    master = doc.parts.add_master_page(text="바탕", page_type="BOTH", section=0)
    for run in [child for child in holder.element if child.tag.endswith("}run")]:
        master.paragraphs[0].element.append(copy.deepcopy(run))
    holder.element.getparent().remove(holder.element)
    master.mark_dirty()
    doc.save(path)
    return path


def test_311_ruby_on_a_master_page_is_replaced_where_it_is_found(tmp_path: Path) -> None:
    template = _template_with_master_page_ruby(tmp_path / "tpl.hwpx")
    report = merge_template_rows(
        template, [{"name": "홍길동", "who": "김", "sub": "덧"}], output_dir=tmp_path / "out"
    )
    (row,) = report["rows"]
    assert row["ok"], row
    assert row["unresolvedPlaceholders"] == []
    merged = HwpxDocument.open(row["filename"])
    try:
        rubies = [
            (ruby.text, ruby.ruby_text)
            for place in merged.text.iter_paragraphs()
            if place.where == "master_page"
            for ruby in place.paragraph.rubies
        ]
    finally:
        merged.close()
    assert rubies == [("김", "덧")]


def _write_csv(path: Path, count: int) -> Path:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["name"])
        for index in range(count):
            writer.writerow([f"사람{index}"])
    return path


def test_311_data_file_over_the_size_limit_is_refused_before_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    template = _template(tmp_path / "tpl.hwpx")
    data = _write_csv(tmp_path / "rows.csv", 50)
    monkeypatch.setenv("HWPX_AUTOMATION_MAIL_MERGE_MAX_DATA_BYTES", "64")
    with pytest.raises(ValueError, match="MAX_DATA_BYTES"):
        merge_template_rows(template, data, output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("source", ["csv", "json", "rows", "xlsx"])
def test_311_more_rows_than_the_limit_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    template = _template(tmp_path / "tpl.hwpx")
    rows = [{"name": f"사람{index}"} for index in range(6)]
    if source == "csv":
        data: object = _write_csv(tmp_path / "rows.csv", 6)
    elif source == "json":
        data = tmp_path / "rows.json"
        data.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    elif source == "xlsx":
        openpyxl = pytest.importorskip("openpyxl")
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(["name"])
        for row in rows:
            sheet.append([row["name"]])
        data = tmp_path / "rows.xlsx"
        workbook.save(data)
    else:
        data = rows
    monkeypatch.setenv("HWPX_AUTOMATION_MAIL_MERGE_MAX_ROWS", "5")
    with pytest.raises(ValueError, match="MAX_ROWS"):
        merge_template_rows(template, data, output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_311_results_over_the_output_limit_stop_the_run_before_any_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    template = _template(tmp_path / "tpl.hwpx")
    one = merge_template_rows(template, [{"name": "가"}], output_dir=tmp_path / "probe")
    size = Path(one["rows"][0]["filename"]).stat().st_size
    monkeypatch.setenv("HWPX_AUTOMATION_MAIL_MERGE_MAX_OUTPUT_BYTES", str(size * 2 + size // 2))
    rows = [{"name": f"사람{index}"} for index in range(4)]
    with pytest.raises(ValueError, match="MAX_OUTPUT_BYTES"):
        merge_template_rows(template, rows, output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------------------
# #312: render transport
# ---------------------------------------------------------------------------

SECRET = b"remote-transport-secret"


@pytest.fixture
def queue_server(tmp_path: Path):
    root = tmp_path / "queue"
    queue = DurableRenderQueue(
        root, secret=SECRET, policy=RenderSecurityPolicy(sandbox_root=root / "sandboxes")
    )
    try:
        server = serve_private_queue(
            queue, secret=SECRET, host="127.0.0.1", port=0, allow_insecure_loopback=True
        )
    except PermissionError as exc:
        pytest.skip(f"local socket binding is unavailable: {exc}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _raw_get(server, headers: dict[str, str]) -> int:
    request = Request(f"http://127.0.0.1:{server.server_port}/v1/health", headers=headers)
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as response:
            return response.status
    except Exception as exc:  # HTTPError carries the status
        return int(getattr(exc, "code", 0))


def test_312_a_signed_request_is_taken_once(queue_server) -> None:
    timestamp = str(int(time.time()))
    nonce = "ab" * 16
    headers = {
        "X-HWPX-Timestamp": timestamp,
        "X-HWPX-Nonce": nonce,
        "X-HWPX-Signature": request_signature(SECRET, "GET", "/v1/health", timestamp, b"", nonce),
    }
    assert _raw_get(queue_server, headers) == 200
    assert _raw_get(queue_server, headers) == 401  # the same request again is refused


def test_312_a_request_without_a_signed_nonce_is_refused(queue_server) -> None:
    timestamp = str(int(time.time()))
    unsigned_nonce = {
        "X-HWPX-Timestamp": timestamp,
        "X-HWPX-Signature": request_signature(SECRET, "GET", "/v1/health", timestamp, b""),
    }
    assert _raw_get(queue_server, unsigned_nonce) == 401
    # A nonce added after signing does not match the signature.
    assert _raw_get(queue_server, {**unsigned_nonce, "X-HWPX-Nonce": "cd" * 16}) == 401


def test_312_the_client_sends_a_fresh_nonce_each_time(queue_server) -> None:
    client = RemoteRenderClientV2(
        f"http://127.0.0.1:{queue_server.server_port}", secret=SECRET, allow_insecure_loopback=True
    )
    for _ in range(3):
        assert client.capabilities()["degradedReason"] == "NO_WORKER_HEARTBEAT"


def test_312_nonce_record_refuses_instead_of_forgetting_when_full() -> None:
    seen = render_transport._SeenNonces(window_seconds=300, max_entries=2)
    now = time.time()
    assert seen.accept("a" * 32, int(now), now=now)
    assert seen.accept("b" * 32, int(now), now=now)
    with pytest.raises(RenderQueueError) as excinfo:
        seen.accept("c" * 32, int(now), now=now)
    assert excinfo.value.code == "REMOTE_REPLAY_WINDOW_FULL"
    assert not seen.accept("a" * 32, int(now), now=now + 1)
    # Once the window has passed, the old nonces are dropped and room is made.
    later = now + 302
    assert seen.accept("c" * 32, int(later), now=later)


def test_312_submit_refuses_a_source_over_the_upload_limit_before_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = RemoteRenderClientV2(
        "http://127.0.0.1:9", secret=SECRET, allow_insecure_loopback=True, max_upload_bytes=16
    )
    source = tmp_path / "input.hwpx"
    source.write_bytes(b"x" * 17)
    sent: list[object] = []
    monkeypatch.setattr(client, "_request", lambda *a, **k: sent.append(a))
    job = RenderJobV2(
        job_id="upload-limit-0001",
        workflow_id="upload-limit-wf",
        idempotency_key="upload-limit-key",
        source_content_hash="sha256:" + hashlib.sha256(b"x" * 17).hexdigest(),
        source_size_bytes=17,
        submitted_at=datetime(2026, 12, 7, tzinfo=timezone.utc),
    )
    with pytest.raises(RenderQueueError) as excinfo:
        client.submit(job, source)
    assert excinfo.value.code == "UPLOAD_TOO_LARGE"
    assert sent == []
    with pytest.raises(ValueError, match="max_upload_bytes"):
        RemoteRenderClientV2(
            "http://127.0.0.1:9", secret=SECRET, allow_insecure_loopback=True, max_upload_bytes=0
        )


def test_312_handler_times_out_a_stalled_client() -> None:
    handler = render_transport.make_queue_handler(
        SimpleNamespace(policy=SimpleNamespace(max_input_bytes=1024)),  # type: ignore[arg-type]
        secret=SECRET,
        request_timeout_seconds=7,
    )
    assert handler.timeout == 7
    default = render_transport.make_queue_handler(
        SimpleNamespace(policy=SimpleNamespace(max_input_bytes=1024)),  # type: ignore[arg-type]
        secret=SECRET,
    )
    assert default.timeout and default.timeout > 0


def test_312_a_silent_connection_does_not_hold_the_server(queue_server) -> None:
    queue_server.RequestHandlerClass.timeout = 0.5
    stalled = socket.create_connection(("127.0.0.1", queue_server.server_port))
    try:
        stalled.sendall(b"GET /v1/health HTTP/1.1\r\n")  # never finishes the request
        stalled.settimeout(5)
        started = time.monotonic()
        assert stalled.recv(1) == b""  # the server closes it
        assert time.monotonic() - started < 4
    finally:
        stalled.close()
