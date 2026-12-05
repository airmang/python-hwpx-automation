# SPDX-License-Identifier: Apache-2.0
"""Thin MCP transport adapter for the canonical automation agent runtime.

This module deliberately owns no path grammar, selector parser, document
projection, or mutation compiler. Those semantics live in
``hwpx_automation.office.agent``; the frozen core 4.x compatibility copy is
verified against it by the parity corpus.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, MutableMapping
from pathlib import Path
from typing import Annotated, Any, Iterator, Literal

from pydantic import Field

from hwpx_automation.office.agent import (
    AGENT_BATCH_SCHEMA,
    AgentBatchResult,
    AgentContractError,
    AgentError,
    HwpxAgentDocument,
    agent_catalog,
    agent_json_schemas,
    apply_document_commands as apply_core_document_commands,  # noqa: F401 - kept for callers of this module
    catalog_hash,
    human_help,
)
from hwpx_automation.office.agent.commands import _apply_document_commands
from hwpx_automation.office.agent.document import _bounded_text
from hwpx_automation.office.agent.model import MAX_TEXT_CHARS
from hwpx_automation.office.agent.blueprint import (
    BLUEPRINT_REPLAY_RESULT_SCHEMA,
    BlueprintReplayResult,
    blueprint_catalog,
    blueprint_catalog_hash,
    blueprint_human_help,
    blueprint_json_schemas,
    dump_document_blueprint as dump_core_document_blueprint,
    replay_document_blueprint as replay_core_document_blueprint,
)

_EMPTY_REVISION = "sha256:" + hashlib.sha256(b"").hexdigest()
_DEFAULT_REQUIREMENTS = ("package", "reopen", "openSafety", "semanticDiff", "bytePreservation")
_SCHEMAS = agent_json_schemas()
_CATALOG = agent_catalog()
_BLUEPRINT_SCHEMAS = blueprint_json_schemas()
_BLUEPRINT_CATALOG = blueprint_catalog()

# FastMCP builds its input JSON Schema from the public function annotation.
# Supplying the core-generated command union here prevents a second handwritten
# MCP command schema from becoming an independent source of truth.
AgentCommandList = Annotated[
    list[dict[str, Any]],
    Field(
        min_length=1,
        max_length=int(_CATALOG["limits"]["maxCommands"]),
        json_schema_extra={"items": _SCHEMAS["command"]},
    ),
]
AgentViewDepth = Annotated[
    int,
    Field(ge=0, le=int(_CATALOG["limits"]["maxViewDepth"])),
]
AgentChildLimit = Annotated[
    int,
    Field(ge=1, le=int(_CATALOG["limits"]["maxChildrenPerNode"])),
]
AgentQueryLimit = Annotated[
    int,
    Field(ge=1, le=int(_CATALOG["limits"]["maxQueryResults"])),
]
AgentSelector = Annotated[
    str,
    Field(min_length=1, max_length=int(_CATALOG["limits"]["maxSelectorChars"])),
]
AgentRevision = Annotated[
    str | None,
    Field(pattern=r"^sha256:[a-f0-9]{64}$"),
]
BlueprintPath = Annotated[
    str,
    Field(min_length=1, max_length=4096),
]
BlueprintReplayRequest = Annotated[
    dict[str, Any],
    Field(json_schema_extra=_BLUEPRINT_SCHEMAS["replay"]),
]
BlueprintMode = Literal["portable", "source-bound"]


def _suggestion(code: str) -> str:
    suggestions = {
        "not_found": "Check the document path, then retry.",
        "stale_revision": "Read the document again and retry with its current revision.",
        "ambiguous_target": "Query again and choose one unique canonical path.",
        "volatile_target": "Refresh the positional path from the current document revision.",
        "verification_failed": "Do not publish the output; inspect the verification evidence.",
    }
    return suggestions.get(code, "Inspect the target and the shared agent catalog before retrying.")


def _agent_error(exc: BaseException, *, target: str) -> AgentError:
    if isinstance(exc, AgentContractError):
        code = exc.code
        message = str(exc)
        resolved_target = exc.target or target
    elif isinstance(exc, FileNotFoundError):
        code = "not_found"
        message = str(exc)
        resolved_target = target
    elif isinstance(exc, (PermissionError, OSError)):
        code = "verification_failed"
        message = f"{type(exc).__name__}: {exc}"
        resolved_target = target
    else:
        code = "verification_failed"
        message = f"{type(exc).__name__}: {exc}"
        resolved_target = target
    recoverability = "retryable" if code == "stale_revision" else "terminal"
    if code in {"not_found", "ambiguous_target", "volatile_target", "unsupported_content", "contract_changed"}:
        recoverability = "needs-review"
    return AgentError(
        code=code,
        message=message[:4096],
        target=resolved_target,
        recoverability=recoverability,
        suggestion=getattr(exc, "suggestion", None) or _suggestion(code),
    )


def error_payload(exc: BaseException, *, target: str) -> dict[str, Any]:
    """Return the shared structured error shape for read-side failures."""

    return {"ok": False, "error": _agent_error(exc, target=target).to_dict()}


_MAX_ERROR_REVISION_BYTES = 50 * 1024 * 1024


def _bounded_file_revision(
    filename: str,
    *,
    confined: bool,
    max_bytes: int = _MAX_ERROR_REVISION_BYTES,
) -> str:
    """Compute a bounded SHA-256 revision only when the path is workspace-confined."""

    if not confined or not filename:
        return _EMPTY_REVISION
    path = Path(filename)
    try:
        stat_result = path.stat()
        if stat_result.st_size > max_bytes:
            return _EMPTY_REVISION
        hasher = hashlib.sha256()
        total = 0
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(min(1024 * 1024, max_bytes - total + 1))
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return _EMPTY_REVISION
                hasher.update(chunk)
    except OSError:
        return _EMPTY_REVISION
    return "sha256:" + hasher.hexdigest()


def batch_error_payload(
    exc: BaseException,
    *,
    input_filename: str,
    output_filename: str,
    dry_run: bool,
    input_confined: bool = False,
) -> dict[str, Any]:
    """Return a valid batch-result failure when the MCP boundary blocks a write."""

    revision = _bounded_file_revision(input_filename, confined=input_confined)
    return AgentBatchResult(
        ok=False,
        rolled_back=True,
        dry_run=dry_run,
        input_revision=revision,
        document_revision=revision,
        output_filename=output_filename,
        verification_report={
            "schemaVersion": AGENT_BATCH_SCHEMA,
            "catalogHash": catalog_hash(),
            "boundary": "mcp-capability-and-locator",
        },
        error=_agent_error(exc, target="batch"),
    ).to_dict()


class ScopedIdempotencyStore(MutableMapping[str, Any]):
    """Namespace a core caller-owned store inside the server's bounded cache."""

    def __init__(
        self,
        backing: MutableMapping[str, Any],
        namespace: str,
        *,
        family: str = "agent-document",
    ) -> None:
        self._backing = backing
        self._prefix = f"{family}:{namespace}:"

    def _key(self, key: str) -> str:
        return self._prefix + key

    def __getitem__(self, key: str) -> Any:
        return self._backing[self._key(key)]

    def __setitem__(self, key: str, value: Any) -> None:
        self._backing[self._key(key)] = value

    def __delitem__(self, key: str) -> None:
        del self._backing[self._key(key)]

    def __iter__(self) -> Iterator[str]:
        for key in self._backing:
            if key.startswith(self._prefix):
                yield key[len(self._prefix) :]

    def __len__(self) -> int:
        return sum(1 for _ in self)


def _mask_agent_document_runs(document: HwpxAgentDocument) -> None:
    """Mask full untruncated text across all records and sibling runs before projection/querying."""

    from .handlers._shared import _mask_pii_text, _mask_texts_as_one

    records = document._records
    masked_run_paths: set[str] = set()
    for record in document.records:
        if record.kind == "paragraph":
            run_records = [
                records[child_path]
                for child_path in record.child_paths
                if child_path in records and records[child_path].kind == "run"
            ]
            if run_records:
                masked_texts = _mask_texts_as_one(
                    [str(run_rec.search_text or "") for run_rec in run_records]
                )
                for run_rec, masked_text in zip(run_records, masked_texts):
                    run_rec.search_text = masked_text
                    run_rec.summary["text"] = _bounded_text(masked_text)
                    masked_run_paths.add(run_rec.path)
            masked_para = _mask_pii_text(str(record.search_text or ""), True)
            record.search_text = masked_para
            record.summary["text"] = _bounded_text(masked_para)
        elif record.kind == "run":
            if record.path in masked_run_paths:
                continue
            masked_run = _mask_pii_text(str(record.search_text or ""), True)
            record.search_text = masked_run
            record.summary["text"] = _bounded_text(masked_run)
            masked_run_paths.add(record.path)
        else:
            if record.search_text:
                record.search_text = _mask_pii_text(str(record.search_text), True)
            if record.kind in {"cell", "memo", "footnote", "endnote"}:
                record.summary["text"] = _bounded_text(record.search_text)
            elif isinstance(record.summary.get("text"), str):
                record.summary["text"] = _bounded_text(
                    _mask_pii_text(record.summary["text"], True)
                )
            for field in ("caption", "altText", "author"):
                if isinstance(record.summary.get(field), str):
                    record.summary[field] = _mask_pii_text(record.summary[field], True)


def read_document_node(
    filename: str,
    *,
    path: str,
    depth: int,
    child_limit: int,
    expected_revision: str | None,
    mask: bool = False,
) -> dict[str, Any]:
    with HwpxAgentDocument.open(filename) as document:
        if mask:
            _mask_agent_document_runs(document)
        node = document.get(
            path,
            depth=depth,
            child_limit=child_limit,
            expected_revision=expected_revision,
        )
        payload = node.to_dict()
        if mask and node.kind == "text" and "/text[" in node.path:
            parent_path = node.path.rsplit("/text[", 1)[0]
            parent_record = document._records.get(parent_path)
            if parent_record is not None and parent_record.kind == "paragraph":
                from .handlers._shared import _mask_texts_as_one

                full_text = str(parent_record.native.text or "")
                start = int(payload["summary"].get("start", 0))
                end = int(payload["summary"].get("end", len(full_text)))
                masked_parts = _mask_texts_as_one(
                    [full_text[:start], full_text[start:end], full_text[end:]]
                )
                payload["summary"]["text"] = _bounded_text(
                    masked_parts[1], limit=MAX_TEXT_CHARS
                )
        return payload


def query_document_node_records(
    filename: str,
    *,
    selector: str,
    limit: int,
    node_depth: int,
    child_limit: int,
    expected_revision: str | None,
    mask: bool = False,
) -> dict[str, Any]:
    with HwpxAgentDocument.open(filename) as document:
        if mask:
            _mask_agent_document_runs(document)
        return document.query(
            selector,
            limit=limit,
            node_depth=node_depth,
            child_limit=child_limit,
            expected_revision=expected_revision,
        ).to_dict()


def apply_document_command_batch(
    *,
    filename: str,
    output: str,
    commands: list[Mapping[str, Any]],
    expected_revision: str | None,
    idempotency_key: str | None,
    dry_run: bool,
    quality: str | Mapping[str, Any] | None,
    verification_requirements: list[str] | None,
    overwrite: bool,
    idempotency_store: MutableMapping[str, Any],
) -> dict[str, Any]:
    batch = {
        "schemaVersion": AGENT_BATCH_SCHEMA,
        "input": {"filename": filename},
        "output": {"filename": output, "overwrite": overwrite},
        "commands": [dict(command) for command in commands],
        "expectedRevision": expected_revision,
        "idempotencyKey": idempotency_key,
        "dryRun": dry_run,
        "quality": quality,
        "verificationRequirements": list(
            verification_requirements or _DEFAULT_REQUIREMENTS
        ),
    }
    # The MCP caller sends commands, not the batch: a command without its own schemaVersion names no
    # version, and is refused where agent-command v1 and v2 would put it in different places.
    return _apply_document_commands(
        batch,
        idempotency_store=idempotency_store,
        versionless_commands=True,
    ).to_dict()


def dump_blueprint_document(
    *,
    filename: str,
    path: str,
    mode: str,
    expected_revision: str | None,
    output: str | None,
    overwrite: bool,
    include_assets: bool,
    require_replayable: bool,
    include_manifest: bool,
) -> dict[str, Any]:
    result = dump_core_document_blueprint(
        filename,
        path=path,
        mode=mode,
        expected_revision=expected_revision,
        output=output,
        overwrite=overwrite,
        include_assets=include_assets,
        require_replayable=require_replayable,
    )
    return result.to_dict(include_manifest=include_manifest)


def replay_blueprint_document(
    request: Mapping[str, Any],
    *,
    idempotency_store: MutableMapping[str, Any],
) -> dict[str, Any]:
    return replay_core_document_blueprint(
        dict(request),
        idempotency_store=idempotency_store,
    ).to_dict()


def blueprint_replay_error_payload(
    exc: BaseException,
    *,
    request: Mapping[str, Any],
    input_confined: bool = False,
) -> dict[str, Any]:
    target = request.get("target") if isinstance(request.get("target"), Mapping) else {}
    bundle = request.get("bundle") if isinstance(request.get("bundle"), Mapping) else {}
    input_filename = str(target.get("input") or "")
    output_filename = str(target.get("output") or "")
    revision = _bounded_file_revision(input_filename, confined=input_confined)
    blueprint_hash = str(bundle.get("blueprintHash") or "")
    if not blueprint_hash.startswith("sha256:") or len(blueprint_hash) != 71:
        blueprint_hash = "sha256:" + "0" * 64
    return BlueprintReplayResult(
        ok=False,
        rolled_back=True,
        dry_run=bool(request.get("dryRun", False)),
        input_revision=revision,
        document_revision=revision,
        output_filename=output_filename,
        blueprint_hash=blueprint_hash,
        verification_report={
            "schemaVersion": BLUEPRINT_REPLAY_RESULT_SCHEMA,
            "catalogHash": blueprint_catalog_hash(),
            "boundary": "mcp-capability-and-locator",
        },
        error=_agent_error(exc, target="replay"),
    ).to_dict()


def tool_help() -> dict[str, str]:
    """Generate MCP descriptions from the same catalog as ``hwpx help``."""

    selector_examples = ", ".join(_CATALOG["query"]["examples"])
    return {
        "get": (
            "Get one bounded HWPX semantic node by canonical path. "
            f"Shared catalog {catalog_hash()}.\n\n{human_help()}"
        ),
        "query": (
            "Query bounded semantic nodes with selector v1 and return canonical paths. "
            f"Examples: {selector_examples}. Shared catalog {catalog_hash()}."
        ),
        "apply": (
            "Apply one heterogeneous atomic HWPX command batch using only the shared "
            "set/add/remove/move/copy union; all commands commit once or roll back. "
            f"Shared catalog {catalog_hash()}."
        ),
        "dumpBlueprint": (
            "Dump one revision-bound HWPX document/subtree into a validated typed .hwpxbp; "
            "returns bounded manifest/fidelity evidence and never exposes raw XML. "
            f"Shared blueprint catalog {blueprint_catalog_hash()}.\n\n{blueprint_human_help()}"
        ),
        "replayBlueprint": (
            "Atomically replay one validated typed blueprint request with strict dependency mapping, "
            "caller-owned idempotency, one save, rollback, lossless/openSafety evidence, and no session state. "
            f"Shared blueprint catalog {blueprint_catalog_hash()}."
        ),
    }


__all__ = [
    "AgentChildLimit",
    "AgentCommandList",
    "AgentQueryLimit",
    "AgentRevision",
    "AgentSelector",
    "AgentViewDepth",
    "BlueprintMode",
    "BlueprintPath",
    "BlueprintReplayRequest",
    "ScopedIdempotencyStore",
    "apply_document_command_batch",
    "batch_error_payload",
    "blueprint_replay_error_payload",
    "dump_blueprint_document",
    "error_payload",
    "query_document_node_records",
    "read_document_node",
    "replay_blueprint_document",
    "tool_help",
]
