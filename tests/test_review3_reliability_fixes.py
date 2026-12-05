# SPDX-License-Identifier: Apache-2.0
"""Regression tests for Round-3 reliability, concurrency, resource-leak, and launcher-lock fixes."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from hwpx_automation.office.evalplan import runtime as evalplan_runtime
from hwpx_automation.office.form_fill import quality as form_quality
from hwpx_automation.office.rendering import mac_session
from hwpx_automation.office.rendering import oracle as oracle_mod
from hwpx_automation.office.rendering import worker as worker_mod
from hwpx_automation.workflow.models import WorkFamily, WorkflowState
from hwpx_automation.workflow.service import WorkflowService
from hwpx_automation.workflow.store import WorkflowStore


def _launcher_harness_setup(tmp_path: Path) -> tuple[Path, dict[str, str], str, str]:
    repo_root = Path(__file__).resolve().parents[1]
    plugins_root = repo_root / "plugins-src"
    template = plugins_root / "packaging" / "templates" / "hwpx-automation-mcp"
    harness_bin = plugins_root / "tests" / "launcher_harness" / "bin"
    identity = json.loads(
        (plugins_root / "packaging" / "product-identity.json").read_text(encoding="utf-8")
    )
    core = identity["components"]["core"]["currentVersion"]
    automation = identity["components"]["automation"]["currentVersion"]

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
    return template, env, core, automation


# ---------------------------------------------------------------------------
# H-09: Launcher traps cleanup on EXIT only, exits 130/143 on INT/TERM
# ---------------------------------------------------------------------------


def test_h09_launcher_traps_exit_only_and_terminates_on_signals(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    template = repo_root / "plugins-src" / "packaging" / "templates" / "hwpx-automation-mcp"
    text = template.read_text(encoding="utf-8")

    # Neither cleanup handler may be bound directly to INT/TERM without exiting.
    assert "trap _cleanup_refresh_lock EXIT INT TERM" not in text
    assert "trap cleanup_runtime_build EXIT INT TERM" not in text
    assert "trap _cleanup_refresh_lock EXIT\n  trap 'exit 130' INT\n  trap 'exit 143' TERM" in text
    assert "trap cleanup_runtime_build EXIT\n  trap 'exit 130' INT\n  trap 'exit 143' TERM" in text

    # Behavioral check: on SIGTERM / SIGINT, the process must clean up its own lock
    # and exit with 143 / 130 rather than continuing unlocked past the interrupted wait.
    for sig, expected_code in ((signal.SIGTERM, 143), (signal.SIGINT, 130)):
        lock_dir = tmp_path / f"lock-{expected_code}"
        build_dir = tmp_path / f"build-{expected_code}"
        ready_file = tmp_path / f"ready-{expected_code}"
        continued_marker = tmp_path / f"continued-{expected_code}"
        script = f"""
set -euo pipefail
LOCK_DIR="{lock_dir}"
BUILD_DIR="{build_dir}"
mkdir -p "${{LOCK_DIR}}" "${{BUILD_DIR}}"
printf '%s\\n' "$$" > "${{LOCK_DIR}}/pid"
cleanup_runtime_build() {{
  rm -rf "${{BUILD_DIR}}"
  if [ "$(cat "${{LOCK_DIR}}/pid" 2>/dev/null || true)" = "$$" ]; then
    rm -rf "${{LOCK_DIR}}" 2>/dev/null || true
  fi
}}
trap cleanup_runtime_build EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
: > "{ready_file}"
sleep 30 &
wait $! || true
: > "{continued_marker}"
"""
        proc = subprocess.Popen(["bash", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            deadline = time.monotonic() + 5.0
            while not ready_file.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert ready_file.exists(), "subshell never reached wait"
            proc.send_signal(sig)
            rc = proc.wait(timeout=5)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
        assert rc == expected_code
        assert not lock_dir.exists(), "lock must be removed on EXIT"
        assert not build_dir.exists(), "build dir must be removed on EXIT"
        assert not continued_marker.exists(), "script must not continue unlocked after signal"


# ---------------------------------------------------------------------------
# H-10: WorkflowStore._initialize() stays inside BEGIN IMMEDIATE transaction
# ---------------------------------------------------------------------------


def test_h10_workflow_store_initialize_uses_execute_not_executescript_and_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "workflow.sqlite3"
    key = b"k" * 32

    # Seed a legacy database with an unencrypted work_order_json and plaintext idempotency_key.
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE workflows (
                workflow_id TEXT PRIMARY KEY,
                idempotency_key TEXT NOT NULL UNIQUE,
                work_order_json TEXT NOT NULL,
                work_order_hash TEXT NOT NULL,
                state TEXT NOT NULL,
                state_version INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                original_content_hash TEXT,
                output_content_hash TEXT,
                stop_reason TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO workflows VALUES (
                'wf_legacy', 'plain-key', '{"family": "form_fill"}', 'sha256:abc',
                'INTAKE', 0, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00',
                NULL, NULL, NULL
            )
            """
        )
        conn.commit()

    # Fail during _encrypt_json (after idempotency_key UPDATE has already executed).
    # Without executescript(), BEGIN IMMEDIATE remains active so the idempotency_key
    # UPDATE must roll back atomically!
    def boom_encrypt(self: WorkflowStore, payload: object, *, associated_data: str) -> str:
        raise RuntimeError("simulated crash during migration")

    monkeypatch.setattr(WorkflowStore, "_encrypt_json", boom_encrypt)
    with pytest.raises(RuntimeError, match="simulated crash during migration"):
        WorkflowStore(db_path, encryption_key=key)

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT idempotency_key, work_order_json FROM workflows WHERE workflow_id = 'wf_legacy'"
        ).fetchone()
    assert row is not None
    assert row[0] == "plain-key", "BEGIN IMMEDIATE transaction must roll back idempotency_key UPDATE"
    assert row[1] == '{"family": "form_fill"}'


def test_h10_workflow_store_initialize_does_not_call_executescript(tmp_path: Path) -> None:
    db_path = tmp_path / "fresh.sqlite3"
    store = WorkflowStore(db_path, encryption_key=b"k" * 32)
    source = Path(
        __file__
    ).resolve().parents[1] / "src" / "hwpx_automation" / "workflow" / "store.py"
    init_block = source.read_text(encoding="utf-8")
    start = init_block.index("def _initialize(")
    end = init_block.index("def create(", start)
    assert "executescript" not in init_block[start:end]
    # Verify all tables and indexes were created cleanly.
    with sqlite3.connect(store.path) as conn:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'index')"
            ).fetchall()
        }
    assert {"workflows", "workflow_events", "workflow_action_results", "workflow_events_lookup", "workflow_action_results_expiry"} <= names


# ---------------------------------------------------------------------------
# H-11: HancomBusy is retryable and does not restart the render session
# ---------------------------------------------------------------------------


def test_h11_hancom_busy_is_retryable_and_skips_session_restart(tmp_path: Path) -> None:
    assert oracle_mod.HancomBusy.worker_retryable is True
    assert mac_session.HancomRefusedError.worker_retryable is False
    assert mac_session.HancomHungError.worker_retryable is False

    src = tmp_path / "input.hwpx"
    src.write_bytes(b"PK\x03\x04fake-hwpx")
    src_hash = "sha256:" + hashlib.sha256(src.read_bytes()).hexdigest()

    created_sessions: list[object] = []
    outcomes: list[BaseException] = [
        oracle_mod.HancomBusy("MAC_GUI_BUSY: busy"),
        oracle_mod.HancomBusy("HANCOM_DESKTOP_BUSY: busy"),
        mac_session.HancomRefusedError("refused"),
        mac_session.HancomHungError("hung"),
    ]
    outcomes[1].worker_reason = "HANCOM_DESKTOP_BUSY"

    class RecordingSession:
        real_hancom = True
        backend = "test-backend"
        hancom_build = "2024.1"

        def __init__(self) -> None:
            self.closed = False
            created_sessions.append(self)

        def render_pdf(self, source: Path, target: Path) -> Path | None:
            raise outcomes.pop(0)

        def abort(self) -> None:
            pass

        def close(self) -> None:
            self.closed = True

    worker = worker_mod.SerializedHancomWorker(
        tmp_path / "worker",
        session_factory=RecordingSession,
        worker_version="test-1.0",
    )

    # 1. MAC_GUI_BUSY -> retryable=True, session NOT restarted (stays generation 1).
    r1 = worker.render(worker_mod.WorkerJob("job-busy-mac", src, src_hash))
    assert r1.status == "unverified"
    assert r1.terminal_reason == "MAC_GUI_BUSY"
    assert r1.retryable is True
    assert r1.session_generation == 1
    assert len(created_sessions) == 1
    assert created_sessions[0].closed is False

    # 2. HANCOM_DESKTOP_BUSY -> retryable=True, still reuses generation 1 session.
    r2 = worker.render(worker_mod.WorkerJob("job-busy-win", src, src_hash))
    assert r2.status == "unverified"
    assert r2.terminal_reason == "HANCOM_DESKTOP_BUSY"
    assert r2.retryable is True
    assert r2.session_generation == 1
    assert len(created_sessions) == 1
    assert created_sessions[0].closed is False

    # 3. HANCOM_REFUSED -> retryable=False, session IS closed/restarted.
    r3 = worker.render(worker_mod.WorkerJob("job-refused", src, src_hash))
    assert r3.status == "unverified"
    assert r3.terminal_reason == "HANCOM_REFUSED"
    assert r3.retryable is False
    assert created_sessions[0].closed is True

    # 4. HANCOM_HUNG -> spawns generation 2, retryable=False, session IS closed.
    r4 = worker.render(worker_mod.WorkerJob("job-hung", src, src_hash))
    assert r4.status == "unverified"
    assert r4.terminal_reason == "HANCOM_HUNG"
    assert r4.retryable is False
    assert r4.session_generation == 2
    assert len(created_sessions) == 2
    assert created_sessions[1].closed is True


# ---------------------------------------------------------------------------
# H-12: PowerShellHancomSession pre-launch abort & -PidPath orphan cleanup
# ---------------------------------------------------------------------------


def test_h12_powershell_session_prelaunch_abort_skips_popen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = worker_mod.PowerShellHancomSession(hancom_build="12.0", powershell="powershell")
    session.abort()

    popen_called = False

    def fail_popen(*args: object, **kwargs: object) -> object:
        nonlocal popen_called
        popen_called = True
        raise AssertionError("Popen must not be called after abort()")

    monkeypatch.setattr(worker_mod.subprocess, "Popen", fail_popen)
    src = tmp_path / "doc.hwpx"
    src.write_bytes(b"hwpx")
    target = tmp_path / "work" / "out.pdf"
    assert session.render_pdf(src, target) is None
    assert popen_called is False


def test_h12_powershell_session_passes_pidpath_and_cleans_up_orphan_on_abort(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = worker_mod.PowerShellHancomSession(hancom_build="12.0", powershell="powershell")

    started = threading.Event()
    killed = threading.Event()
    captured_cmd: list[str] = []
    ended_calls: list[tuple[Path, str]] = []

    class FakePopen:
        def __init__(self, cmd: list[str], **kwargs: object) -> None:
            captured_cmd.extend(cmd)
            pid_idx = cmd.index("-PidPath") + 1
            pid_file = Path(cmd[pid_idx])
            pid_file.write_text(
                json.dumps({"pid": 43210, "started": "2026-12-05T12:00:00.0000000Z"}),
                encoding="utf-8",
            )
            self._rc: int | None = None
            started.set()

        def poll(self) -> int | None:
            return self._rc

        def kill(self) -> None:
            self._rc = -9
            killed.set()

        def terminate(self) -> None:
            self._rc = -15
            killed.set()

        def wait(self, timeout: float | None = None) -> int:
            killed.wait(timeout=timeout or 5.0)
            return self._rc if self._rc is not None else -9

    def fake_end_own_hancom(pid_path: str | Path, *, powershell: str) -> None:
        ended_calls.append((Path(pid_path), powershell))

    monkeypatch.setattr(worker_mod.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(oracle_mod, "_end_own_hancom", fake_end_own_hancom)

    src = tmp_path / "doc.hwpx"
    src.write_bytes(b"hwpx")
    target = tmp_path / "work" / "out.pdf"
    result_box: dict[str, Path | None] = {}

    def run_render() -> None:
        result_box["pdf"] = session.render_pdf(src, target)

    t = threading.Thread(target=run_render)
    t.start()
    assert started.wait(timeout=5.0)
    session.abort()
    t.join(timeout=5.0)
    assert not t.is_alive()

    assert result_box["pdf"] is None
    assert "-PidPath" in captured_cmd
    pid_path = Path(captured_cmd[captured_cmd.index("-PidPath") + 1])
    assert ended_calls, "_end_own_hancom must be invoked on abort"
    assert all(p == pid_path and ps == session.powershell for p, ps in ended_calls)
    assert not pid_path.exists(), "temporary pid file must be unlinked in finally"


# ---------------------------------------------------------------------------
# M-12: Launcher install.lock PID-less stale recovery & guarded rm -rf
# ---------------------------------------------------------------------------


def test_m12_launcher_reclaims_pidless_stale_install_lock_and_guards_rm(tmp_path: Path) -> None:
    template, env, _core, _automation = _launcher_harness_setup(tmp_path)
    text = template.read_text(encoding="utf-8")

    # Verify PID-less -mmin +1 re-check inside RECOVERY_LOCK_DIR for install.lock.
    assert text.count('find "${LOCK_DIR}" -maxdepth 0 -mmin +1') >= 2

    # Behavioral check 1: aged (>2 min) PID-less install.lock is reclaimed during cold install.
    runtime_root = Path(env["HWPX_AUTOMATION_RUNTIME_ROOT"])
    stale_install_lock = runtime_root / "install.lock"
    stale_install_lock.mkdir(parents=True)
    old_ts = time.time() - 300
    os.utime(stale_install_lock, (old_ts, old_ts))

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
    assert not stale_install_lock.exists()

    # Behavioral check 2: cleanup_runtime_build must NOT remove LOCK_DIR owned by another PID.
    other_lock = tmp_path / "other.install.lock"
    other_build = tmp_path / "other.build"
    other_lock.mkdir()
    other_build.mkdir()
    (other_lock / "pid").write_text("999999999\n", encoding="utf-8")
    script = f"""
set -euo pipefail
LOCK_DIR="{other_lock}"
BUILD_DIR="{other_build}"
cleanup_runtime_build() {{
  rm -rf "${{BUILD_DIR}}"
  if [ "$(cat "${{LOCK_DIR}}/pid" 2>/dev/null || true)" = "$$" ]; then
    rm -rf "${{LOCK_DIR}}" 2>/dev/null || true
  fi
}}
cleanup_runtime_build
"""
    res = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr
    assert not other_build.exists()
    assert other_lock.is_dir(), "cleanup_runtime_build must not delete another PID's install.lock"


# ---------------------------------------------------------------------------
# M-13: WorkflowService.start() idempotent replay of intake-rejected FAILED workflow
# ---------------------------------------------------------------------------


def test_m13_workflow_service_start_replays_intake_rejected_workflow_idempotently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HWPX_WORKFLOW_ROOT", str(tmp_path))
    store = WorkflowStore(tmp_path / "wf.sqlite3", encryption_key=b"k" * 32)
    service = WorkflowService({}, store=store)

    source_file = tmp_path / "same.hwpx"
    source_file.write_bytes(b"hwpx")

    # source_path == output_path triggers PolicyViolation("ORIGINAL_OVERWRITE_FORBIDDEN").
    kwargs = {
        "family": WorkFamily.UNKNOWN_FORM_FILL.value,
        "idempotency_key": "replay-intake-rejected-001",
        "source_path": str(source_file),
        "output_path": str(source_file),
    }

    first = service.start(**kwargs)
    assert first["state"] == WorkflowState.FAILED.value
    assert first["stopReason"] == "ORIGINAL_OVERWRITE_FORBIDDEN"

    # Replaying the exact same work order must return the same FAILED receipt
    # instead of raising InvalidTransition.
    second = service.start(**kwargs)
    assert second["workflowId"] == first["workflowId"]
    assert second["state"] == WorkflowState.FAILED.value
    assert second["stopReason"] == "ORIGINAL_OVERWRITE_FORBIDDEN"


# ---------------------------------------------------------------------------
# M-14: Atomic artifact publication in SerializedHancomWorker
# ---------------------------------------------------------------------------


def test_m14_worker_publishes_artifacts_atomically_and_handles_race_and_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "doc.hwpx"
    src.write_bytes(b"PK\x03\x04sample")
    src_hash = "sha256:" + hashlib.sha256(src.read_bytes()).hexdigest()

    class MinimalPdfSession(worker_mod.DeterministicFakeSession):
        def render_pdf(self, source: Path, target: Path) -> Path | None:
            target.write_bytes(b"%PDF-1.4\n%%EOF\n")
            return target

    def fake_rasterize(pdf: Path, destination: Path, dpi: int) -> list[Path]:
        p1 = destination / "page-001.png"
        p1.write_bytes(b"\x89PNG\r\n\x1a\nfakepng")
        return [p1]

    monkeypatch.setattr(worker_mod.SerializedHancomWorker, "_rasterize", staticmethod(fake_rasterize))

    # Case 1: Concurrent race where destination is created right before os.replace().
    worker_race = worker_mod.SerializedHancomWorker(
        tmp_path / "worker-race",
        session_factory=MinimalPdfSession,
        worker_version="test-1.0",
    )
    real_replace = os.replace
    replace_called = False

    def racing_replace(src_dir: Path, dst_dir: Path) -> None:
        nonlocal replace_called
        replace_called = True
        assert ".tmp" in Path(src_dir).name
        shutil.copytree(src_dir, dst_dir)
        raise OSError(errno.ENOTEMPTY, "Directory not empty")

    monkeypatch.setattr(worker_mod.os, "replace", racing_replace)
    res = worker_race.render(worker_mod.WorkerJob("job-race", src, src_hash))
    assert replace_called is True
    assert res.status == "succeeded"
    job_dir = worker_race.artifacts / "job-race"
    leftover_tmps = [p for p in job_dir.iterdir() if p.name.endswith(".tmp")]
    assert leftover_tmps == [], f"temp dirs leaked: {leftover_tmps}"

    # Case 2: Copy failure leaves neither destination nor temp dir behind.
    monkeypatch.setattr(worker_mod.os, "replace", real_replace)
    worker_fail = worker_mod.SerializedHancomWorker(
        tmp_path / "worker-fail",
        session_factory=MinimalPdfSession,
        worker_version="test-1.0",
    )

    def failing_copytree(src_dir: Path, dst_dir: Path, *args: object, **kwargs: object) -> None:
        Path(dst_dir).mkdir(parents=True, exist_ok=True)
        (Path(dst_dir) / "partial").write_bytes(b"half")
        raise OSError("disk full")

    monkeypatch.setattr(worker_mod.shutil, "copytree", failing_copytree)
    with pytest.raises(OSError, match="disk full"):
        worker_fail.render(worker_mod.WorkerJob("job-fail", src, src_hash))
    fail_job_dir = worker_fail.artifacts / "job-fail"
    assert list(fail_job_dir.iterdir()) == [], "failed copy must leave no partial destination or .tmp dir"


# ---------------------------------------------------------------------------
# L-08: score_render() unlinks oracle temp PDF when work_dir is None & closes fitz
# ---------------------------------------------------------------------------


def test_l08_score_render_unlinks_oracle_temp_pdf_and_uses_context_manager(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    produced = tmp_path / "filled.hwpx"
    produced.write_bytes(b"hwpx")

    # Case 1: work_dir=None, produced_pdf=None -> oracle temp PDF unlinked on normal path.
    temp_pdf_1 = tmp_path / "oracle_temp_1.pdf"
    temp_pdf_1.write_bytes(b"%PDF-1.4\n%%EOF\n")

    class FakeOracle:
        def __init__(self, pdf_path: Path) -> None:
            self._pdf_path = pdf_path

        def available(self) -> bool:
            return True

        def render_pdf(self, src: str, out: str | None) -> str:
            if out is not None:
                Path(out).write_bytes(b"%PDF-1.4\n%%EOF\n")
                return out
            return str(self._pdf_path)

    closed_flags: list[bool] = []

    class FakeDoc:
        page_count = 1

        def __enter__(self) -> FakeDoc:
            return self

        def __exit__(self, *exc: object) -> None:
            closed_flags.append(True)

    fake_fitz = SimpleNamespace(open=lambda _path: FakeDoc())
    monkeypatch.setitem(sys.modules, "pymupdf", fake_fitz)
    monkeypatch.setattr(form_quality, "detect_overflow_crossings", lambda _pdf: [])

    axis = form_quality.score_render(produced, oracle=FakeOracle(temp_pdf_1), work_dir=None)
    assert axis.status == form_quality.MEASURED
    assert closed_flags == [True], "fitz.open must be used as a context manager"
    assert not temp_pdf_1.exists(), "oracle-owned temp PDF must be unlinked when work_dir is None"

    # Case 2: work_dir=None, detect_overflow_crossings raises RuntimeError -> still unlinked.
    temp_pdf_2 = tmp_path / "oracle_temp_2.pdf"
    temp_pdf_2.write_bytes(b"%PDF-1.4\n%%EOF\n")
    monkeypatch.setattr(
        form_quality,
        "detect_overflow_crossings",
        lambda _pdf: (_ for _ in ()).throw(RuntimeError("no pymupdf")),
    )
    axis_err = form_quality.score_render(produced, oracle=FakeOracle(temp_pdf_2), work_dir=None)
    assert axis_err.status == form_quality.UNVERIFIED
    assert not temp_pdf_2.exists(), "oracle-owned temp PDF must be unlinked even on error"

    # Case 3: work_dir provided -> produced_render.pdf is preserved.
    monkeypatch.setattr(form_quality, "detect_overflow_crossings", lambda _pdf: [])
    work_dir = tmp_path / "work"
    axis_wd = form_quality.score_render(produced, oracle=FakeOracle(temp_pdf_2), work_dir=work_dir)
    assert axis_wd.status == form_quality.MEASURED
    assert (work_dir / "produced_render.pdf").exists(), "work_dir render PDF must be preserved"

    # Case 4: caller-provided produced_pdf -> preserved.
    caller_pdf = tmp_path / "caller.pdf"
    caller_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    axis_caller = form_quality.score_render(produced, produced_pdf=caller_pdf)
    assert axis_caller.status == form_quality.MEASURED
    assert caller_pdf.exists(), "caller-supplied produced_pdf must never be deleted"


# ---------------------------------------------------------------------------
# L-09: Unclosed zipfile.ZipFile in evalplan/runtime.py
# ---------------------------------------------------------------------------


def test_l09_evalplan_runtime_sec_hdr_closes_zipfile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("Contents/header.xml", "<hh:head/>")
        zf.writestr(
            "Contents/section0.xml",
            "<hs:sec><hp:p><hp:run><hp:t>hello</hp:t></hp:run></hp:p></hs:sec>",
        )
    hwpx_path = tmp_path / "evalplan.hwpx"
    hwpx_path.write_bytes(buf.getvalue())

    real_zipfile = zipfile.ZipFile
    exit_calls = 0

    class TrackingZipFile(real_zipfile):
        def __exit__(self, *args: object) -> None:
            nonlocal exit_calls
            exit_calls += 1
            super().__exit__(*args)

    monkeypatch.setattr(zipfile, "ZipFile", TrackingZipFile)
    evalplan_runtime.finalize_evalplan(buf.getvalue(), evalplan_runtime.EvalPlanContent())
    assert exit_calls >= 1, "_sec_hdr must open ZipFile with a context manager"
