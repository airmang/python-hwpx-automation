# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Round-2 reliability, concurrency, resource-leak, and launcher-lock fixes."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from hwpx import HwpxDocument
from lxml import etree

from hwpx_automation import form_fill, upstream
from hwpx_automation.handlers import specialized
from hwpx_automation.ingest import adapters
from hwpx_automation.ingest._types import DocumentSourceInfo
from hwpx_automation.office.rendering import mac_session
from hwpx_automation.office.rendering import oracle as oracle_mod
from hwpx_automation.storage import HttpDocumentStorage
from hwpx_automation.workflow.render_contracts import RenderJobV2, RenderStatus
from hwpx_automation.workflow.render_queue import DurableRenderQueue, sign_submission
from hwpx_automation.workflow.render_security import RenderSecurityPolicy
from hwpx_automation.workflow.store import WorkflowStore


# ---------------------------------------------------------------------------
# H-13: Launcher refresh/install lock recovery deadlock, TOCTOU, EXIT trap
# ---------------------------------------------------------------------------


def _launcher_harness_setup(tmp_path: Path) -> tuple[Path, dict[str, str], str, str, str]:
    repo_root = Path(__file__).resolve().parents[1]
    plugins_root = repo_root / "plugins-src"
    template = plugins_root / "packaging" / "templates" / "hwpx-automation-mcp"
    harness_bin = plugins_root / "tests" / "launcher_harness" / "bin"
    identity = json.loads(
        (plugins_root / "packaging" / "product-identity.json").read_text(encoding="utf-8")
    )
    core = identity["components"]["core"]["currentVersion"]
    automation = identity["components"]["automation"]["currentVersion"]
    major, minor, patch = core.split(".")
    core_next = f"{major}.{minor}.{int(patch) + 1}"

    env = {
        "PATH": f"{harness_bin}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "FAKE_UV_INDEX": json.dumps(
            {"python-hwpx": [core], "python-hwpx-automation": [automation]}
        ),
        "HWPX_AUTOMATION_DISABLE_LOCAL_EDITABLE": "1",
        "HWPX_AUTOMATION_RUNTIME_ROOT": str(tmp_path / "runtime"),
        "HWPX_STACK_UPDATE_INTERVAL_HOURS": "24",
    }
    return template, env, core, core_next, automation


def test_launcher_reclaims_stale_refresh_and_install_recovery_locks(tmp_path: Path) -> None:
    template, env, core, core_next, automation = _launcher_harness_setup(tmp_path)

    # 1. Stale install.lock.recovery (>2 min old) must not deadlock cold install.
    runtime_root = Path(env["HWPX_AUTOMATION_RUNTIME_ROOT"])
    stale_install_recovery = runtime_root / "install.lock.recovery"
    stale_install_recovery.mkdir(parents=True)
    old_ts = time.time() - 300
    os.utime(stale_install_recovery, (old_ts, old_ts))

    cold = subprocess.run(
        ["bash", str(template), "--help"],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert cold.returncode == 0, cold.stderr
    assert not stale_install_recovery.exists()

    env_dirs = [p for p in (runtime_root / "envs").iterdir() if p.is_dir()]
    assert len(env_dirs) == 1
    env_dir = env_dirs[0]

    # 2. Stale refresh.lock.recovery (>2 min old) + dead-pid refresh.lock must both be reclaimed.
    dead_proc = subprocess.Popen([sys.executable, "-c", "pass"])
    dead_proc.wait(timeout=5)
    stale_refresh_lock = env_dir / "refresh.lock"
    stale_refresh_lock.mkdir()
    (stale_refresh_lock / "pid").write_text(f"{dead_proc.pid}\n", encoding="utf-8")
    stale_refresh_recovery = env_dir / "refresh.lock.recovery"
    stale_refresh_recovery.mkdir()
    os.utime(stale_refresh_recovery, (old_ts, old_ts))

    refresh_env = {
        **env,
        "HWPX_STACK_REFRESH_JOB": "1",
        "FAKE_UV_INDEX": json.dumps(
            {"python-hwpx": [core, core_next], "python-hwpx-automation": [automation]}
        ),
    }
    refreshed = subprocess.run(
        ["bash", str(template)],
        env=refresh_env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert refreshed.returncode == 0, refreshed.stderr
    assert not stale_refresh_recovery.exists()
    assert not stale_refresh_lock.exists()
    assert (env_dir / "current").read_text(encoding="utf-8").strip() == f"gen-{core_next}-{automation}"


def test_launcher_refresh_lock_exit_trap_and_pidless_recheck(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    template = repo_root / "plugins-src" / "packaging" / "templates" / "hwpx-automation-mcp"
    text = template.read_text(encoding="utf-8")

    # Verify pid-less lock age is re-checked inside REFRESH_RECOVERY_LOCK_DIR.
    assert text.count('find "${REFRESH_LOCK_DIR}" -maxdepth 0 -mmin +1') >= 2

    # Extract _reclaim_stale_refresh_lock and _cleanup_refresh_lock and test behavior in bash.
    start = text.index("_reclaim_stale_refresh_lock()")
    end = text.index("# One refresh pass.", start)
    funcs = text[start:end]

    env_dir = tmp_path / "env"
    env_dir.mkdir()
    refresh_lock = env_dir / "refresh.lock"
    refresh_recovery = env_dir / "refresh.lock.recovery"

    # Case A: EXIT cleanup must NOT delete refresh.lock owned by another PID.
    refresh_lock.mkdir()
    (refresh_lock / "pid").write_text("999999999\n", encoding="utf-8")
    script_other_pid = (
        f"set -euo pipefail\n"
        f'ENV_DIR="{env_dir}"\n'
        f'REFRESH_LOCK_DIR="{refresh_lock}"\n'
        f'REFRESH_RECOVERY_LOCK_DIR="{refresh_recovery}"\n'
        f"{funcs}\n"
        f"_cleanup_refresh_lock\n"
    )
    res = subprocess.run(["bash", "-c", script_other_pid], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    assert refresh_lock.is_dir(), "EXIT cleanup must not remove a lock owned by a different PID"

    # Case B: EXIT cleanup MUST delete refresh.lock when pid matches $$.
    script_own_pid = (
        f"set -euo pipefail\n"
        f'ENV_DIR="{env_dir}"\n'
        f'REFRESH_LOCK_DIR="{refresh_lock}"\n'
        f'REFRESH_RECOVERY_LOCK_DIR="{refresh_recovery}"\n'
        f"{funcs}\n"
        f'printf "%s\\n" "$$" > "${{REFRESH_LOCK_DIR}}/pid"\n'
        f"_cleanup_refresh_lock\n"
    )
    res2 = subprocess.run(["bash", "-c", script_own_pid], capture_output=True, text=True, check=False)
    assert res2.returncode == 0, res2.stderr
    assert not refresh_lock.exists(), "EXIT cleanup must remove a lock owned by $$"

    # Case C: Fresh pid-less refresh.lock must NOT be reclaimed by _reclaim_stale_refresh_lock.
    refresh_lock.mkdir()
    script_fresh_pidless = (
        f"set -euo pipefail\n"
        f'ENV_DIR="{env_dir}"\n'
        f'REFRESH_LOCK_DIR="{refresh_lock}"\n'
        f'REFRESH_RECOVERY_LOCK_DIR="{refresh_recovery}"\n'
        f"{funcs}\n"
        f"_reclaim_stale_refresh_lock\n"
    )
    res3 = subprocess.run(["bash", "-c", script_fresh_pidless], capture_output=True, text=True, check=False)
    assert res3.returncode == 0, res3.stderr
    assert refresh_lock.is_dir(), "Fresh pid-less lock must not be stolen"


# ---------------------------------------------------------------------------
# H-14: MacHancomOracle.render_pdf and refresh_document acquire _desktop_turn
# ---------------------------------------------------------------------------


def test_mac_hancom_oracle_render_pdf_and_refresh_acquire_desktop_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "sample.hwpx"
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph("hello")
        doc.save(src)
    finally:
        doc.close()

    oracle = oracle_mod.MacHancomOracle(timeout=30.0)
    monkeypatch.setattr(oracle, "available", lambda: True)

    # 1. When _desktop_turn yields None, neither osascript path runs.
    turn_calls: list[float] = []

    @contextlib.contextmanager
    def _busy_turn(run_timeout: float):
        turn_calls.append(run_timeout)
        yield None

    monkeypatch.setattr(oracle_mod, "_desktop_turn", _busy_turn)
    monkeypatch.setattr(
        oracle,
        "_run_render_script",
        lambda cmd, timeout: (_ for _ in ()).throw(AssertionError("should not run when desktop busy")),
    )
    monkeypatch.setattr(
        oracle_mod.subprocess,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("should not run when desktop busy")),
    )

    out_pdf = tmp_path / "out.pdf"
    assert oracle.render_pdf(str(src), str(out_pdf)) is None
    assert oracle.refresh_document(str(src)) is False
    assert len(turn_calls) == 2

    # 2. When _desktop_turn yields remaining timeout `left`, both pass `left` and `int(min(timeout, left))`.
    @contextlib.contextmanager
    def _remaining_turn(run_timeout: float):
        turn_calls.append(run_timeout)
        yield 12.5

    monkeypatch.setattr(oracle_mod, "_desktop_turn", _remaining_turn)

    render_observed: list[tuple[list[str], float]] = []

    def _fake_render_script(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
        render_observed.append((cmd, timeout))
        Path(cmd[3]).write_bytes(b"%PDF-1.4\n%%EOF\n")
        return subprocess.CompletedProcess(cmd, 0, "OK\n", "")

    monkeypatch.setattr(oracle, "_run_render_script", _fake_render_script)
    rendered = oracle.render_pdf(str(src), str(out_pdf))
    assert rendered == str(out_pdf)
    assert len(render_observed) == 1
    assert render_observed[0][1] == 12.5
    assert render_observed[0][0][4] == "12"

    refresh_observed: list[tuple[list[str], float]] = []

    def _fake_subprocess_run(cmd, **kwargs):
        refresh_observed.append((cmd, kwargs["timeout"]))
        st = os.stat(src)
        os.utime(src, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
        return subprocess.CompletedProcess(cmd, 0, "OK\n", "")

    monkeypatch.setattr(oracle_mod.subprocess, "run", _fake_subprocess_run)
    assert oracle.refresh_document(str(src)) is True
    assert len(refresh_observed) == 1
    assert refresh_observed[0][1] == 12.5
    assert refresh_observed[0][0][3] == "12"


# ---------------------------------------------------------------------------
# H-15 (1): DurableRenderQueue.submit and purge serialized (no blob TOCTOU)
# ---------------------------------------------------------------------------


def _sample_hwpx_bytes(tmp_path: Path, text: str = "queue") -> bytes:
    path = tmp_path / f"{text}.hwpx"
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph(text)
        doc.save(path)
    finally:
        doc.close()
    return path.read_bytes()


def test_render_queue_submit_puts_blob_inside_immediate_tx_and_purge_preserves_new_ref(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = b"\x05" * 32
    policy = RenderSecurityPolicy(
        sandbox_root=tmp_path,
        input_retention_seconds=1,
        output_retention_seconds=1,
    )
    queue = DurableRenderQueue(tmp_path / "queue", secret=secret, policy=policy)
    data = _sample_hwpx_bytes(tmp_path, "toctou")
    digest = "sha256:" + hashlib.sha256(data).hexdigest()

    # Verify submit() calls content.put() while holding the SQLite BEGIN IMMEDIATE write lock.
    write_lock_held_during_put = False
    real_put = queue.content.put

    def _checking_put(payload: bytes, expected_hash: str) -> Path:
        nonlocal write_lock_held_during_put
        probe = sqlite3.connect(queue.db_path, timeout=0.0, isolation_level=None)
        try:
            try:
                probe.execute("BEGIN IMMEDIATE")
                probe.rollback()
                write_lock_held_during_put = False
            except sqlite3.OperationalError:
                write_lock_held_during_put = True
        finally:
            probe.close()
        return real_put(payload, expected_hash)

    monkeypatch.setattr(queue.content, "put", _checking_put)

    now = datetime.now(timezone.utc)
    old_time = now - timedelta(seconds=60)
    job1 = RenderJobV2(
        job_id="render-job-0001",
        workflow_id="workflow-0001",
        idempotency_key="idem-key-0001",
        source_content_hash=digest,
        source_size_bytes=len(data),
        submitted_at=old_time,
    )
    queue.submit(job1, data, signature=sign_submission(secret, job1), principal_id="user-1")
    assert write_lock_held_during_put is True

    # Transition job1 to terminal in the past so purge() deletes it.
    lease = queue.claim("worker-1", now=old_time)
    assert lease is not None
    queue.fail(lease, reason="TEST_DONE", retryable=False, now=old_time)
    blob_path = queue.content.path_for(digest)
    assert blob_path.exists()

    # Submit job2 with the exact same content hash concurrently with purge().
    monkeypatch.setattr(queue.content, "put", real_put)
    job2 = RenderJobV2(
        job_id="render-job-0002",
        workflow_id="workflow-0002",
        idempotency_key="idem-key-0002",
        source_content_hash=digest,
        source_size_bytes=len(data),
        submitted_at=now,
    )
    errors: list[BaseException] = []

    def _run_submit() -> None:
        try:
            queue.submit(job2, data, signature=sign_submission(secret, job2), principal_id="user-1")
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    def _run_purge() -> None:
        try:
            queue.purge(now=datetime.now(timezone.utc))
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    t1 = threading.Thread(target=_run_submit)
    t2 = threading.Thread(target=_run_purge)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert not errors
    # Regardless of which thread ran first, job2 is still queued and its blob MUST exist.
    assert queue.get("render-job-0002").status == RenderStatus.QUEUED
    assert blob_path.exists()


# ---------------------------------------------------------------------------
# H-15 (2): apply_form_fill and scan_personal_info close opened documents
# ---------------------------------------------------------------------------


def test_apply_form_fill_closes_documents_in_finally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "form.hwpx"
    dst = tmp_path / "filled.hwpx"
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph("이름: {{name}}")
        doc.save(src)
    finally:
        doc.close()

    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(tmp_path))

    events: list[str] = []
    real_open_doc = form_fill.open_doc
    real_repair = form_fill._repair_repack_destination

    class _TrackedDoc:
        def __init__(self, inner, label: str) -> None:
            self._inner = inner
            self._label = label

        def close(self) -> None:
            events.append(f"close:{self._label}")
            self._inner.close()

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    open_count = 0

    def _tracked_open(path: str):
        nonlocal open_count
        open_count += 1
        label = f"doc{open_count}"
        events.append(f"open:{label}")
        return _TrackedDoc(real_open_doc(path), label)

    def _tracked_repair(path: Path):
        events.append("repair")
        return real_repair(path)

    monkeypatch.setattr(form_fill, "open_doc", _tracked_open)
    monkeypatch.setattr(form_fill, "_repair_repack_destination", _tracked_repair)

    plan = {
        "plan_id": "plan-close-test",
        "source_path": str(src),
        "mappings": {
            "resolved": [{"kind": "placeholder", "token": "{{name}}", "value": "홍길동"}],
            "unresolved": [],
        },
    }
    result = form_fill.apply_form_fill_workflow(
        analysis=plan,
        source_filename=str(src),
        destination_filename=str(dst),
    )
    assert result["persisted"] is True
    assert events == ["open:doc1", "close:doc1", "repair", "open:doc2", "close:doc2"]

    # Also verify doc1 is closed when saving raises an error.
    events.clear()
    open_count = 0
    monkeypatch.setattr(
        form_fill,
        "_save_form_fill_document",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("save boom")),
    )
    with pytest.raises(RuntimeError, match="save boom"):
        form_fill.apply_form_fill_workflow(
            analysis=plan,
            source_filename=str(src),
            destination_filename=str(dst),
        )
    assert events == ["open:doc1", "close:doc1"]


def test_scan_personal_info_closes_document_in_finally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "pii.hwpx"
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph("연락처: 010-1234-5678")
        doc.save(src)
    finally:
        doc.close()

    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(tmp_path))

    closed = 0
    real_open_doc = specialized.open_doc

    class _TrackedDoc:
        def __init__(self, inner) -> None:
            self._inner = inner

        def close(self) -> None:
            nonlocal closed
            closed += 1
            self._inner.close()

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    monkeypatch.setattr(specialized, "open_doc", lambda path: _TrackedDoc(real_open_doc(path)))
    report = specialized.scan_personal_info(filename=str(src))
    assert report["total"] >= 1
    assert closed == 1

    # Also verify close() runs when _pii_scan_places raises.
    monkeypatch.setattr(
        specialized,
        "_pii_scan_places",
        lambda _doc: (_ for _ in ()).throw(RuntimeError("scan boom")),
    )
    with pytest.raises(RuntimeError, match="scan boom"):
        specialized.scan_personal_info(filename=str(src))
    assert closed == 2


# ---------------------------------------------------------------------------
# M-13: WorkflowStore._open_connection closes SQLite connection on PRAGMA fail
# ---------------------------------------------------------------------------


def test_workflow_store_open_connection_closes_on_pragma_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = WorkflowStore(tmp_path / "wf.sqlite3", encryption_key=b"\x03" * 32)
    closed = False
    real_connect = sqlite3.connect

    class _FailingPragmaConn:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def execute(self, sql: str, *args, **kwargs):
            if "journal_mode=WAL" in sql:
                raise sqlite3.OperationalError("simulated pragma failure")
            return self._inner.execute(sql, *args, **kwargs)

        def close(self) -> None:
            nonlocal closed
            closed = True
            self._inner.close()

        def __setattr__(self, name: str, value) -> None:
            if name == "_inner":
                super().__setattr__(name, value)
            else:
                setattr(self._inner, name, value)

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: _FailingPragmaConn(real_connect(*a, **kw)))
    with pytest.raises(sqlite3.OperationalError, match="simulated pragma failure"):
        store._open_connection()
    assert closed is True


# ---------------------------------------------------------------------------
# M-14: _paragraph_direct_text preserves .tail after inline elements in hp:t
# ---------------------------------------------------------------------------


def test_paragraph_direct_text_preserves_inline_tail_and_excludes_nested_table() -> None:
    hp_ns = "http://www.hancom.co.kr/hwpml/2011/paragraph"
    xml = (
        f'<hp:p xmlns:hp="{hp_ns}">'
        f"<hp:run>"
        f"<hp:t>앞텍스트<hp:tab/>중간텍스트<hp:lineBreak/>뒤텍스트</hp:t>"
        f"<hp:tbl><hp:tr><hp:tc><hp:subList><hp:p>"
        f"<hp:run><hp:t>중첩표제외</hp:t></hp:run>"
        f"</hp:p></hp:subList></hp:tc></hp:tr></hp:tbl>"
        f"</hp:run>"
        f"</hp:p>"
    )
    paragraph = etree.fromstring(xml.encode("utf-8"))
    assert upstream._paragraph_direct_text(paragraph) == "앞텍스트중간텍스트뒤텍스트"


# ---------------------------------------------------------------------------
# M-15: _OwnedMacOracle._run_render_script kills/reaps subprocess on BaseException
# ---------------------------------------------------------------------------


def test_owned_mac_oracle_kills_and_reaps_subprocess_on_base_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    oracle = mac_session._OwnedMacOracle(timeout=30.0)
    calls: list[str] = []

    class _FakePopen:
        def __init__(self, *args, **kwargs) -> None:
            self.returncode: int | None = None
            self._alive = True

        def poll(self):
            return None if self._alive else 0

        def kill(self) -> None:
            calls.append("kill")
            self._alive = False

        def communicate(self, timeout=None):
            calls.append(f"communicate:{timeout}")
            if timeout is not None:
                raise KeyboardInterrupt("user interrupt")
            self.returncode = -9
            return ("", "")

        def wait(self) -> int:
            calls.append("wait")
            self._alive = False
            return -9

    monkeypatch.setattr(mac_session.subprocess, "Popen", _FakePopen)
    with pytest.raises(KeyboardInterrupt, match="user interrupt"):
        oracle._run_render_script(["osascript", "fake.scpt"], 10.0)

    assert calls == ["communicate:10.0", "kill", "communicate:None"]
    assert oracle.process is None


# ---------------------------------------------------------------------------
# M-16: Temp file leaks in storage.py and ingest/adapters.py
# ---------------------------------------------------------------------------


def test_http_storage_save_document_cleans_temp_file_on_os_replace_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _FakeClient:
        def __init__(self) -> None:
            self.uploaded: list[tuple[str, bytes]] = []

        def upload(self, remote_key: str, payload: bytes) -> None:
            self.uploaded.append((remote_key, payload))

    with HttpDocumentStorage(client=_FakeClient()) as storage:
        expected_cache_path = storage._cache_path("remote/doc.hwpx")
        real_replace = os.replace
        doc = HwpxDocument.new()
        try:
            doc.add_paragraph("hello")

            def _failing_replace(src, dst):
                if Path(dst) == expected_cache_path:
                    raise OSError("simulated os.replace failure")
                return real_replace(src, dst)

            monkeypatch.setattr(os, "replace", _failing_replace)
            with pytest.raises(OSError, match="simulated os.replace failure"):
                storage.save_document(doc, Path("remote/doc.hwpx"))
        finally:
            doc.close()

        assert list(storage._cache_dir.iterdir()) == []


def test_ingest_source_path_cleans_temp_file_on_stream_read_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created_names: list[str] = []
    real_ntf = tempfile.NamedTemporaryFile

    def _tracking_ntf(*args, **kwargs):
        f = real_ntf(*args, **kwargs)
        created_names.append(f.name)
        return f

    monkeypatch.setattr(tempfile, "NamedTemporaryFile", _tracking_ntf)

    class _FailingStream(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            raise OSError("stream read boom")

    with pytest.raises(OSError, match="stream read boom"):
        with adapters._source_path(_FailingStream(b"abc"), DocumentSourceInfo(extension=".pdf")):
            pass

    assert len(created_names) == 1
    assert not Path(created_names[0]).exists()
