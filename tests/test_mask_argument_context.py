"""A handler's own ``mask`` argument masks before it cuts, as the dispatch does.

The dispatch turns masking on from the call's top-level ``mask``. A handler called any other way (directly,
or by a workflow whose tool arguments sit one level down) used to see the context off: it cut a preview
first and masked the cut text after, and a number cut at the boundary (``010-1234-``) no longer looked
like a number. Every handler that takes ``mask`` is served through ``masking.masks_by_argument``.
"""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest
from hwpx import HwpxDocument

from hwpx_automation import handlers
from hwpx_automation.handlers import read_export
from hwpx_automation.masking import masking_requested
from hwpx_automation.workspace import WORKSPACE_ROOTS_ENV

#: 84 characters; cut at 80 the number reads ``010-1234-``.
BOUNDARY_TEXT = "담당자 직통 연락처 안내 문구입니다: " + ("가" * 50) + "010-1234-5678"
#: A piece of the number as it is written (``-1234-``, ``-5678``). The same four digits inside a content
#: hash (``document_revision``, ``contentHash``) are not a leak, and a hash holds them about once in 500 runs.
UNMASKED_PIECE = re.compile(r"(?<![0-9a-f])(?:1234|5678)(?![0-9a-f])")


def test_the_leak_pattern_reads_the_number_and_not_a_hash() -> None:
    assert UNMASKED_PIECE.search("가가010-1234-")
    assert UNMASKED_PIECE.search("010-1234-5678")
    assert not UNMASKED_PIECE.search('"document_revision": "sha256:433111b5678be025c1a2"')
    assert not UNMASKED_PIECE.search("010-****-****")


def _handlers_taking_mask() -> list[tuple[str, object]]:
    found = []
    for module in sorted(
        (m for m in vars(handlers).values() if inspect.ismodule(m)
         and m.__name__.startswith(handlers.__name__ + ".")
         and not m.__name__.rpartition(".")[2].startswith("_")),
        key=lambda m: m.__name__,
    ):
        for name, value in vars(module).items():
            if name.startswith("_") or not inspect.isfunction(value) or value.__module__ != module.__name__:
                continue
            if "mask" in inspect.signature(value).parameters:
                found.append((f"{module.__name__}.{name}", value))
    return found


def test_every_handler_taking_mask_is_served_by_its_argument() -> None:
    found = _handlers_taking_mask()
    assert len(found) >= 26
    unwrapped = [name for name, function in found if not getattr(function, "masks_by_argument", False)]
    assert not unwrapped, (
        "a handler that takes `mask` must be wrapped in masking.masks_by_argument, so its own argument masks "
        "before any cut:\n" + "\n".join(unwrapped)
    )


def test_wrapper_follows_argument_default_and_outer_context() -> None:
    from hwpx_automation.masking import masks_by_argument

    @masks_by_argument
    def on_by_default(filename: str, mask: bool = True) -> bool:
        return masking_requested()

    @masks_by_argument
    def off_by_default(filename: str, mask: bool = False) -> bool:
        return masking_requested()

    assert on_by_default("x") is True
    assert on_by_default("x", mask=False) is False
    assert off_by_default("x") is False
    assert off_by_default("x", True) is True
    assert inspect.signature(off_by_default) == inspect.signature(off_by_default.__wrapped__)


@pytest.fixture
def boundary_doc(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    workspace = tmp_path.resolve()
    monkeypatch.setenv(WORKSPACE_ROOTS_ENV, str(workspace))
    path = workspace / "pii.hwpx"
    doc = HwpxDocument.new()
    doc.add_paragraph(BOUNDARY_TEXT)
    doc.save(path)
    return path


@pytest.mark.parametrize(
    ("handler", "arguments"),
    [
        (read_export.get_document_map, {"max_preview_chars": 80}),
        (read_export.get_paragraphs_text, {"max_chars": 80}),
    ],
    ids=["get_document_map", "get_paragraphs_text"],
)
def test_direct_call_masks_before_the_cut(boundary_doc: Path, handler, arguments) -> None:
    result = json.dumps(handler(str(boundary_doc), mask=True, **arguments), ensure_ascii=False)
    assert "010-****" in result
    assert not UNMASKED_PIECE.search(result), result


def test_every_file_only_handler_masks_when_called_directly(boundary_doc: Path) -> None:
    called = []
    for name, function in _handlers_taking_mask():
        parameters = inspect.signature(function).parameters
        required = [p for p, spec in parameters.items() if spec.default is inspect.Parameter.empty]
        if required != ["filename"]:
            continue
        try:
            result = function(str(boundary_doc), mask=True)
        except Exception:  # a handler that cannot read this document has nothing to leak
            continue
        called.append(name)
        assert not UNMASKED_PIECE.search(json.dumps(result, ensure_ascii=False, default=str)), name
    assert len(called) >= 10, called


def test_workflow_read_masks_before_the_cut(boundary_doc: Path, tmp_path: Path, monkeypatch) -> None:
    import hwpx_automation.server  # noqa: F401  (binds the tools the workflow dispatches to)
    from hwpx_automation.handlers import workflow

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HWPX_AUTOMATION_WORKFLOW_STORE", str(tmp_path / "workflows.sqlite3"))
    started = workflow.start_workflow(
        family="read_extract",
        idempotency_key="mask-argument-context-0001",
        source_path=str(boundary_doc),
        parameters={"operation": "map", "arguments": {"max_preview_chars": 80, "mask": True}},
    )
    state = started
    for _ in range(20):
        if state.get("terminal"):
            break
        state = workflow.continue_workflow(state["workflowId"])
    result = json.dumps(workflow.get_workflow_result(state["workflowId"]), ensure_ascii=False)
    assert "010-****" in result
    assert not UNMASKED_PIECE.search(result), result
