# SPDX-License-Identifier: Apache-2.0
"""Every check tool (``verify_*``, ``inspect_*``, ``check_*``) without a Hancom render (#244).

The rule (docs/tool-result-semantics.md): a check tool's result has ``ok: true`` (the check was
attempted and answered) and ``status`` -- ``verified``, ``failed`` or ``unverified``. What it could
not measure is ``unverified`` with the fields only that measurement gives set to null; it is never
a pass. A finding is ``failed``, a result, not an MCP error.

The tests run with no renderer (conftest sets ``HWPX_ORACLE_STRUCTURAL_ONLY``) and call each tool
through the MCP call gate, as an agent does. Synthetic documents only.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import mcp.types as mcp_types
import pytest

import hwpx_automation.server as server
from hwpx_automation.quality import VERDICT_STATUSES
from hwpx_automation.tool_contract import TOOL_SPECS
from hwpx_automation.upstream import HwpxDocument

_CHECK_PREFIXES = ("verify_", "inspect_", "check_")


def _document(path: Path, *lines: str) -> str:
    with HwpxDocument.new() as document:
        document.sections[0].paragraphs[0].text = lines[0] if lines else "합성 문서 첫 줄"
        for line in lines[1:]:
            document.add_paragraph(line)
        document.save(path)
    return str(path)


def _call(name: str, arguments: dict[str, Any]) -> Any:
    request = SimpleNamespace(params=SimpleNamespace(name=name, arguments=arguments))
    return asyncio.run(server._strict_call_tool_handler(request))


def _result(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    response = _call(name, arguments)
    assert not isinstance(response, mcp_types.ErrorData), (name, response)
    structured = response.root.structuredContent
    assert isinstance(structured, dict), (name, response)
    return structured


#: Per check tool: its arguments on a synthetic document, and the fields only a render measures
#: (null when the check could not run).
_CASES: dict[str, tuple[Callable[[Path], dict[str, Any]], tuple[str, ...]]] = {
    "verify_form_fill": (
        lambda folder: {
            "filename": _document(folder / "after.hwpx", "채운 칸"),
            "before_path": _document(folder / "before.hwpx", "빈 칸"),
        },
        ("overflowDetected", "overlapDetected", "pageCountChanged"),
    ),
    "verify_toc": (
        lambda folder: {"filename": _document(folder / "toc.hwpx", "제목"), "verify_render": True},
        ("toc_correctness_ratio", "crossref_correctness_ratio"),
    ),
    "verify_question_splits": (
        lambda folder: {"filename": _document(folder / "exam.hwpx", "1. 합성 문항")},
        ("splits",),
    ),
    "check_seal_compliance": (
        lambda folder: {"filename": _document(folder / "seal.hwpx", "합성 기관장"), "sender_text": "합성 기관장"},
        ("anchorFound", "centered", "offsetPt", "occludedGlyphs"),
    ),
    "inspect_fill_residue": (lambda folder: {"filename": _document(folder / "fill.hwpx", "채운 칸")}, ()),
    "inspect_document_quality": (lambda folder: {"filename": _document(folder / "q.hwpx", "제안서")}, ()),
    "inspect_document_authoring_quality": (
        lambda folder: {"filename": _document(folder / "a.hwpx", "보고서", "본문")},
        (),
    ),
    "inspect_operating_plan_quality": (lambda folder: {"filename": _document(folder / "op.hwpx", "운영 계획")}, ()),
    "inspect_official_document_style": (
        lambda folder: {"filename": _document(folder / "o.hwpx", "1. 목적", "끝.")},
        (),
    ),
    "inspect_reference_consistency": (
        lambda folder: {"filename": _document(folder / "r.hwpx", "붙임 1. 합성 계획 1부.")},
        (),
    ),
    "inspect_mail_merge_placeholders": (
        lambda folder: {"filename": _document(folder / "m.hwpx", "{{name}} 님")},
        (),
    ),
}

#: The answer each check gives on its case with no render.
_EXPECTED_STATUS = {
    "verify_form_fill": "unverified",
    "verify_toc": "unverified",
    "verify_question_splits": "unverified",
    "check_seal_compliance": "unverified",
    "inspect_fill_residue": "verified",
    "inspect_mail_merge_placeholders": "verified",
}


def test_every_check_tool_in_the_contract_is_covered() -> None:
    contract = {spec.name for spec in TOOL_SPECS if spec.name.startswith(_CHECK_PREFIXES)}
    assert contract == set(_CASES), "a check tool was added or removed: give it a case here"


@pytest.mark.parametrize("tool", sorted(_CASES))
def test_a_check_tool_without_a_render_never_reads_as_a_pass(tool: str, tmp_path: Path) -> None:
    arguments, render_fields = _CASES[tool]
    result = _result(tool, arguments(tmp_path))

    assert result["ok"] is True, result
    assert result["status"] in VERDICT_STATUSES, result
    rendered = result.get("renderChecked", result.get("render_checked"))
    if rendered is False:
        assert result["status"] != "verified", result
    if result["status"] == "unverified":
        for field in render_fields:
            assert result.get(field) is None, (field, result)
    if tool in _EXPECTED_STATUS:
        assert result["status"] == _EXPECTED_STATUS[tool], result


def test_a_finding_is_a_failed_status_not_an_error(tmp_path: Path) -> None:
    """``inspect_fill_residue`` finding a placeholder was an MCP error (``ok: false``); it is the
    check's answer."""

    filename = _document(tmp_path / "residue.hwpx", "{{name}} 님께 ○○○ 드립니다")
    result = _result("inspect_fill_residue", {"filename": filename})

    assert result["ok"] is True and result["status"] == "failed"
    assert result["errors"], result


def test_a_quality_report_keeps_its_own_word_as_quality_status(tmp_path: Path) -> None:
    result = _result(
        "inspect_operating_plan_quality", {"filename": _document(tmp_path / "op.hwpx", "운영 계획")}
    )

    assert result["status"] == "failed"
    assert result["qualityStatus"] in {"ready", "needs_revision"}
