# SPDX-License-Identifier: Apache-2.0
"""What the render worker owns is released by its owner, on every way out, tried as classes.

* The shared Hancom desktop: one lock per user, met by every process of that user whatever its ``TMPDIR``.
* A retryable failure is tried again later, later each time -- never at once against the same busy desktop.
* Every byte a job stores (its source, each artifact, the worker's copy) is released when its retention ends:
  inputs at ``inputDeleteBy``, outputs at ``outputDeleteBy``, never while another kept job names the blob.
* The watchdog: every way out of waiting on a render -- cancelled, timed out, or a cancellation check that
  fails -- ends the render or keeps it as poison; no render runs on unsupervised beside the next one.
* Windows: every Hancom COM run records its own Hancom, and a run that times out ends that one.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import os
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from hwpx_automation.office.rendering import worker as W
from hwpx_automation.workflow.render_queue import DurableRenderQueue, RenderQueueError, sign_submission
from hwpx_automation.workflow.render_security import RenderSecurityPolicy
from hwpx_automation.workflow.rendering import RenderJobV2, RenderStatus

ROOT = Path(__file__).resolve().parents[1]
SECRET = b"s" * 32

_spec = importlib.util.spec_from_file_location("lifetimes_render_worker", ROOT / "scripts" / "hancom_render_worker.py")
assert _spec and _spec.loader
worker_script = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = worker_script
_spec.loader.exec_module(worker_script)


def _hwpx(text: str = "x") -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("mimetype", "application/hwp+zip")
        archive.writestr("Contents/section0.xml", f"<section>{text}</section>")
    return stream.getvalue()


def _queue(root: Path, *, inputs: int = 3_600, outputs: int = 86_400) -> DurableRenderQueue:
    policy = RenderSecurityPolicy(
        sandbox_root=root / "q" / "sandboxes", input_retention_seconds=inputs, output_retention_seconds=outputs
    )
    return DurableRenderQueue(root / "q", secret=SECRET, policy=policy)


def _submit(queue: DurableRenderQueue, suffix: str, data: bytes) -> RenderJobV2:
    job = RenderJobV2(
        job_id=f"job-{suffix}", workflow_id="wf-00001", idempotency_key=f"key-{suffix}",
        source_content_hash="sha256:" + hashlib.sha256(data).hexdigest(), source_size_bytes=len(data),
        submitted_at=datetime.now(timezone.utc),
    )
    queue.submit(job, data, signature=sign_submission(SECRET, job), principal_id="p")
    return job


# --------------------------------------------------------------------------- #
# The desktop lock is one per user
# --------------------------------------------------------------------------- #

_HOLD = (
    "import sys, time\n"
    "from hwpx_automation.office.rendering.oracle import HancomBusy, hancom_desktop_lock\n"
    "try:\n"
    "    with hancom_desktop_lock(wait=0):\n"
    "        print('held', flush=True); time.sleep(float(sys.argv[1]))\n"
    "except HancomBusy:\n"
    "    print('busy', flush=True)\n"
)


@pytest.mark.skipif(sys.platform != "darwin", reason="the Hancom desktop is a macOS or Windows one")
def test_processes_with_different_temporary_folders_meet_on_one_desktop_lock(tmp_path: Path) -> None:
    def start(folder: str, seconds: float) -> subprocess.Popen[str]:
        (tmp_path / folder).mkdir()
        env = {**os.environ, "TMPDIR": str(tmp_path / folder)}
        return subprocess.Popen([sys.executable, "-c", _HOLD, str(seconds)], env=env, text=True, stdout=subprocess.PIPE)

    first = start("a", 4)
    assert first.stdout is not None and first.stdout.readline().strip() == "held"
    second = start("b", 0)
    assert second.communicate(timeout=60)[0].strip() == "busy"
    first.communicate(timeout=60)


# --------------------------------------------------------------------------- #
# A retryable failure waits, longer each time
# --------------------------------------------------------------------------- #

RETRYABLE = ("WORKER_BUSY", "MAC_GUI_BUSY", "HANCOM_DESKTOP_BUSY", "COM_WATCHDOG_TIMEOUT",
             "HANCOM_RENDER_FAILED", "PAGE_RASTERIZE_FAILED", "CANCEL_CHECK_FAILED")


@pytest.mark.parametrize("reason", RETRYABLE)
def test_a_retryable_failure_is_tried_again_later_each_time(reason: str, tmp_path: Path) -> None:
    queue = _queue(tmp_path)
    job = _submit(queue, "r0001", _hwpx())
    now = datetime.now(timezone.utc)
    waited: list[float] = []
    for attempt in range(1, queue.max_attempts + 1):
        lease = queue.claim("w1", now=now)
        assert lease is not None and lease.attempt == attempt
        receipt = queue.fail(lease, reason=reason, retryable=True, now=now)
        if attempt == queue.max_attempts:
            assert receipt.status == RenderStatus.FAILED
            break
        assert receipt.status == RenderStatus.QUEUED
        assert queue.claim("w1", now=now) is None  # not at once
        wait = 0.0
        while queue.claim("w1", now=now + timedelta(seconds=wait + 0.5)) is None:
            wait += 0.5
            assert wait < 3_600
        # claim above took the lease; give it back without spending an attempt on the probe
        _release(queue, job)
        waited.append(wait + 0.5)
        now += timedelta(seconds=wait + 0.5)
    assert len(waited) == queue.max_attempts - 1
    assert all(waited[i + 1] >= 2 * waited[i] * 0.9 for i in range(len(waited) - 1)), waited


def _release(queue: DurableRenderQueue, job: RenderJobV2) -> None:
    with sqlite3.connect(queue.db_path) as con:
        con.execute(
            "UPDATE render_jobs SET state='queued',attempt=attempt-1,worker_id=NULL,lease_expires_at=NULL WHERE job_id=?",
            (job.job_id,),
        )


def test_a_busy_desktop_no_longer_fails_a_job_within_a_moment(tmp_path: Path) -> None:
    class Busy(W.DeterministicFakeSession):
        def render_pdf(self, source: Path, target: Path) -> Any:
            from hwpx_automation.office.rendering.oracle import _busy

            raise _busy(0)

    queue = _queue(tmp_path)
    job = _submit(queue, "b0001", _hwpx())
    worker = W.SerializedHancomWorker(tmp_path / "w", session_factory=Busy, worker_version="t")
    while worker_script.run_queue_once(queue, worker, "w1"):
        pass
    assert queue.get(job.job_id).status == RenderStatus.QUEUED  # waiting for its next attempt


# --------------------------------------------------------------------------- #
# Retention releases every byte a job stored
# --------------------------------------------------------------------------- #


class _Real(W.DeterministicFakeSession):
    real_hancom = True
    hancom_build = "13.0 (test)"


def _raster(pdf: Path, dest: Path, dpi: int) -> list[Path]:
    page = dest / "page-0001.png"
    page.write_bytes(b"\x89PNG page of " + pdf.read_bytes()[:16])
    return [page]


def _rendered(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, queue: DurableRenderQueue, suffix: str, data: bytes) -> RenderJobV2:
    monkeypatch.setattr(W.SerializedHancomWorker, "_rasterize", staticmethod(_raster))
    job = _submit(queue, suffix, data)
    worker = W.SerializedHancomWorker(tmp_path / "w", session_factory=_Real, worker_version="t")
    assert worker_script.run_queue_once(queue, worker, "w1")
    assert queue.get(job.job_id).status == RenderStatus.SUCCEEDED
    return job


def _blobs(queue: DurableRenderQueue) -> set[str]:
    return {"sha256:" + p.name for p in queue.content.blobs.rglob("*") if p.is_file()}


def _bytes_of(queue: DurableRenderQueue, job: RenderJobV2) -> tuple[str, set[str]]:
    return job.source_content_hash, {item.content_hash for item in queue.get(job.job_id).artifacts}


def test_the_worker_keeps_no_copy_of_what_it_handed_to_the_queue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    queue = _queue(tmp_path)
    _rendered(tmp_path, monkeypatch, queue, "c0001", _hwpx())
    assert [p for p in (tmp_path / "w" / "artifacts").rglob("*") if p.is_file()] == []


def test_inputs_and_outputs_go_at_their_own_deadlines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    queue = _queue(tmp_path, inputs=60, outputs=600)
    job = _rendered(tmp_path, monkeypatch, queue, "d0001", _hwpx())
    source, outputs = _bytes_of(queue, job)
    assert outputs and {source, *outputs} <= _blobs(queue)
    now = datetime.now(timezone.utc)
    assert queue.purge(now=now + timedelta(seconds=120)) == 0
    assert source not in _blobs(queue) and outputs <= _blobs(queue)
    assert queue.purge(now=now + timedelta(seconds=1_200)) == 1
    assert _blobs(queue) == set()


def test_a_blob_another_kept_job_names_stays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    queue = _queue(tmp_path, inputs=60, outputs=60)
    data = _hwpx()
    old = _rendered(tmp_path, monkeypatch, queue, "e0001", data)
    later = datetime.now(timezone.utc) + timedelta(seconds=120)
    young = _submit(queue, "e0002", data)  # same bytes, still queued
    assert queue.purge(now=later) == 1
    assert young.source_content_hash in _blobs(queue)
    assert _bytes_of(queue, young)[0] == old.source_content_hash


def test_an_expired_artifact_answers_with_its_own_code(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    queue = _queue(tmp_path, inputs=60, outputs=60)
    job = _rendered(tmp_path, monkeypatch, queue, "f0001", _hwpx())
    _source, outputs = _bytes_of(queue, job)
    with sqlite3.connect(queue.db_path) as con:  # keep the row past the output deadline
        con.execute("UPDATE render_jobs SET terminal_at=? WHERE job_id=?", ("9999-01-01T00:00:00+00:00", job.job_id))
    for content_hash in outputs:
        queue.content.remove(content_hash)
        with pytest.raises(RenderQueueError) as caught:
            queue.content.read(content_hash)
        assert caught.value.code == "ARTIFACT_EXPIRED"


def test_a_daemon_purges_on_a_timer() -> None:
    calls: list[int] = []
    queue = type("Q", (), {"purge": lambda self: calls.append(1)})()
    last = worker_script.purge_if_due(queue, None, now=1_000.0)
    assert calls == [1]
    assert worker_script.purge_if_due(queue, last, now=1_000.0 + worker_script.PURGE_INTERVAL_SECONDS / 2) == last
    worker_script.purge_if_due(queue, last, now=1_000.0 + worker_script.PURGE_INTERVAL_SECONDS)
    assert calls == [1, 1]


# --------------------------------------------------------------------------- #
# The watchdog: no way out of the wait leaves a render unsupervised
# --------------------------------------------------------------------------- #


class _Slow(W.DeterministicFakeSession):
    """Renders for a while; an abort ends the render unless the session is stubborn."""

    stubborn = False

    def __init__(self) -> None:
        super().__init__()
        self.stop = threading.Event()

    def render_pdf(self, source: Path, target: Path) -> Any:
        if not self.stop.wait(1.5 if self.stubborn else 30):
            return super().render_pdf(source, target)
        return None

    def abort(self) -> None:
        super().abort()
        if not self.stubborn:
            self.stop.set()


FAILURES = (sqlite3.OperationalError("database is locked"), RuntimeError("lease unreadable"),
            RenderQueueError("QUEUE_UNAVAILABLE", "queue down"))


def _checker(fail_at: int, error: BaseException | None) -> Any:
    calls = {"n": 0}

    def cancelled() -> bool:
        calls["n"] += 1
        if calls["n"] >= fail_at:
            if error is None:
                return True
            raise error
        return False

    return cancelled


def _job(tmp_path: Path, name: str) -> W.WorkerJob:
    source = tmp_path / f"{name}.hwpx"
    source.write_bytes(_hwpx(name))
    return W.WorkerJob(name, source, "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest())


def _render_threads() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith("hancom-") and t.is_alive()]


@pytest.mark.parametrize("error", [None, *FAILURES], ids=lambda e: type(e).__name__)
@pytest.mark.parametrize("fail_at", [1, 3], ids=["before-render", "while-rendering"])
def test_every_way_out_of_the_wait_ends_the_render(fail_at: int, error: BaseException | None, tmp_path: Path) -> None:
    sessions: list[_Slow] = []

    def factory() -> _Slow:
        sessions.append(_Slow())
        return sessions[-1]

    worker = W.SerializedHancomWorker(tmp_path / "w", session_factory=factory, worker_version="t", abort_grace_seconds=2)
    result = worker.render(_job(tmp_path, "job-w0001"), cancelled=_checker(fail_at, error))
    expected = "CLIENT_CANCELLED" if error is None else "CANCEL_CHECK_FAILED"
    assert result.terminal_reason == expected and result.render_checked is False
    assert result.retryable is (error is not None)
    if fail_at > 1:
        assert sessions and sessions[0].aborted
    assert _render_threads() == []
    assert list(worker.sandboxes.iterdir()) == []


@pytest.mark.parametrize("error", FAILURES, ids=lambda e: type(e).__name__)
def test_a_render_that_outlives_its_abort_is_poison_until_it_ends(error: BaseException, tmp_path: Path) -> None:
    class Stubborn(_Slow):
        stubborn = True

    worker = W.SerializedHancomWorker(tmp_path / "w", session_factory=Stubborn, worker_version="t", abort_grace_seconds=0.1)
    first = worker.render(_job(tmp_path, "job-p0001"), cancelled=_checker(3, error))
    assert first.terminal_reason == "CANCEL_CHECK_FAILED"
    assert worker._poisoned_thread is not None and worker._poisoned_thread.is_alive()
    assert list(worker.sandboxes.iterdir())  # the running render keeps its sandbox
    second = worker.render(_job(tmp_path, "job-p0002"))
    assert second.terminal_reason == "POISONED_SESSION_STILL_RUNNING"
    worker._poisoned_thread.join(5)
    deadline = time.monotonic() + 5
    while _render_threads() and time.monotonic() < deadline:
        time.sleep(0.05)
    third = worker.render(_job(tmp_path, "job-p0003"), cancelled=lambda: True)
    assert third.terminal_reason == "CLIENT_CANCELLED"
    assert list(worker.sandboxes.iterdir()) == []


# --------------------------------------------------------------------------- #
# Windows: every COM run ends its own Hancom when it times out
# --------------------------------------------------------------------------- #


def _com_runs(tmp_path: Path) -> dict[str, Any]:
    from hwpx_automation.office.rendering.oracle import WindowsComOracle

    source = tmp_path / "in" / "doc.hwpx"
    source.parent.mkdir(exist_ok=True)
    source.write_bytes(b"PK synthetic")
    oracle = WindowsComOracle(timeout=30)
    return {
        "render_pdf": lambda: oracle.render_pdf(str(source), str(tmp_path / "o.pdf")),
        "refresh_document": lambda: oracle.refresh_document(str(source)),
        "render_many": lambda: oracle.render_many([(str(source), str(tmp_path / "m.pdf"))]),
        "open_check_many": lambda: oracle.open_check_many([str(source)]),
    }


@pytest.mark.parametrize("entry", ["render_pdf", "refresh_document", "render_many", "open_check_many"])
def test_every_com_run_that_times_out_ends_the_hancom_it_recorded(
    entry: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hwpx_automation.office.rendering import oracle

    monkeypatch.setattr(oracle.WindowsComOracle, "available", lambda self: True)
    monkeypatch.setattr(oracle, "_gui_lock_path", lambda: tmp_path / "gui.lock")
    recorded: list[str] = []
    ended: list[str] = []

    def run(cmd: list[str], **kwargs: Any) -> Any:
        assert "-PidPath" in cmd, cmd
        recorded.append(cmd[cmd.index("-PidPath") + 1])
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 0))

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(oracle, "_end_own_hancom", lambda pid_path, *, powershell: ended.append(str(pid_path)))
    _com_runs(tmp_path)[entry]()
    assert recorded and ended == recorded


def test_every_com_script_records_the_hancom_it_creates() -> None:
    """Each PowerShell script that creates a Hancom takes -PidPath and records it with the one function."""

    folder = ROOT / "src" / "hwpx_automation" / "office" / "rendering"
    scripts = {p.name: p.read_text(encoding="utf-8") for p in folder.glob("*.ps1")}
    creators = {name: text for name, text in scripts.items() if '"HWPFrame.HwpObject"' in text}
    assert creators
    bodies = set()
    for name, text in creators.items():
        assert "[string] $PidPath" in text and "Write-OwnHancom -Before $before -Path $PidPath" in text, name
        start = text.index("function Write-OwnHancom {")
        bodies.add(text[start:text.index("\n}\n", start)])
    assert len(bodies) == 1  # one definition, copied byte for byte
