# SPDX-License-Identifier: Apache-2.0
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from hwpx_automation.office.rendering import worker
from hwpx_automation.workflow.models import WorkFamily
from hwpx_automation.workflow.service import WorkflowService
from hwpx_automation.workflow.store import WorkflowStore


@pytest.mark.parametrize(
    "receipt,accepted",
    [
        ({"opened": True, "saved": False}, False),
        ({"opened": False, "saved": True}, False),
        ({"opened": True, "saved": "false"}, False),
        ({"opened": True, "saved": True, "src": "another.hwpx"}, False),
        (None, False),
        ({"opened": True, "saved": True}, True),
    ],
)
def test_powershell_session_requires_its_own_success_receipt(
    tmp_path, monkeypatch, receipt, accepted
):
    source, pdf = tmp_path / "doc.hwpx", tmp_path / "output.pdf"
    source.write_bytes(b"input")

    # A previous invocation in this directory must not supply the new job's receipt.
    (pdf.parent / "result.json").write_text(
        json.dumps({"src": str(source), "pdf": str(pdf), "opened": True, "saved": True})
    )

    class Process:
        def __init__(self, command, **kwargs):
            (job,) = json.loads(Path(command[command.index("-Jobs") + 1]).read_text())
            pdf.write_bytes(b"%PDF-1.4\n%%EOF")
            if receipt is not None:
                Path(command[command.index("-ResultPath") + 1]).write_text(
                    json.dumps({**job, **receipt}), encoding="utf-8-sig"
                )

        def wait(self):
            return 0

    monkeypatch.setattr(worker.subprocess, "Popen", Process)
    session = worker.PowerShellHancomSession(hancom_build="synthetic")
    assert session.render_pdf(source, pdf) == (pdf if accepted else None)


def test_concurrent_rejected_intake_returns_one_receipt(tmp_path, monkeypatch):
    store = WorkflowStore(tmp_path / "workflows.sqlite3", encryption_key=b"k" * 32)
    service = WorkflowService({}, store=store)
    source = tmp_path / "input.hwpx"
    source.write_bytes(b"hwpx")
    both_read_intake = threading.Barrier(2)
    validate = service.policy.validate_intake

    def simultaneous_intake(record):
        both_read_intake.wait(timeout=5)
        validate(record)

    monkeypatch.setattr(service.policy, "validate_intake", simultaneous_intake)
    kwargs = {
        "family": WorkFamily.UNKNOWN_FORM_FILL.value,
        "idempotency_key": "concurrent-rejection",
        "source_path": str(source),
        "output_path": str(source),
    }
    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(service.start, **kwargs) for _ in range(2)]
        first, second = [f.result(timeout=10) for f in futures]
    assert first["state"] == second["state"] == "failed"
    assert first["workflowId"] == second["workflowId"]
    assert first["stopReason"] == second["stopReason"] == "ORIGINAL_OVERWRITE_FORBIDDEN"
    assert [e.event_type for e in store.events(first["workflowId"])] == [
        "workflow.created",
        "workflow.rejected",
    ]


def test_concurrent_abstentions_share_both_start_transitions(tmp_path, monkeypatch):
    store = WorkflowStore(tmp_path / "abstentions.sqlite3", encryption_key=b"k" * 32)
    service = WorkflowService({}, store=store)
    both_ready = threading.Barrier(2)
    transition = store.transition

    def simultaneous_step(*args, **kwargs):
        both_ready.wait(timeout=5)
        return transition(*args, **kwargs)

    monkeypatch.setattr(store, "transition", simultaneous_step)
    with ThreadPoolExecutor(2) as pool:
        futures = [
            pool.submit(
                service.start,
                family=WorkFamily.MUST_ABSTAIN.value,
                idempotency_key="same-abstention",
            )
            for _ in range(2)
        ]
        first, second = [f.result(timeout=10) for f in futures]
    assert first["workflowId"] == second["workflowId"]
    assert first["stopReason"] == second["stopReason"] == "UNSUPPORTED_INTENT"
    assert [e.event_type for e in store.events(first["workflowId"])] == [
        "workflow.created",
        "abstention.recognized",
        "decision_gate.abstained",
    ]
