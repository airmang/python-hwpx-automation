# SPDX-License-Identifier: Apache-2.0
"""Owned, cancellable Mac GUI adapter for the existing serialized worker.

The per-user Hancom desktop lock lives in :mod:`.oracle` (the Windows COM
backend takes it too, and this module imports the oracle); it is re-exported
here under its published names.
"""
from __future__ import annotations

import plistlib
import subprocess
import threading
from pathlib import Path

from .oracle import HancomBusy as HancomBusy
from .oracle import MacHancomOracle
from .oracle import _gui_lock_path as _gui_lock_path
from .oracle import hancom_desktop_lock as hancom_desktop_lock


class HancomRefusedError(RuntimeError):
    """Hancom refused to open the document; its alert was dismissed.

    Retrying the same bytes gets the same answer, so the worker reports it as
    ``HANCOM_REFUSED`` and does not mark it retryable.
    """

    worker_reason = "HANCOM_REFUSED"
    worker_retryable = False


class HancomHungError(RuntimeError):
    """The render produced no PDF while Hancom stayed busy and did not answer.

    Every later render fails the same way until the user restarts Hancom, so
    the worker reports it as ``HANCOM_HUNG`` and does not mark it retryable.
    Hancom is never killed here: it is the user's application.
    """

    worker_reason = "HANCOM_HUNG"
    worker_retryable = False


class _OwnedMacOracle(MacHancomOracle):
    def __init__(self, *, timeout: float) -> None:
        super().__init__(timeout=timeout, budget_seconds=timeout)
        self.guard = threading.Lock()
        self.process: subprocess.Popen[str] | None = None
        self.cancelled = threading.Event()

    def _run_render_script(self, cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
        with self.guard:
            if self.cancelled.is_set():
                raise OSError("render cancelled before launch")
            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.process = process
        try:
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except BaseException:
                if process.poll() is None:
                    process.kill()
                try:
                    process.communicate()
                except BaseException:
                    process.wait()
                raise
            if self.cancelled.is_set():
                raise OSError("render cancelled")
            return subprocess.CompletedProcess(cmd, process.returncode, stdout, stderr)
        finally:
            with self.guard:
                self.process = None

    def _hancom_hung(self, deadline: float | None) -> str | None:
        # A cancelled render ended because we killed our own osascript; Hancom's
        # CPU says nothing about that, and the worker is waiting on this thread.
        if self.cancelled.is_set():
            return None
        return super()._hancom_hung(deadline)

    def abort(self) -> None:
        self.cancelled.set()
        with self.guard:
            if self.process is not None and self.process.poll() is None:
                self.process.kill()  # our osascript only; never the user's app


class MacHancomSession:
    real_hancom = True
    backend = "mac-gui-worker"

    def __init__(self, *, timeout_seconds: float = 120) -> None:
        self.oracle = _OwnedMacOracle(timeout=timeout_seconds)
        app = self.oracle._app_path()
        if app is None or not self.oracle.available():
            raise RuntimeError("MAC_HANCOM_UNAVAILABLE")
        with (Path(app) / "Contents/Info.plist").open("rb") as handle:
            info = plistlib.load(handle)
        version, build = info.get("CFBundleShortVersionString"), info.get("CFBundleVersion")
        if not version or not build:
            raise RuntimeError("MAC_HANCOM_BUILD_UNKNOWN")
        self.hancom_build = f"{version} ({build})"

    def render_pdf(self, source: Path, target: Path) -> Path | None:
        from hwpx_automation.workflow.render_queue import inspect_hwpx
        inspect_hwpx(source.read_bytes(), filename=source.name, principal_id="local-worker")
        # The Mac desktop is shared even across worker roots/processes. flock
        # lives until the rendering/owned cleanup exits, including watchdogs.
        with hancom_desktop_lock(wait=0):
            result = self.oracle.render_pdf(str(source), str(target))
            if not result and self.oracle.last_refusal is not None:
                raise HancomRefusedError(self.oracle.last_refusal)
            if not result and getattr(self.oracle, "last_hang", None) is not None:
                raise HancomHungError(self.oracle.last_hang)
            return Path(result) if result else None

    def abort(self) -> None:
        self.oracle.abort()

    def close(self) -> None:
        self.abort()
