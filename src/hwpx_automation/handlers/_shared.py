# SPDX-License-Identifier: Apache-2.0
"""Shared automation handlers used by the optional MCP adapter."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Literal, cast

from ..office.authoring import (
    inspect_document_authoring_quality as inspect_authoring_document_quality,
)
from hwpx.tools.id_integrity import check_id_integrity

from ..core.document import save_doc
from ..core.transactions import (
    save_document_with_backup,
    save_dry_run,
)
from ..document_state import document_state_payload, revision_mismatch_response
from ..office.compliance import DEFAULT_POLICY, detect_pii, mask_pii, mask_value
from .. import quality as quality_contract
from ..quality_generation import (
    inspect_quality_fallback,
)
from ..storage import (  # noqa: F401 - server.py re-exports it
    build_hwpx_verification_report,
)
from ..utils.helpers import resolve_path
from ..workflow.render_queue import DurableRenderQueue
from ..workflow.render_security import RenderSecurityPolicy
from ..workflow.render_transport import RemoteRenderClientV2
from ..workflow.rendering import NullRenderClientV2, QueueRenderClientV2
from ..runtime_services import RUNTIME_SERVICES


def _package_version(package: str) -> str:
    return quality_contract.package_version(package)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        parsed = float(raw)
    except ValueError:
        return default
    return max(0.1, parsed)


def _idempotency_scope(
    tool_name: str, path: str, idempotency_key: str | None
) -> str | None:
    key = (idempotency_key or "").strip()
    if not key:
        return None
    resolved = str(Path(path).resolve())
    return f"{tool_name}:{resolved}:{key}"


def _idempotency_fingerprint(arguments: dict[str, Any]) -> str:
    return json.dumps(arguments, ensure_ascii=False, sort_keys=True, default=str)


def _idempotency_replay(
    scope: str | None,
    *,
    fingerprint: str,
) -> dict[str, Any] | None:
    if scope is None:
        return None
    cached = RUNTIME_SERVICES.idempotency_cache.get(scope)
    if cached is None:
        return None
    if cached.get("fingerprint") != fingerprint:
        raise ValueError("idempotency_key was reused with different arguments")
    payload = copy.deepcopy(cached["payload"])
    payload["idempotentReplay"] = True
    return payload


def _idempotency_store(
    scope: str | None,
    *,
    fingerprint: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    if scope is None:
        return payload
    stored = copy.deepcopy(payload)
    stored["idempotentReplay"] = False
    RUNTIME_SERVICES.idempotency_cache[scope] = {
        "fingerprint": fingerprint,
        "payload": stored,
    }
    while (
        len(RUNTIME_SERVICES.idempotency_cache)
        > RUNTIME_SERVICES.max_idempotency_cache_entries
    ):
        RUNTIME_SERVICES.idempotency_cache.pop(
            next(iter(RUNTIME_SERVICES.idempotency_cache))
        )
    return copy.deepcopy(stored)


def _normalize_fill_mappings(mappings: dict[str, str]) -> dict[str, str]:
    if not isinstance(mappings, dict):
        raise ValueError(
            "mappings must be an object mapping path strings to text values"
        )
    if not mappings:
        raise ValueError("mappings must not be empty")

    normalized: dict[str, str] = {}
    for path, value in mappings.items():
        if not isinstance(path, str) or not path.strip():
            raise ValueError("mappings keys must be non-empty strings")
        normalized[path] = value if isinstance(value, str) else str(value)
    return normalized


def _decode_image_base64(image_base64: str, image_format: str | None = None) -> bytes:
    from ..office.authoring.builder.core import decode_image_base64

    return decode_image_base64(image_base64, image_format=image_format)


def _id_integrity_payload(doc: Any) -> dict[str, Any]:
    report = check_id_integrity(doc)
    return {
        "ok": report.ok,
        "dangling": [str(item) for item in report.dangling],
        "orphanBinData": [str(item) for item in report.orphan_bin_data],
        "ignored": [str(item) for item in report.ignored],
    }


def _save_doc_verification(
    doc: Any, path: str, *, quality: Any = None
) -> dict[str, Any]:
    """The edit tools' save: the one transaction save (``save_document_with_backup``)."""

    return save_document_with_backup(save_doc, doc, Path(path), quality=quality)


def _with_document_state(result: dict[str, Any], path: str) -> dict[str, Any]:
    payload = dict(result)
    payload.update(document_state_payload(path))
    return payload


def _revision_guard(path: str, expected_revision: str | None) -> dict[str, Any] | None:
    return revision_mismatch_response(path, expected_revision)


def _with_save_verification(
    result: dict[str, Any], verification: dict[str, Any]
) -> dict[str, Any]:
    payload = dict(result)
    payload.setdefault("dryRun", False)
    payload["verificationReport"] = verification
    payload.setdefault("openSafety", verification.get("openSafety"))
    if "visualComplete" in verification:
        payload.setdefault("visualComplete", verification["visualComplete"])
    if "semanticDiff" in verification:
        payload.setdefault("semanticDiff", verification["semanticDiff"])
    if "backup" in verification:
        payload.setdefault("backup", verification["backup"])
    file_path = verification.get("filePath")
    if isinstance(file_path, str):
        payload.update(document_state_payload(file_path))
    return payload


def _with_dry_run_verification(
    result: dict[str, Any], doc: Any, path: str, *, quality: Any = None
) -> dict[str, Any]:
    payload = dict(result)
    dry_run = save_dry_run(doc, path, quality=quality)
    payload.update(dry_run)
    if Path(path).exists():
        payload.update(document_state_payload(path))
    else:
        # A new output (in a folder the real call would create): no document there yet (#246).
        payload.update({"document_revision": None, "documentWarnings": []})
    return payload


def _quality_profile_argument(
    quality_profile: str | dict | None,
    profile: dict | None = None,
) -> str | dict | None:
    """Normalize MCP quality-profile arguments for python-hwpx."""

    if profile:
        merged = dict(profile)
        if quality_profile:
            merged.setdefault("name", quality_profile)
        return merged
    return quality_profile


def _inspect_authoring_quality(
    source: str | Any,
    *,
    document_plan: dict | None,
    quality_profile: str | dict | None = None,
    profile: dict | None = None,
    verify_render: bool = False,
) -> dict:
    if inspect_authoring_document_quality is None:
        raise RuntimeError(
            "installed python-hwpx does not provide document-plan authoring"
        )
    profile_arg = _quality_profile_argument(quality_profile, profile)
    kwargs: dict[str, Any] = {"plan": document_plan}
    if profile_arg is not None:
        kwargs["quality_profile"] = profile_arg
    if verify_render:
        kwargs["verify_render"] = True
    try:
        return inspect_authoring_document_quality(source, **kwargs)
    except TypeError as exc:
        # An older installed python-hwpx may predate verify_render and/or the
        # quality_profile kwarg; retry without the unsupported argument(s).
        if verify_render:
            kwargs.pop("verify_render", None)
            try:
                return inspect_authoring_document_quality(source, **kwargs)
            except TypeError:
                pass
        if profile_arg is not None:
            raise RuntimeError(
                "installed python-hwpx does not support document-plan quality profiles"
            ) from exc
        raise


def _diff_sources(
    *,
    old_filename: str | None = None,
    new_filename: str | None = None,
    old_paragraphs: list[str] | None = None,
    new_paragraphs: list[str] | None = None,
) -> tuple[Any, Any]:
    if old_filename and new_filename:
        return resolve_path(old_filename), resolve_path(new_filename)
    if old_paragraphs is not None and new_paragraphs is not None:
        return old_paragraphs, new_paragraphs
    raise ValueError(
        "provide old_filename/new_filename or old_paragraphs/new_paragraphs"
    )


def _proposal_quality_fallback(path: str) -> dict:
    """Compatibility report when installed python-hwpx lacks proposal presets."""

    report = inspect_quality_fallback(path)
    table_checks = dict(report.get("table_checks") or {})
    table_checks.setdefault(
        "has_budget_table", bool(table_checks.get("has_structured_tables"))
    )
    report["table_checks"] = table_checks
    report["report_version"] = "proposal-quality-v2"
    return report


def _capability_block(tool_surface_skew: bool, surface_details: list[str]) -> dict:
    """Core/automation/plugin capability handshake (plan §2 Phase F).

    Versions + a fingerprint hash + skew. Writes fail closed on a *version* skew
    (the SavePipeline gate would otherwise be unavailable). Tool-surface skew is
    part of the installed capability verdict and is never reported healthy.
    """

    state = quality_contract.capability_state()
    skew = list(state["skew"])
    if tool_surface_skew:
        detail = "; ".join(surface_details) or "ToolSpec mismatch"
        skew.append(f"MCP tool surface skew: {detail}")
    fail_closed = quality_contract.fail_closed_enabled()
    return {
        "handshake": "hwpx.capability.v1",
        "versions": state["versions"],
        "minPythonHwpx": state["minPythonHwpx"],
        "minAutomationVersion": state["minAutomationVersion"],
        # 6.x compatibility alias for existing health consumers.
        "minMcpVersion": state["minMcpVersion"],
        "minSkillVersion": state["minSkillVersion"],
        "savePipelineAvailable": state["savePipelineAvailable"],
        "hash": state["hash"],
        "toolContractHash": state["toolContractHash"],
        "skew": skew,
        "ok": not skew,
        "failClosed": fail_closed,
        "writesBlocked": fail_closed and bool(skew),
        "diagnosis": (
            "Capability handshake OK; general saves use SavePipeline, while guarded "
            "byte-preserving form writers return open-safety receipts."
            if not skew
            else "Capability skew: install the contract-required core/automation/plugin versions and restart the host."
        ),
    }


def _render_client():
    root = os.environ.get("HWPX_RENDER_QUEUE_ROOT")
    remote_url = os.environ.get("HWPX_RENDER_QUEUE_URL")
    secret = os.environ.get("HWPX_RENDER_QUEUE_SECRET")
    if remote_url and secret:
        transport_auth = os.environ.get("HWPX_RENDER_TRANSPORT_AUTH", "mtls")
        ca_file = os.environ.get("HWPX_RENDER_CA_FILE")
        client_certfile = os.environ.get("HWPX_RENDER_CLIENT_CERT_FILE")
        client_keyfile = os.environ.get("HWPX_RENDER_CLIENT_KEY_FILE")
        return RemoteRenderClientV2(
            remote_url,
            secret=secret.encode("utf-8"),
            transport_auth=cast(Literal["mtls", "signed_https"], transport_auth),
            ca_file=Path(ca_file).expanduser().resolve() if ca_file else None,
            client_certfile=Path(client_certfile).expanduser().resolve()
            if client_certfile
            else None,
            client_keyfile=Path(client_keyfile).expanduser().resolve()
            if client_keyfile
            else None,
        )
    if not root or not secret:
        return NullRenderClientV2()
    queue_root = Path(root).expanduser().resolve()
    policy = RenderSecurityPolicy(sandbox_root=queue_root / "sandboxes")
    queue = DurableRenderQueue(queue_root, secret=secret.encode("utf-8"), policy=policy)
    return QueueRenderClientV2(queue, secret=secret.encode("utf-8"))


# The read tools' personal-information masking: one detector, a paragraph's runs masked as one text.


def _mask_pii_text(value: str, mask: bool = True) -> str:
    """Mask machine-set PII (rrn/phone/email/card) in user-facing extract output.

    On by default (safe-by-default per 개인정보 보호법); contextual types stay
    label-gated low-confidence inside ``mask_pii`` so free text isn't over-masked.
    """
    if not mask or not value:
        return value
    return mask_pii(value, DEFAULT_POLICY)


#: Keys whose value is the runs of one paragraph, each a dict with its ``text``
#: (``format.runs`` of ``format_detail``, a note's ``bodySpans``).
_RUN_LIST_KEYS = frozenset({"runs", "bodySpans"})


def _mask_texts_as_one(texts: list[str]) -> list[str]:
    """Mask *texts*, the runs of one paragraph in order, as the one string they make.

    A value written over several runs (part of a phone number in bold) is a value in
    the paragraph and no value in any one run, so masking run by run leaves it readable
    in pieces. The masked value is written in the run it starts in and the runs it runs
    over lose their part of it: joined, the result is the masked paragraph text.
    """
    joined = "".join(texts)
    spans = detect_pii(joined, DEFAULT_POLICY)
    if not spans:
        return list(texts)
    masked: list[str] = []
    offset = 0
    for text in texts:
        start, end = offset, offset + len(text)
        offset = end
        pieces: list[str] = []
        cursor = start
        for span in spans:  # in order, none overlapping
            if span["end"] <= start or span["start"] >= end:
                continue
            pieces.append(joined[cursor : max(cursor, span["start"])])
            if span["start"] >= start:
                pieces.append(mask_value(span["value"], span["type"], DEFAULT_POLICY))
            cursor = min(end, span["end"])
        pieces.append(joined[cursor:end])
        masked.append("".join(pieces))
    return masked


def _is_run_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(run, dict) and isinstance(run.get("text"), str) for run in value)
    )


def _mask_run_list(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    texts = _mask_texts_as_one([run["text"] for run in runs])
    return [
        {
            key: text if key == "text" else _deep_mask_pii(val, True)
            for key, val in run.items()
        }
        for run, text in zip(runs, texts)
    ]


def _deep_mask_pii(obj: Any, mask: bool = True) -> Any:
    """Recursively mask PII in string VALUES of a nested JSON-able structure.

    Dict keys are left untouched; only string values are masked (``mask_pii`` only
    rewrites machine-set PII + label-gated contextual, so normal text is unchanged).
    The runs of a paragraph (``_RUN_LIST_KEYS``) are masked as the paragraph's text,
    not one by one: see :func:`_mask_texts_as_one`.
    """
    if not mask:
        return obj
    if isinstance(obj, str):
        return mask_pii(obj, DEFAULT_POLICY)
    if isinstance(obj, list):
        return [_deep_mask_pii(item, True) for item in obj]
    if isinstance(obj, dict):
        return {
            key: _mask_run_list(val)
            if key in _RUN_LIST_KEYS and _is_run_list(val)
            else _deep_mask_pii(val, True)
            for key, val in obj.items()
        }
    return obj


#: Result keys that hold identifiers, not document text: never masked (a masked revision would
#: no longer match ``expected_revision``).
_UNMASKED_KEYS = frozenset(
    {
        "document_revision",
        "documentRevision",
        "revision",
        "expected_revision",
        "anchor_id",
        "anchorId",
        "filename",
        "filePath",
        "file_path",
        "backup",
        "path",
        "nodeId",
        "node_id",
    }
)


def _is_run_node(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and value.get("kind") == "run"
        and isinstance(value.get("summary"), dict)
        and isinstance(value["summary"].get("text"), str)
    )


def _mask_keyed(item: dict[str, Any], replaced: dict[str, Any]) -> dict[str, Any]:
    """*item* masked key by key: identifier keys kept, *replaced* keys given, the rest masked."""

    return {
        key: val if key in _UNMASKED_KEYS else replaced[key] if key in replaced else mask_read_result(val, True)
        for key, val in item.items()
    }


def _mask_run_list_for_read(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    texts = _mask_texts_as_one([run["text"] for run in runs])
    return [_mask_keyed(run, {"text": text}) for run, text in zip(runs, texts)]


def _run_parent_key(item: dict[str, Any]) -> str | None:
    path = item.get("path")
    if isinstance(path, str) and "/run[" in path:
        return path.rsplit("/run[", 1)[0]
    summary = item.get("summary")
    if isinstance(summary, dict):
        place = summary.get("place")
        if isinstance(place, dict) and isinstance(place.get("paragraph"), str):
            return place["paragraph"]
    return None


def _mask_children_nodes(children: list[Any]) -> list[Any]:
    """Mask a node list; each stretch of sibling run nodes is masked as one paragraph text (split-run PII)."""

    out: list[Any] = []
    index = 0
    while index < len(children):
        if not _is_run_node(children[index]):
            out.append(mask_read_result(children[index], True))
            index += 1
            continue
        parent_key = _run_parent_key(children[index])
        end = index + 1
        while (
            end < len(children)
            and _is_run_node(children[end])
            and _run_parent_key(children[end]) == parent_key
        ):
            end += 1
        group = children[index:end]
        texts = _mask_texts_as_one([item["summary"]["text"] for item in group])
        out.extend(
            _mask_keyed(item, {"summary": _mask_keyed(item["summary"], {"text": text})})
            for item, text in zip(group, texts)
        )
        index = end
    return out


def mask_read_result(result: Any, mask: bool) -> Any:
    """The one masking step of the read tools' ``mask`` argument (#248).

    With *mask* every string value of *result* goes through the same detector as the extract
    tools (:func:`_deep_mask_pii`: a paragraph's runs are masked as one text), except the
    identifier keys in :data:`_UNMASKED_KEYS`. Without it *result* is returned as it is.
    """

    if not mask:
        return result
    if isinstance(result, dict):
        masked_dict: dict[Any, Any] = {}
        for key, value in result.items():
            if key in _UNMASKED_KEYS:
                masked_dict[key] = value
            elif key in _RUN_LIST_KEYS and _is_run_list(value):
                masked_dict[key] = _mask_run_list_for_read(value)
            elif (
                key in {"children", "nodes"}
                and isinstance(value, list)
                and any(_is_run_node(item) for item in value)
            ):
                masked_dict[key] = _mask_children_nodes(value)
            else:
                masked_dict[key] = mask_read_result(value, True)
        return masked_dict
    if isinstance(result, list):
        return [mask_read_result(item, True) for item in result]
    return _deep_mask_pii(result, True)


__all__ = [
    "_deep_mask_pii",
    "_mask_pii_text",
    "_mask_texts_as_one",
    "mask_read_result",
    "_revision_guard",
    "_save_doc_verification",
    "_with_document_state",
    "_with_dry_run_verification",
    "_with_save_verification",
    "_env_float",
    "_capability_block",
    "_decode_image_base64",
    "_diff_sources",
    "_id_integrity_payload",
    "_idempotency_fingerprint",
    "_idempotency_replay",
    "_idempotency_scope",
    "_idempotency_store",
    "_inspect_authoring_quality",
    "_normalize_fill_mappings",
    "_package_version",
    "_proposal_quality_fallback",
    "_quality_profile_argument",
    "_render_client",
]
