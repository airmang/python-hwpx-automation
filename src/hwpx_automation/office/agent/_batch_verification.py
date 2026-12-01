# SPDX-License-Identifier: Apache-2.0
"""Verification/orchestration primitives for :func:`hwpx.agent.commands.apply_document_commands`.

Split out of ``commands.py`` so ``agent/commands.py:apply_document_commands``
complexity decomposition) to keep that module under its enforced line-count
ratchet.  Everything here is self-contained -- it depends only on
``hwpx.agent.model``/``hwpx.agent.document`` and absolute ``hwpx`` imports, never
on ``commands.py`` itself, so ``commands.py`` can import from this module
without creating an import cycle.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, MutableMapping
from pathlib import Path
from typing import Any

from hwpx.document import HwpxDocument
from hwpx.layout import lint_layout
from hwpx.mutation_report import member_diff_bytes
from hwpx.quality import QualityPolicy, SavePipeline
from hwpx.tools.package_validator import validate_editor_open_safety

from ._batch_publication import BatchPublication
from .document import HwpxAgentDocument
from .model import AgentBatchResult, AgentContractError, AgentError

_EMPTY_REVISION = "sha256:" + hashlib.sha256(b"").hexdigest()

IdempotencyStore = MutableMapping[str, Any]
FaultInjector = Callable[[str, int | None], None]
DomainVerifier = Callable[[bytes, Mapping[str, Any]], Mapping[str, Any]]


def _revision(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _error_from_exception(exc: BaseException, *, target: str | None = None) -> AgentError:
    if isinstance(exc, AgentContractError):
        code = exc.code
        message = str(exc)
        target = exc.target or target
    elif isinstance(exc, FileNotFoundError):
        code = "not_found"  # a document that is not there, said as such (#246)
        message = "the named document does not exist"
    elif isinstance(exc, (KeyError, IndexError, TypeError, ValueError)):
        code = "invariant_violation"
        message = str(exc) or type(exc).__name__
    else:
        code = "verification_failed"
        message = f"{type(exc).__name__}: {exc}"
    recoverability = "retryable" if code in {"stale_revision", "idempotency_conflict"} else "terminal"
    if code in {"ambiguous_target", "volatile_target", "unsupported_content", "contract_changed"}:
        recoverability = "needs-review"
    suggestions = {
        "stale_revision": "Read the document again and retry with its current revision.",
        "ambiguous_target": "Resolve a unique canonical path before mutation.",
        "volatile_target": "Refresh the positional path from the current document revision.",
        "unknown_property": "Use the node capability catalog to choose an editable property.",
        "incompatible_parent": "Choose a compatible semantic parent and position.",
        "verification_failed": "Inspect verificationReport and do not publish the candidate.",
    }
    return AgentError(
        code=code,
        message=message[:4096],
        target=target,
        recoverability=recoverability,
        suggestion=getattr(exc, "suggestion", None) or suggestions.get(code),
    )


def _failure_result(
    *,
    exc: BaseException,
    batch: Mapping[str, Any] | None,
    input_revision: str = _EMPTY_REVISION,
    command_results: list[Mapping[str, Any]] | None = None,
    verification: Mapping[str, Any] | None = None,
) -> AgentBatchResult:
    raw = batch or {}
    output = raw.get("output") if isinstance(raw, Mapping) else None
    output_filename = ""
    if isinstance(output, Mapping):
        output_filename = str(output.get("filename") or "")
    return AgentBatchResult(
        ok=False,
        rolled_back=bool((verification or {}).get("publication", {}).get("rolledBack", True)),
        dry_run=bool(raw.get("dryRun", False)),
        input_revision=input_revision,
        document_revision=input_revision,
        output_filename=output_filename,
        command_results=tuple(command_results or ()),
        verification_report=dict(verification or {}),
        error=_error_from_exception(exc),
    )


def _quality_policy(value: str | Mapping[str, Any] | None) -> QualityPolicy:
    if value is None or value == "transparent":
        return QualityPolicy.transparent()
    if value == "strict":
        return QualityPolicy.strict()
    if not isinstance(value, Mapping):  # already contract-validated
        raise AgentContractError("invalid_syntax", "quality is invalid", target="batch.quality")
    mode = value.get("mode", "transparent")
    policy = QualityPolicy.strict() if mode == "strict" else QualityPolicy.transparent()
    mapping = {
        "renderCheck": "render_check",
        "xsdMode": "xsd_mode",
        "overflowPolicy": "overflow_policy",
        "layoutLint": "layout_lint",
        "preserveUnmodifiedParts": "preserve_unmodified_parts",
        "requireReferenceIntegrity": "require_reference_integrity",
    }
    changes = {mapping[name]: setting for name, setting in value.items() if name in mapping}
    return policy.with_(**changes)


def _member_diff(before: bytes, after: bytes) -> dict[str, Any]:
    # Shared with the Safe Write Contract's MutationReport spine: one uncompressed
    # member comparison, one home for the diff shape (mutation_report.py).
    return member_diff_bytes(before, after)


def _verify_header_story_candidates(
    candidate_data: bytes,
    candidate_revision: str,
    expectations: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    receipts: list[dict[str, Any]] = []
    if expectations:
        with HwpxDocument.open(candidate_data) as reopened:
            view = HwpxAgentDocument.from_document(
                reopened, revision=candidate_revision
            )
            for expectation in expectations.values():
                path = expectation["path"]
                binding = view._resolve_header_story(path)
                if (
                    binding.stable_id != expectation["stableId"]
                    or binding.page_type != expectation["pageType"]
                    or binding.text != expectation["text"]
                ):
                    raise AgentContractError(
                        "verification_failed",
                        "reopened header story does not match the committed binding",
                        target=path,
                    )
                receipts.append(
                    {
                        "commandId": expectation["commandId"],
                        "path": binding.path,
                        "stableId": binding.stable_id,
                        "pageType": binding.page_type,
                        "textMatched": True,
                    }
                )
    return {
        "schemaVersion": "hwpx.agent-story-preservation/v1",
        "ok": True,
        "storyCount": len(receipts),
        "stories": receipts,
    }


def _request_hash(batch: Mapping[str, Any]) -> str:
    payload = json.dumps(
        batch,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return _revision(payload)


def _call_fault(injector: FaultInjector | None, stage: str, index: int | None = None) -> None:
    if injector is not None:
        injector(stage, index)


def _apply_commands_idempotency_lookup(
    verification: dict[str, Any],
    idempotency_store: IdempotencyStore | None,
    *,
    key: str | None,
    request_hash: str,
) -> AgentBatchResult | None:
    verification["idempotency"] = {
        "keyProvided": key is not None,
        "requestHash": request_hash,
        "replayed": False,
        "store": "caller-owned" if idempotency_store is not None else "none",
    }
    if key is not None and idempotency_store is not None and key in idempotency_store:
        cached = idempotency_store[key]
        if not isinstance(cached, Mapping) or cached.get("requestHash") != request_hash:
            raise AgentContractError(
                "idempotency_conflict",
                "idempotency key was used for a different request",
                target="batch.idempotencyKey",
            )
        prior = cached.get("result")
        if not isinstance(prior, AgentBatchResult):
            raise AgentContractError(
                "invariant_violation", "idempotency store contains an invalid result", target="batch.idempotencyKey"
            )
        replay_report = dict(prior.verification_report)
        replay_idempotency = dict(replay_report.get("idempotency", {}))
        replay_idempotency["replayed"] = True
        replay_report["idempotency"] = replay_idempotency
        return AgentBatchResult(
            ok=prior.ok,
            rolled_back=prior.rolled_back,
            dry_run=prior.dry_run,
            input_revision=prior.input_revision,
            document_revision=prior.document_revision,
            output_filename=prior.output_filename,
            command_results=prior.command_results,
            semantic_diff=prior.semantic_diff,
            verification_report=replay_report,
            error=prior.error,
        )
    return None


def _validate_apply_commands_input(
    normalized: Mapping[str, Any],
    verification: dict[str, Any],
    input_data: bytes,
    input_revision: str,
    output_path: Path,
) -> None:
    verification["revision"] = {
        "expected": normalized["expectedRevision"],
        "actual": input_revision,
        "matched": normalized["expectedRevision"] in {None, input_revision},
    }
    if normalized["expectedRevision"] not in {None, input_revision}:
        raise AgentContractError(
            "stale_revision", "expectedRevision does not match input bytes", target="batch.expectedRevision"
        )
    input_safety = validate_editor_open_safety(input_data)
    verification["inputOpenSafety"] = input_safety.to_dict()
    if not input_safety.ok:
        raise AgentContractError(
            "verification_failed",
            "input failed package/reopen/openSafety verification",
            target="batch.input.filename",
        )
    _refuse_existing_hwp_output(output_path, target="batch.output.filename")
    # A dry run refuses what the real call refuses (#246).
    if output_path.exists() and not normalized["output"]["overwrite"]:
        raise AgentContractError(
            "invariant_violation", "output exists and overwrite is false", target="batch.output.filename"
        )


def _refuse_existing_hwp_output(output_path: Path, *, target: str) -> None:
    """Refuse an output naming an ``.hwp`` already there, with or without overwrite, dry run too.

    The executor writes an HWPX package whatever the output is named. The MCP tool refuses
    ``.hwp`` before it gets here; the ``hwpx`` command line and a direct call reach this.
    """

    # Imported here: reading commands (view, get, query) do not load the storage layer.
    from ...errors import HwpDocumentError
    from ...storage import refuse_existing_hwp_overwrite

    try:
        refuse_existing_hwp_overwrite(output_path)
    except HwpDocumentError as exc:
        raise AgentContractError("invariant_violation", exc.message, target=target) from exc


def _apply_commands_build_candidate_report(
    input_data: bytes,
    candidate_data: bytes,
    input_revision: str,
    semantic_changes: list[Mapping[str, Any]],
    identity_changes: list[Mapping[str, str]],
    story_expectations: Mapping[str, Mapping[str, str]],
    verification: dict[str, Any],
) -> tuple[str, dict[str, Any], Any, dict[str, Any]]:
    """Compute the candidate revision/semantic diff and write byte/package safety
    into ``verification``.

    Does not raise on unsafe candidates -- the original ordering runs domain
    verification before that check, so callers must still inspect the
    returned ``safety``/``byte_report``.
    """

    candidate_revision = _revision(candidate_data)
    if story_expectations:
        verification["storyPreservation"] = _verify_header_story_candidates(
            candidate_data,
            candidate_revision,
            story_expectations,
        )
    semantic_diff = {
        "schemaVersion": "hwpx.agent-semantic-diff/v1",
        "inputRevision": input_revision,
        "candidateRevision": candidate_revision,
        "changes": semantic_changes,
        "identityMap": identity_changes,
    }
    byte_report = _member_diff(input_data, candidate_data)
    safety = validate_editor_open_safety(candidate_data)
    safety_dict = safety.to_dict()
    verification.update(
        {
            "candidateRevision": candidate_revision,
            "package": safety_dict["validatePackage"],
            "reopen": safety_dict["reopen"],
            "openSafety": safety_dict,
            "semanticDiff": {"ok": None, "changeCount": len(semantic_changes), "basis": "declared-command-log"},
            "bytePreservation": byte_report,
        }
    )
    return candidate_revision, semantic_diff, safety, byte_report


def _apply_commands_domain_verification(
    candidate_data: bytes,
    normalized: Mapping[str, Any],
    requirements: set[str],
    domain_verifier: DomainVerifier | None,
    verification: dict[str, Any],
) -> None:
    if "domain" in requirements:
        if domain_verifier is None:
            verification["domain"] = {"ok": False, "error": "required verifier unavailable"}
            raise AgentContractError(
                "verification_failed", "required domain verifier is unavailable", target="domain"
            )
        domain_report = dict(domain_verifier(candidate_data, normalized))
        try:
            json.dumps(domain_report, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError) as exc:
            raise AgentContractError(
                "verification_failed",
                "domain verifier returned a non-JSON report",
                target="domain",
            ) from exc
        verification["domain"] = domain_report
        if not domain_report.get("ok"):
            raise AgentContractError("verification_failed", "domain verification failed", target="domain")
    else:
        verification["domain"] = {"ok": None, "status": "not-requested"}


def _require_candidate_structural_safety(safety: Any, byte_report: Mapping[str, Any]) -> None:
    if not safety.ok or not byte_report.get("ok"):
        raise AgentContractError(
            "verification_failed", "candidate failed package/reopen/openSafety verification"
        )


def _apply_commands_run_save_pipeline(
    candidate_data: bytes,
    input_path: Path,
    output_path: Path,
    document: HwpxDocument,
    normalized: Mapping[str, Any],
    requirements: set[str],
    save_pipeline: SavePipeline | None,
    verification: dict[str, Any],
    publication: BatchPublication,
) -> Any:
    pipeline = save_pipeline or SavePipeline()
    quality_policy = _quality_policy(normalized["quality"])
    if "realHancom" in requirements:
        # Make the required oracle part of the atomic gate itself.  A
        # post-publication provenance check would be too late to roll
        # back an otherwise structurally valid file.
        quality_policy = quality_policy.with_(
            require_visual_complete=True,
            render_check="required",
        )
    quality_report = pipeline.run(
        candidate_data,
        output_path=None,
        quality=quality_policy,
        before=input_path,
        reference_document=document,
        publish="never",
        source_label="agent.apply_document_commands",
    )
    verification["savePipeline"] = quality_report.to_dict()
    verification["realHancom"] = {
        "required": "realHancom" in requirements,
        "ok": quality_report.visual_complete,
        "status": quality_report.visual_complete_status,
        "renderChecked": quality_report.render_checked,
    }
    if "realHancom" in requirements and not quality_report.visual_complete:
        raise AgentContractError(
            "verification_failed",
            "required real-Hancom visual verification is unavailable or failed",
            target="realHancom",
        )
    if not quality_report.ok:
        raise AgentContractError(
            "verification_failed", "SavePipeline rejected the candidate", target="savePipeline"
        )
    publication.assert_current_source()
    if not normalized["dryRun"]:
        quality_report.output_path = publication.publish(candidate_data, pipeline, verification)
        verification["savePipeline"] = quality_report.to_dict()
    return quality_report


#: python-hwpx's ``lint_layout`` code for a table Hancom does not split across pages yet taller than one.
_TABLE_TALLER_THAN_PAGE = "TABLE_TALLER_THAN_PAGE"
_MM_PER_HWPUNIT = 25.4 / 7200


def table_page_flow_findings(
    candidate_data: bytes, document: HwpxDocument, revision: str
) -> list[dict[str, Any]]:
    """The body tables of the candidate Hancom will not split across pages although they (or one of
    their rows) are taller than the page body, each with the ``set`` command that lets it flow.

    It runs whatever the quality policy says (its ``layout_lint`` stays as asked): the check is
    structural, needs no renderer, and only warns. Heights are python-hwpx's lower bounds, so a
    table listed here is too tall for its page in Hancom.
    """

    findings = [
        finding
        for finding in lint_layout(candidate_data, check_overflow=False).findings
        if finding.code == _TABLE_TALLER_THAN_PAGE
    ]
    if not findings:
        return []
    view = HwpxAgentDocument.from_document(document, revision=revision)
    records = [record for record in view.records if record.kind == "table"]
    by_id = {str(record.attributes.get("id")): record for record in records if record.attributes.get("id")}
    by_place = _tables_by_paragraph(records)
    result: list[dict[str, Any]] = []
    for finding in findings:
        detail = dict(finding.detail or {})
        # python-hwpx 7.1 names the table; 7.0.x gives its section part and paragraph number.
        record = by_id.get(str(detail.get("table_id"))) if detail.get("table_id") else None
        if record is None:
            candidates = by_place.get((finding.part, finding.paragraph), [])
            record = candidates[0] if len(candidates) == 1 else None
        summary = record.summary if record is not None else {}
        properties: dict[str, Any] = {}
        if detail.get("inline"):
            properties["treatAsChar"] = False
        if summary.get("pageSplit", "CELL") != "CELL" or detail.get("row") is not None:
            properties["pageSplit"] = "CELL"
        entry: dict[str, Any] = {
            "code": finding.code,
            "severity": finding.severity,
            "message": finding.message,
            "path": record.path if record is not None else None,
            "treatAsChar": bool(detail.get("inline")),
            "pageSplit": summary.get("pageSplit"),
            "minHeightMm": round(int(detail.get("min_height", 0)) * _MM_PER_HWPUNIT, 1),
            "pageBodyMm": round(int(detail.get("page_body", 0)) * _MM_PER_HWPUNIT, 1),
            "rowsCut": bool(detail.get("rows_cut")),
        }
        if detail.get("row") is not None:
            entry["row"] = detail["row"]
        if record is not None and properties:
            entry["suggestedCommand"] = {"op": "set", "path": record.path, "properties": properties}
        result.append(entry)
    return result


def _tables_by_paragraph(records: list[Any]) -> dict[tuple[str | None, int | None], list[Any]]:
    """Table records keyed as ``lint_layout`` places a finding: the section part, and the number of
    the paragraph holding the table among all of the section's paragraphs in document order."""

    numbers: dict[int, dict[int, int]] = {}
    keyed: dict[tuple[str | None, int | None], list[Any]] = {}
    for record in records:
        paragraph = getattr(record.native, "paragraph", None)
        section = getattr(paragraph, "section", None)
        if paragraph is None or section is None:
            continue
        order = numbers.get(id(section))
        if order is None:
            order = {
                id(element): index
                for index, element in enumerate(
                    element for element in section.element.iter() if str(element.tag).endswith("}p")
                )
            }
            numbers[id(section)] = order
        key = (getattr(section, "part_name", None), order.get(id(paragraph.element)))
        keyed.setdefault(key, []).append(record)
    return keyed
