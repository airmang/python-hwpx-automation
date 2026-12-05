# SPDX-License-Identifier: Apache-2.0
"""Regression tests for concurrency, resource lifecycle, XML traversal, and launcher reliability fixes."""

from __future__ import annotations

import contextvars
import json
import os
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from hwpx import HwpxDocument
from lxml import etree

from hwpx_automation import quality as quality_contract
from hwpx_automation import upstream
from hwpx_automation.handlers import read_export, specialized
from hwpx_automation.office.agent.commands import _report_numbered_fill_targets
from hwpx_automation.office.exam import SplitReport
from hwpx_automation.office.rendering import oracle as oracle_mod
from hwpx_automation.storage import HttpDocumentStorage
from hwpx_automation.workflow.models import WorkFamily, WorkOrder
from hwpx_automation.workflow.render_queue import DurableRenderQueue
from hwpx_automation.workflow.render_security import RenderSecurityPolicy
from hwpx_automation.workflow.store import WorkflowStore


def test_gate_error_scope_isolates_concurrent_copy_context_calls() -> None:
    quality_contract.clear_last_gate_error()  # an earlier direct call may have left one outside any scope
    barrier = threading.Barrier(2)
    observed: dict[str, object] = {}
    errors: list[BaseException] = []

    def worker(tag: str) -> None:
        try:
            with quality_contract.gate_error_scope():
                barrier.wait(timeout=5)
                ctx = contextvars.copy_context()
                ctx.run(quality_contract._record_gate_error, f"err-{tag}")
                barrier.wait(timeout=5)
                observed[tag] = quality_contract.take_last_gate_error()
                assert quality_contract.take_last_gate_error() is None
        except (AssertionError, RuntimeError, threading.BrokenBarrierError) as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=("A",))
    t2 = threading.Thread(target=worker, args=("B",))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert not errors
    assert observed == {"A": "err-A", "B": "err-B"}
    assert quality_contract.take_last_gate_error() is None


def test_sqlite_connections_closed_on_workflow_store_and_render_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = {"opened": 0, "closed": 0}
    real_connect = sqlite3.connect

    class _TrackedConnection:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def close(self) -> None:
            events["closed"] += 1
            self._inner.close()

        def __enter__(self):
            self._inner.__enter__()
            return self

        def __exit__(self, exc_type, exc, tb) -> bool | None:
            return self._inner.__exit__(exc_type, exc, tb)

        def __getattr__(self, name: str):
            return getattr(self._inner, name)

        def __setattr__(self, name: str, value) -> None:
            if name == "_inner":
                super().__setattr__(name, value)
            else:
                setattr(self._inner, name, value)

    def _tracked_connect(*args, **kwargs):
        events["opened"] += 1
        return _TrackedConnection(real_connect(*args, **kwargs))

    monkeypatch.setattr(sqlite3, "connect", _tracked_connect)

    store = WorkflowStore(
        tmp_path / "workflow.sqlite3",
        encryption_key=b"\x01" * 32,
    )
    record, created = store.create(
        WorkOrder(
            family=WorkFamily.READ_EXTRACT,
            idempotency_key="idem-close-test-1",
        )
    )
    assert created is True
    assert store.get(record.workflow_id).workflow_id == record.workflow_id
    assert store.events(record.workflow_id)
    assert store.list_action_results(record.workflow_id) == []

    queue = DurableRenderQueue(
        tmp_path / "render_queue",
        secret=b"\x02" * 32,
        policy=RenderSecurityPolicy(sandbox_root=tmp_path),
    )
    journal_mode, _ = queue.pragmas()
    assert journal_mode in {"wal", "delete", "truncate", "persist", "memory", "off"}

    assert events["opened"] >= 6
    assert events["closed"] == events["opened"]


def test_oracle_render_pdf_verify_question_splits_and_http_storage_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    oracle_tmp = tmp_path / "oracle_tmp"
    oracle_tmp.mkdir()
    monkeypatch.setattr(oracle_mod.tempfile, "tempdir", str(oracle_tmp))

    doc_path = tmp_path / "doc.hwpx"
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph("1. 다음 물음에 답하시오.")
        doc.save(doc_path)
    finally:
        doc.close()

    # 1) Base/Windows render_pdf cleans mkstemp PDF on None and exception.
    win = oracle_mod.WindowsComOracle(powershell="pwsh")
    monkeypatch.setattr(win, "available", lambda: True)
    monkeypatch.setattr(win, "render_many", lambda pairs: {})
    assert win.render_pdf(str(doc_path)) is None
    assert list(oracle_tmp.iterdir()) == []

    def _boom(_pairs):
        raise RuntimeError("com failed")

    monkeypatch.setattr(win, "render_many", _boom)
    with pytest.raises(RuntimeError, match="com failed"):
        win.render_pdf(str(doc_path))
    assert list(oracle_tmp.iterdir()) == []

    # 2) MacHancomOracle.render_pdf cleans mkstemp PDF when Hancom refuses or returns no PDF.
    mac = oracle_mod.MacHancomOracle(osascript="osascript")
    monkeypatch.setattr(mac, "available", lambda: True)
    monkeypatch.setattr(
        mac,
        "_run_render_script",
        lambda _cmd, _timeout: SimpleNamespace(
            returncode=0,
            stdout=f"{oracle_mod._MAC_REFUSED_PREFIX}blocked\n",
            stderr="",
        ),
    )
    assert mac.render_pdf(str(doc_path)) is None
    assert mac.last_refusal == "blocked"
    assert list(oracle_tmp.iterdir()) == []

    # 3) verify_question_splits scopes out_pdf into a TemporaryDirectory cleaned on exit.
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(tmp_path))
    seen_pdfs: list[Path] = []

    class _MockOracle:
        def available(self) -> bool:
            return True

        def render_pdf(self, _src: str, out_pdf: str | None = None) -> str | None:
            assert out_pdf is not None
            target = Path(out_pdf)
            target.write_bytes(b"%PDF-1.4\n%%EOF\n")
            seen_pdfs.append(target)
            return str(target)

    monkeypatch.setattr(specialized, "resolve_oracle", lambda: _MockOracle())
    monkeypatch.setattr(
        specialized,
        "measure_question_splits",
        lambda _pdf, **_kw: SplitReport(0, 1, 10, {}, ()),
    )
    res = specialized.verify_question_splits(str(doc_path))
    assert res["renderChecked"] is True
    assert len(seen_pdfs) == 1
    assert not seen_pdfs[0].parent.exists()

    # 4) HttpDocumentStorage cleans up its temp cache dir via close() / context manager.
    fake_client = SimpleNamespace(download=lambda _p: b"", upload=lambda _p, _d: None)
    storage = HttpDocumentStorage(client=fake_client)
    cache_dir = storage._cache_dir
    assert cache_dir.is_dir()
    storage.close()
    assert not cache_dir.exists()

    with HttpDocumentStorage(client=fake_client) as ctx_storage:
        ctx_dir = ctx_storage._cache_dir
        assert ctx_dir.is_dir()
    assert not ctx_dir.exists()


def test_numbered_fill_targets_direct_traversal_and_duplicate_id_paths() -> None:
    hp_ns = "http://www.hancom.co.kr/hwpml/2011/paragraph"
    doc = HwpxDocument.new()
    try:
        laid_out = doc.add_paragraph("기준 문단")
        laid_out.element.append(
            etree.fromstring(f'<hp:linesegarray xmlns:hp="{hp_ns}" />'.encode())
        )
        numbered = doc.styles.add_numbering()

        outer_table = doc.add_table(1, 2)
        left_p = outer_table.cell(0, 0).paragraphs[0]
        left_p.text = "첫째 항목"
        left_p.set_numbering(numbered, level=1)
        left_p.element.set("id", "0")
        lineseg = left_p.element.find(f"{{{hp_ns}}}linesegarray")
        if lineseg is not None:
            left_p.element.remove(lineseg)

        # Inject a nested table and a drawing textbox inside left_p's first run.
        first_run = left_p.element.find(f"{{{hp_ns}}}run")
        assert first_run is not None
        first_run.append(
            etree.fromstring(
                (
                    f'<hp:rect xmlns:hp="{hp_ns}" id="9001">'
                    f"<hp:drawText><hp:subList>"
                    f'<hp:p id="9002" paraPrIDRef="{left_p.element.get("paraPrIDRef")}">'
                    f"<hp:run><hp:t>글상자노이즈</hp:t></hp:run>"
                    f"</hp:p></hp:subList></hp:drawText></hp:rect>"
                ).encode()
            )
        )
        first_run.append(
            etree.fromstring(
                (
                    f'<hp:tbl xmlns:hp="{hp_ns}" id="9003" rowCnt="1" colCnt="1">'
                    f"<hp:tr><hp:tc><hp:subList>"
                    f'<hp:p id="0" paraPrIDRef="{left_p.element.get("paraPrIDRef")}">'
                    f"<hp:run><hp:t>중첩표항목</hp:t></hp:run>"
                    f"</hp:p></hp:subList></hp:tc></hp:tr></hp:tbl>"
                ).encode()
            )
        )

        right_p = outer_table.cell(0, 1).paragraphs[0]
        right_p.text = "둘째 항목"
        right_p.set_numbering(numbered, level=1)
        right_p.element.set("id", "0")
        lineseg2 = right_p.element.find(f"{{{hp_ns}}}linesegarray")
        if lineseg2 is not None:
            right_p.element.remove(lineseg2)

        targets = upstream.numbered_fill_targets(doc)
        texts = [item["text"] for item in targets]
        assert texts == ["첫째 항목", "중첩표항목", "둘째 항목"]
        assert all("글상자노이즈" not in text for text in texts)

        # Two sibling direct cell paragraphs share id="0": verify element-identity lookup yields distinct paths.
        verification: dict[str, object] = {}
        command_results: list[dict[str, object]] = []
        _report_numbered_fill_targets(doc, "sha256:" + "0" * 64, verification, command_results)
        reported = verification["numberedFillTargets"]
        assert isinstance(reported, list)
        by_text = {entry["text"]: entry["path"] for entry in reported}
        assert by_text["첫째 항목"] is not None
        assert by_text["둘째 항목"] is not None
        assert by_text["첫째 항목"] != by_text["둘째 항목"]
        assert etree.QName(left_p.element).localname == "p"
    finally:
        doc.close()


def test_list_available_documents_handles_glob_metacharacters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bracket_dir = tmp_path / "docs[2026]*?"
    bracket_dir.mkdir()
    doc_path = bracket_dir / "plan.hwpx"
    doc = HwpxDocument.new()
    try:
        doc.add_paragraph("ok")
        doc.save(doc_path)
    finally:
        doc.close()
    (bracket_dir / "notes.txt").write_text("ignore", encoding="utf-8")

    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(tmp_path))
    listing = read_export.list_available_documents(str(bracket_dir))
    assert listing["count"] == 1
    assert [d["filename"] for d in listing["documents"]] == ["plan.hwpx"]


def test_launcher_refresh_reclaims_stale_pid_lock_and_passes_refresh_package(
    tmp_path: Path,
) -> None:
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

    calls_file = tmp_path / "uv-calls.jsonl"
    env = {
        "PATH": f"{harness_bin}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "FAKE_UV_INDEX": json.dumps(
            {"python-hwpx": [core], "python-hwpx-automation": [automation]}
        ),
        "FAKE_UV_CALLS": str(calls_file),
        "HWPX_AUTOMATION_DISABLE_LOCAL_EDITABLE": "1",
        "HWPX_AUTOMATION_RUNTIME_ROOT": str(tmp_path / "runtime"),
        "HWPX_STACK_UPDATE_INTERVAL_HOURS": "24",
    }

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

    env_dirs = [p for p in (tmp_path / "runtime" / "envs").iterdir() if p.is_dir()]
    assert len(env_dirs) == 1
    env_dir = env_dirs[0]

    # Simulate an abandoned refresh lock owned by an exited process.
    dead_proc = subprocess.Popen([sys.executable, "-c", "pass"])
    dead_proc.wait(timeout=5)
    stale_lock = env_dir / "refresh.lock"
    stale_lock.mkdir()
    (stale_lock / "pid").write_text(f"{dead_proc.pid}\n", encoding="utf-8")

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
    assert not stale_lock.exists()
    assert (env_dir / "current").read_text(encoding="utf-8").strip() == f"gen-{core_next}-{automation}"

    uv_calls = [json.loads(line) for line in calls_file.read_text(encoding="utf-8").splitlines()]
    dry_runs = [call for call in uv_calls if "--dry-run" in call]
    assert len(dry_runs) == 1
    assert "--refresh-package" in dry_runs[0]
    for pkg in ("python-hwpx-automation", "python-hwpx"):
        idx = [i for i, tok in enumerate(dry_runs[0]) if tok == "--refresh-package"]
        assert any(dry_runs[0][i + 1] == pkg for i in idx), dry_runs[0]
