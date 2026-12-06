# SPDX-License-Identifier: Apache-2.0
"""Serialized, supervised real-Hancom render worker primitives."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import shutil
import subprocess
import tempfile
import threading
import uuid
from dataclasses import asdict, dataclass, field
from importlib import resources
from pathlib import Path
from typing import Callable, Protocol

from hwpx_automation.configuration import windows_powershell


WORKER_SCHEMA_VERSION = "hwpx.hancom-worker.v1"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


@dataclass(frozen=True)
class WorkerJob:
    job_id: str
    input_path: Path
    input_content_hash: str
    dpi: int = 144


@dataclass(frozen=True)
class WorkerArtifact:
    kind: str
    content_hash: str
    size_bytes: int
    relative_path: str
    page_number: int | None = None


@dataclass(frozen=True)
class WorkerResult:
    schema_version: str
    job_id: str
    status: str
    real_hancom: bool
    render_checked: bool
    worker_version: str
    hancom_build: str | None
    session_generation: int
    retryable: bool
    terminal_reason: str
    artifacts: tuple[WorkerArtifact, ...] = field(default_factory=tuple)
    page_count: int = 0
    backend: str | None = None
    input_content_hash: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)


class RenderSession(Protocol):
    real_hancom: bool
    hancom_build: str | None

    def render_pdf(self, source: Path, target: Path) -> Path | None: ...
    def abort(self) -> None: ...
    def close(self) -> None: ...


class PowerShellHancomSession:
    """One-at-a-time Windows COM adapter with a killable PowerShell boundary."""

    real_hancom = True
    backend = "windows-com-worker"

    def __init__(self, *, hancom_build: str, powershell: str = "powershell") -> None:
        if not hancom_build:
            raise ValueError("hancom_build is required for real-Hancom provenance")
        self.hancom_build = hancom_build
        self.powershell = windows_powershell(powershell)
        self._process: subprocess.Popen[bytes] | None = None
        self._pid_path: Path | None = None
        self._guard = threading.Lock()
        self._cancelled = threading.Event()

    def render_pdf(self, source: Path, target: Path) -> Path | None:
        target.parent.mkdir(parents=True, exist_ok=True)
        work = target.parent
        jobs = work / "jobs.json"
        result = work / "result.json"
        jobs.write_text(json.dumps([{"src": str(source.resolve()), "pdf": str(target.resolve())}]), encoding="utf-8")
        pid_fd, pid_name = tempfile.mkstemp(prefix="hancom-pid-", suffix=".json", dir=work)
        os.close(pid_fd)
        pid_path = Path(pid_name)
        pid_path.unlink(missing_ok=True)
        script = resources.files("hwpx_automation.office.rendering").joinpath(
            "_render_hwpx.ps1"
        )
        try:
            with resources.as_file(script) as ps1:
                command = [
                    self.powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                    "-File", str(ps1), "-Jobs", str(jobs), "-ResultPath", str(result),
                    "-PidPath", str(pid_path),
                ]
                from .oracle import _end_own_hancom, hancom_desktop_lock

                # A COM client can attach to the automation Hancom another one
                # started, and the backend ends with Quit(): hold the per-user
                # desktop lock the CLI and the COM oracle hold, as the Mac session
                # does. Busy now is HANCOM_DESKTOP_BUSY, not a wait.
                with hancom_desktop_lock(wait=0):
                    with self._guard:
                        if self._cancelled.is_set():
                            return None
                        self._pid_path = pid_path
                        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        self._process = process
                    return_code: int | None = None
                    try:
                        return_code = process.wait()
                    finally:
                        if self._cancelled.is_set() or return_code != 0:
                            _end_own_hancom(pid_path, powershell=self.powershell)
                        with self._guard:
                            self._process = None
                            if self._pid_path == pid_path:
                                self._pid_path = None
            if self._cancelled.is_set() or return_code != 0 or not target.is_file():
                return None
            return target
        finally:
            pid_path.unlink(missing_ok=True)

    def abort(self) -> None:
        self._cancelled.set()
        with self._guard:
            process = self._process
            pid_path = self._pid_path
        if process and process.poll() is None:
            process.kill()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()
        if pid_path is not None:
            from .oracle import _end_own_hancom

            _end_own_hancom(pid_path, powershell=self.powershell)

    def close(self) -> None:
        self.abort()


class DeterministicFakeSession:
    """Contract-faithful CI renderer that can never claim real Hancom."""

    real_hancom = False
    backend = "fake-worker"
    hancom_build = None

    def __init__(self) -> None:
        self.aborted = False

    def render_pdf(self, source: Path, target: Path) -> Path | None:
        target.write_bytes(b"%PDF-FAKE\n" + source.read_bytes()[:64])
        return target

    def abort(self) -> None:
        self.aborted = True

    def close(self) -> None:
        return None


class SerializedHancomWorker:
    """Single-flight worker; a timeout poisons and replaces the render session."""

    def __init__(
        self,
        root: Path,
        *,
        session_factory: Callable[[], RenderSession],
        worker_version: str,
        timeout_seconds: float = 300,
        abort_grace_seconds: float = 10,
    ) -> None:
        self.root = root.resolve()
        self.sandboxes = self.root / "sandboxes"
        self.artifacts = self.root / "artifacts"
        self.sandboxes.mkdir(parents=True, exist_ok=True)
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.session_factory = session_factory
        self.worker_version = worker_version
        self.timeout_seconds = timeout_seconds
        self.abort_grace_seconds = abort_grace_seconds
        self._lock = threading.Lock()
        self._session: RenderSession | None = None
        self._generation = 0
        self._poisoned_thread: threading.Thread | None = None
        self._poisoned_sandbox: Path | None = None

    def _new_session(self) -> RenderSession:
        self._generation += 1
        self._session = self.session_factory()
        return self._session

    def _restart_session(self) -> None:
        if self._session:
            self._session.close()
        self._session = None

    def render(self, job: WorkerJob, *, cancelled: Callable[[], bool] | None = None) -> WorkerResult:
        if not self._lock.acquire(blocking=False):
            return self._failure(job, "WORKER_BUSY", retryable=True)
        try:
            return self._render_locked(job, cancelled=cancelled)
        finally:
            self._lock.release()

    def _render_locked(self, job: WorkerJob, *, cancelled: Callable[[], bool] | None = None) -> WorkerResult:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", job.job_id) or not 36 <= job.dpi <= 600:
            return self._failure(job, "INVALID_JOB", retryable=False)
        if self._poisoned_thread is not None:
            if self._poisoned_thread.is_alive():
                return self._failure(job, "POISONED_SESSION_STILL_RUNNING", retryable=True)
            self._poisoned_thread = None
            self._restart_session()
            if self._poisoned_sandbox is not None:
                shutil.rmtree(self._poisoned_sandbox, ignore_errors=True)
                self._poisoned_sandbox = None
        stop = self._stop_reason(cancelled)
        if stop:
            return self._failure(job, stop, retryable=stop != "CLIENT_CANCELLED")
        actual = sha256_file(job.input_path)
        if actual != job.input_content_hash:
            return self._failure(job, "INPUT_HASH_MISMATCH", retryable=False)
        sandbox = Path(tempfile.mkdtemp(prefix=f"{job.job_id}-", dir=self.sandboxes))
        try:
            source = sandbox / "input.hwpx"
            shutil.copyfile(job.input_path, source)
            if sha256_file(source) != job.input_content_hash:
                return self._failure(job, "INPUT_HASH_MISMATCH", retryable=False)
            pdf = sandbox / "output.pdf"
            session = self._session or self._new_session()
            outcome: dict[str, object] = {}

            def invoke() -> None:
                try:
                    outcome["pdf"] = session.render_pdf(source, pdf)
                except BaseException as exc:  # contained at the worker boundary
                    outcome["error"] = type(exc).__name__
                    # A session may name a more exact reason (e.g. HANCOM_REFUSED).
                    outcome["reason"] = getattr(exc, "worker_reason", None)
                    outcome["retryable"] = bool(getattr(exc, "worker_retryable", False))

            thread = threading.Thread(target=invoke, name=f"hancom-{job.job_id}", daemon=True)
            thread.start()
            deadline = time.monotonic() + self.timeout_seconds
            stop = None
            try:
                while thread.is_alive() and time.monotonic() < deadline:
                    stop = self._stop_reason(cancelled)
                    if stop:
                        break
                    thread.join(min(0.1, max(0, deadline - time.monotonic())))
            finally:
                # Every way out of the wait (cancelled, timed out, interrupted) ends a render that
                # still runs: the session is aborted, and a thread that outlives the grace is kept
                # as poison (with its sandbox) so no next render starts beside it.
                if thread.is_alive():
                    stop = stop or "COM_WATCHDOG_TIMEOUT"
                    session.abort()
                    thread.join(self.abort_grace_seconds)
                    if thread.is_alive():
                        self._poisoned_thread = thread
                        self._poisoned_sandbox = sandbox
                    else:
                        self._restart_session()
            if stop:
                return self._failure(job, stop, retryable=stop != "CLIENT_CANCELLED")
            if "error" in outcome or not outcome.get("pdf") or not pdf.is_file():
                reason = outcome.get("reason")
                if isinstance(reason, str):
                    retryable = bool(outcome.get("retryable", False))
                    if not retryable:
                        self._restart_session()
                    return self._failure(job, reason, retryable=retryable)
                self._restart_session()
                return self._failure(job, "HANCOM_RENDER_FAILED", retryable=True)

            stop = self._stop_reason(cancelled)
            if stop:
                return self._failure(job, stop, retryable=stop != "CLIENT_CANCELLED")
            staged_artifacts = sandbox / "result"
            staged_artifacts.mkdir()
            final_pdf = staged_artifacts / "document.pdf"
            shutil.copyfile(pdf, final_pdf)
            try:
                pages = self._rasterize(final_pdf, staged_artifacts, job.dpi)
                if not pages or any(not page.is_file() or page.stat().st_size == 0 for page in pages):
                    raise ValueError("No complete page artifacts")
            except Exception:
                return self._failure(job, "PAGE_RASTERIZE_FAILED", retryable=True)
            # Immutable attempts: retry failure cannot erase a prior receipt's
            # artifacts. The bundle address includes every page, not just PDF.
            hashes = [sha256_file(path) for path in [final_pdf, *pages]]
            bundle_hash = hashlib.sha256("\n".join(hashes).encode()).hexdigest()
            artifact_key = f"{job.job_id}/{bundle_hash}"
            destination = self.artifacts / artifact_key
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                staging_tmp = destination.parent / f".{bundle_hash}.{uuid.uuid4().hex}.tmp"
                try:
                    shutil.copytree(staged_artifacts, staging_tmp)
                    try:
                        os.replace(staging_tmp, destination)
                    except OSError:
                        if not destination.exists():
                            raise
                finally:
                    shutil.rmtree(staging_tmp, ignore_errors=True)
            artifacts = [
                WorkerArtifact("pdf", sha256_file(final_pdf), final_pdf.stat().st_size, f"{artifact_key}/document.pdf")
            ]
            artifacts.extend(
                WorkerArtifact("page_png", sha256_file(page), page.stat().st_size, f"{artifact_key}/{page.name}", index)
                for index, page in enumerate(pages, 1)
            )
            real = bool(session.real_hancom and session.hancom_build)
            return WorkerResult(
                WORKER_SCHEMA_VERSION, job.job_id, "succeeded", real, real,
                self.worker_version, session.hancom_build, self._generation, False,
                "SUCCEEDED" if real else "FAKE_RENDER_ONLY", tuple(artifacts), len(pages), getattr(session, "backend", None), job.input_content_hash,
            )
        finally:
            if sandbox != self._poisoned_sandbox:
                shutil.rmtree(sandbox, ignore_errors=True)

    @staticmethod
    def _stop_reason(cancelled: Callable[[], bool] | None) -> str | None:
        """Why the render must stop now, if it must: the client cancelled, or that cannot be known.

        A cancellation check that fails (the queue's database is locked, its lease cannot be read) stops
        the render as a cancellation would; an exception out of the wait used to leave the render running
        unsupervised beside the next one."""

        if cancelled is None:
            return None
        try:
            return "CLIENT_CANCELLED" if cancelled() else None
        except Exception:  # noqa: BLE001 - an unknown cancellation state stops the render
            return "CANCEL_CHECK_FAILED"

    @staticmethod
    def _rasterize(pdf: Path, destination: Path, dpi: int) -> list[Path]:
        try:
            import pymupdf as fitz
        except ImportError as exc:
            raise RuntimeError("PyMuPDF is required for page PNG output") from exc
        if not pdf.read_bytes().rstrip().endswith(b"%%EOF"):
            raise ValueError("Incomplete PDF trailer")
        document = fitz.open(pdf)
        pages: list[Path] = []
        try:
            if document.is_repaired or document.page_count < 1:
                raise ValueError("Repaired or empty PDF")
            scale = dpi / 72
            for page_index in range(document.page_count):
                page = document.load_page(page_index)
                target = destination / f"page-{page_index + 1:04d}.png"
                page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).save(target)
                pages.append(target)
        finally:
            document.close()
        return pages

    def _failure(self, job: WorkerJob, reason: str, *, retryable: bool) -> WorkerResult:
        session = self._session
        return WorkerResult(
            WORKER_SCHEMA_VERSION, job.job_id, "unverified", False, False,
            self.worker_version, session.hancom_build if session else None,
            self._generation, retryable, reason, input_content_hash=job.input_content_hash,
        )

    def close(self) -> None:
        with self._lock:
            self._restart_session()


__all__ = [
    "DeterministicFakeSession", "PowerShellHancomSession", "SerializedHancomWorker",
    "WorkerArtifact", "WorkerJob", "WorkerResult", "WORKER_SCHEMA_VERSION", "sha256_file",
]
