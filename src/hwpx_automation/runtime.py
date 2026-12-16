# SPDX-License-Identifier: Apache-2.0
"""FastMCP runtime adapter for the canonical automation application."""

from __future__ import annotations

import json
import re
import zipfile
from typing import Any, cast

import mcp.types as mcp_types
from mcp.server.fastmcp import FastMCP

from hwpx_automation.office.agent import AgentContractError
from hwpx_automation.office.agent.model import ERROR_CODES as AGENT_ERROR_CODES
from hwpx_automation.office.agent.model import RECOVERABILITY

from . import __version__
from . import quality as quality_contract
from .configuration import env_value, masking_for_call
from .errors import (
    CORE_SAVE_REFUSALS,
    HwpDocumentError,
    build_error_payload,
    core_save_refusal_payload,
    hwp5_error_payload,
    mcp_code_for_error,
    refusal_details,
)
from .fastmcp_adapter import configure_runtime
from .hwpx_ops import HwpxOperationError
from .network_policy import NetworkPolicyError
from .masking import masking
from .runtime_services import RUNTIME_SERVICES
from .tool_bindings import TOOL_BINDINGS
from .tool_paths import check_path_arguments
from .tool_contract import (
    register_fastmcp_tools,
)
from .workspace import (
    WorkspaceConfigurationError,
    WorkspacePathError,
    WorkspaceResolver,
    active_workspace_resolver,
)


def _error_data(
    payload: dict[str, Any],
    *,
    tool_name: str | None = None,
    extra_data: dict | None = None,
) -> mcp_types.ErrorData:
    error_code = str(payload["code"])
    data: dict[str, object] = {
        "errorCode": error_code,
        "error": payload,
    }
    if tool_name is not None:
        data["tool"] = tool_name
    if extra_data:
        data.update(extra_data)
    return mcp_types.ErrorData(
        code=mcp_code_for_error(error_code),
        message=f"{error_code}: {payload['message']}",
        data=data,
    )


def _first_text_content(content: object) -> str | None:
    if not isinstance(content, list):
        return None
    for item in content:
        text = getattr(item, "text", None)
        if isinstance(text, str):
            stripped = text.strip()
            if stripped:
                return stripped
        if isinstance(item, dict):
            value = item.get("text")
            if isinstance(value, str):
                stripped = value.strip()
                if stripped:
                    return stripped
    return None


def _exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = exc
    while current is not None and current not in chain:
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


# A byte-preserving write keeps the output's bytes from before in a sidecar beside it and removes
# it when the call ends. When one stays, the write says so (mixed_form: the receipt's
# rollbackPreservation.recoveryCopy, or hwpx_recovery_copy on the raised error); the client is told
# the file's name and why, never its folder.
_RECOVERY_COPY_NAME = re.compile(r"\.hwpx-mixed-form-recovery-[0-9a-f]{12}-[0-9a-f]{32}")
_RECOVERY_COPY_MESSAGES = {
    "output-changed": (
        "문서가 호출 전과 같지 않거나 같은지 확인하지 못했습니다. 호출 전 문서의 사본이 "
        "같은 폴더에 `{name}`(으)로 남아 있습니다."
    ),
    "not-removed": (
        "호출 전 문서의 임시 사본 `{name}`을(를) 지우지 못해 같은 폴더에 남아 있습니다. "
        "문서는 호출 전 그대로이며 그 파일은 지워도 됩니다."
    ),
}


def _recovery_copy_note(value: object) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    filename, reason = value.get("filename"), value.get("reason")
    if (
        isinstance(filename, str)
        and _RECOVERY_COPY_NAME.fullmatch(filename)
        and reason in _RECOVERY_COPY_MESSAGES
    ):
        return {"filename": filename, "reason": str(reason)}
    return None


def _recovery_copy_of_error(exc: BaseException | None) -> dict[str, str] | None:
    for item in _exception_chain(exc) if exc is not None else ():
        note = _recovery_copy_note(getattr(item, "hwpx_recovery_copy", None))
        if note is not None:
            return note
    return None


def _recovery_copy_of_result(payload: object) -> dict[str, str] | None:
    receipt = payload.get("verificationReceipt") if isinstance(payload, dict) else None
    preservation = receipt.get("rollbackPreservation") if isinstance(receipt, dict) else None
    return _recovery_copy_note(
        preservation.get("recoveryCopy") if isinstance(preservation, dict) else None
    )


def _with_recovery_copy(
    payload: dict[str, Any], note: dict[str, str] | None
) -> dict[str, Any]:
    """The error payload, also naming a recovery copy that outlived the failed call."""

    if note is None:
        return payload
    told = dict(payload)
    told["details"] = {**(payload.get("details") or {}), "recoveryCopy": note}
    told["message"] = (
        f"{payload['message']} "
        + _RECOVERY_COPY_MESSAGES[note["reason"]].format(name=note["filename"])
    )
    return told


def _document_error_payload(item: BaseException) -> dict[str, Any] | None:
    """The payload for an operation, ``.hwp`` or non-package failure; else None."""

    if isinstance(item, HwpxOperationError):
        # A save python-hwpx refused, wrapped by the save service: its message carries the target's
        # absolute path and the engine's text (entry names). The client gets the fixed message.
        core_code = item.details.get("coreCode") if isinstance(item.details, dict) else None
        if isinstance(core_code, str) and core_code in CORE_SAVE_REFUSALS:
            return build_error_payload(
                code="DOCUMENT_SAVE_FAILED",
                message=CORE_SAVE_REFUSALS[core_code],
                details={"coreCode": core_code},
            )
    if isinstance(item, (HwpxOperationError, HwpDocumentError)):
        return item.to_payload()
    hwp5_payload = hwp5_error_payload(item)
    if hwp5_payload is not None:
        return hwp5_payload
    refusal_payload = core_save_refusal_payload(item)
    if refusal_payload is not None:
        return refusal_payload
    if isinstance(item, zipfile.BadZipFile):
        return build_error_payload(
            code="HWPX_PACKAGE_REQUIRED",
            message="이 도구는 HWPX 패키지(ZIP)를 읽는데, 대상 파일은 HWPX 패키지가 아닙니다.",
        )
    return None


def _classified_error_payload(exc: BaseException | None) -> dict[str, Any]:
    if exc is not None:
        for item in _exception_chain(exc):
            document_payload = _document_error_payload(item)
            if document_payload is not None:
                return document_payload
            if isinstance(item, AgentContractError):
                return build_error_payload(
                    code=item.code,
                    message="문서 에이전트 계약을 안전하게 해석할 수 없습니다.",
                )
            if isinstance(item, WorkspacePathError):
                message = (
                    "대화에 업로드된 파일의 내부 경로는 로컬 MCP 서버에서 접근할 수 없습니다."
                    if item.code == "CLIENT_UPLOAD_PATH_UNAVAILABLE"
                    else "요청한 경로가 허용된 HWPX 작업공간 경계를 벗어났습니다."
                )
                return build_error_payload(
                    code=item.code,
                    message=message,
                    details=item.safe_details(),
                )
            if isinstance(item, WorkspaceConfigurationError):
                return build_error_payload(
                    code=item.code,
                    message="HWPX 작업공간 루트 구성이 유효하지 않습니다.",
                )
            if isinstance(item, NetworkPolicyError):
                return build_error_payload(
                    code=item.code,
                    message="기본 네트워크 정책이 요청한 대상을 차단했습니다.",
                    details=item.safe_details(),
                )
            if isinstance(item, FileNotFoundError):
                return build_error_payload(
                    code="DOCUMENT_NOT_FOUND",
                    message="요청한 문서를 허용된 작업공간에서 찾을 수 없습니다.",
                )
            if isinstance(item, PermissionError):
                return build_error_payload(
                    code="PERMISSION_DENIED",
                    message="요청한 문서에 접근할 권한이 없습니다.",
                )
            if isinstance(item, ValueError):
                return build_error_payload(
                    code="INVALID_ARGUMENT",
                    message="도구 인자가 스키마 또는 값 제약을 만족하지 않습니다.",
                )
    return build_error_payload(
        code="TOOL_EXECUTION_FAILED",
        message="도구 실행이 안전하게 완료되지 않았습니다.",
    )


def _gate_or_plain_error(
    tool_name: str,
    *,
    exc: BaseException | None = None,
) -> mcp_types.ErrorData:
    """Rebuild a structured gate/skew error from the stash, else a plain error."""

    gate = quality_contract.take_last_gate_error()
    if isinstance(gate, quality_contract.CapabilitySkewError):
        return _error_data(
            build_error_payload(
                code=gate.code,
                message="설치된 core/automation/plugin 기능 계약이 일치하지 않아 쓰기를 차단했습니다.",
                details={"capability": gate.state},
            ),
            tool_name=tool_name,
            extra_data={"errorCode": gate.code, "capability": gate.state},
        )
    if isinstance(gate, quality_contract.QualityGateError):
        return _error_data(
            build_error_payload(
                code=gate.code,
                message="문서 품질 게이트가 출력을 거부했습니다.",
                details={"visualComplete": gate.block},
                retryable=True,
            ),
            tool_name=tool_name,
            extra_data={
                "errorCode": gate.code,
                "visualComplete": gate.block,
                "suggestedRetry": gate.block.get("suggestedRetry"),
            },
        )
    return _error_data(
        _with_recovery_copy(_classified_error_payload(exc), _recovery_copy_of_error(exc)),
        tool_name=tool_name,
    )


def _failure_code_from_payload(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    failed = payload.get("ok") is False or payload.get("success") is False
    failed = failed or payload.get("isError") is True
    if not failed:
        return None
    candidates: list[object] = [payload.get("errorCode"), payload.get("code")]
    nested_error = payload.get("error")
    if isinstance(nested_error, dict):
        candidates.extend([nested_error.get("errorCode"), nested_error.get("code")])
    nested_errors = payload.get("errors")
    if (
        isinstance(nested_errors, list)
        and nested_errors
        and isinstance(nested_errors[0], dict)
    ):
        candidates.extend(
            [nested_errors[0].get("errorCode"), nested_errors[0].get("code")]
        )
    for candidate in candidates:
        if isinstance(candidate, str) and candidate in AGENT_ERROR_CODES:
            return candidate
        if isinstance(candidate, str) and re.fullmatch(
            r"[A-Z][A-Z0-9_]{2,63}", candidate
        ):
            return candidate
    return "TOOL_EXECUTION_FAILED"


def _plan_step_save_refusal(payload: object) -> dict[str, Any] | None:
    """The error for an edit-plan report (``hwpx.plan-report/v1``) whose failed step python-hwpx
    refused as a save refusal (``CORE_SAVE_REFUSALS``): the same DOCUMENT_SAVE_FAILED the step's own
    tool gives, with the engine code and the failed step id. None for any other payload."""

    if not isinstance(payload, dict) or payload.get("ok") is not False:
        return None
    if payload.get("schemaVersion") != "hwpx.plan-report/v1":
        return None  # another tool's failure keeps the code it gave
    failed_step = payload.get("failedStepId")
    steps = payload.get("steps")
    if not isinstance(failed_step, str) or not isinstance(steps, list):
        return None
    for step in steps:
        if not isinstance(step, dict) or step.get("stepId") != failed_step or step.get("status") != "failed":
            continue
        error = step.get("error")
        structured = error.get("structured") if isinstance(error, dict) else None
        core_code = structured.get("code") if isinstance(structured, dict) else None
        if isinstance(core_code, str) and core_code in CORE_SAVE_REFUSALS:
            details: dict[str, Any] = {"coreCode": core_code}
            if re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", failed_step):
                details["failedStepId"] = failed_step
            return build_error_payload(
                code="DOCUMENT_SAVE_FAILED",
                message=CORE_SAVE_REFUSALS[core_code],
                details=details,
            )
    return None


def _result_failure_error(
    tool_name: str, payload: object
) -> mcp_types.ErrorData | None:
    error_code = _failure_code_from_payload(payload)
    if error_code is None:
        return None
    plan_refusal = _plan_step_save_refusal(payload)
    if plan_refusal is not None:
        return _error_data(plan_refusal, tool_name=tool_name)
    gate_error = _gate_or_plain_error(tool_name)
    if cast(dict[str, Any], gate_error.data).get("errorCode") != "TOOL_EXECUTION_FAILED":
        return gate_error
    agent_error = payload.get("error") if isinstance(payload, dict) else None
    # The tool's own code, failed step and reason reach the agent (#246).
    details: dict[str, Any] = refusal_details(payload)
    retryable = False
    suggestion = None
    if error_code in AGENT_ERROR_CODES and isinstance(agent_error, dict):
        target = agent_error.get("target")
        if isinstance(target, str) and re.fullmatch(r"(?:batch\.[A-Za-z][A-Za-z0-9]*|/[A-Za-z0-9_\[\]/.-]{1,200})", target):
            details["target"] = target
        recoverability = agent_error.get("recoverability")
        if recoverability in RECOVERABILITY:
            details["recoverability"] = recoverability
        retryable = details.get("recoverability") == "retryable"
        value = agent_error.get("suggestion")
        if isinstance(value, str) and len(value) <= 512 and "/Users/" not in value and "\\" not in value:
            suggestion = value
    return _error_data(
        _with_recovery_copy(
            build_error_payload(
                code=error_code,
                message="도구가 요청을 안전하게 완료하지 못했습니다.",
                details=details or None,
                retryable=retryable,
                suggestion=suggestion,
            ),
            _recovery_copy_of_result(payload),
        ),
        tool_name=tool_name,
    )


def _mirrors_result(text_value: Any, structured: Any) -> bool:
    """FastMCP may omit null object fields, including inside arrays."""
    if isinstance(text_value, dict) and isinstance(structured, dict):
        return text_value.keys() <= structured.keys() and all(
            _mirrors_result(text_value.get(key), value) for key, value in structured.items()
        )
    if isinstance(text_value, list) and isinstance(structured, list):
        return len(text_value) == len(structured) and all(
            _mirrors_result(a, b) for a, b in zip(text_value, structured)
        )
    return type(text_value) is type(structured) and text_value == structured


def _structured_with_warnings(
    result: mcp_types.CallToolResult, lines: list[str]
) -> mcp_types.CallToolResult:
    structured = result.structuredContent
    content = list(result.content)
    if isinstance(structured, dict):
        updated = quality_contract.attach_tool_warnings(structured, lines)
        if updated is structured:
            return result
        # FastMCP can omit optional nulls from the text mirror of a typed
        # result. Keep those omissions and any independent text blocks intact.
        for index, item in enumerate(content):
            if not isinstance(item, mcp_types.TextContent):
                continue
            try:
                mirror = json.loads(item.text)
                if not isinstance(mirror, dict) or not _mirrors_result(mirror, structured):
                    continue
            except (ValueError, RecursionError):
                continue
            body = quality_contract.attach_tool_warnings(mirror, lines)
            content[index] = item.model_copy(update={"text": json.dumps(body, ensure_ascii=False, indent=2)})
        return result.model_copy(update={"structuredContent": updated, "content": content})
    if not lines:
        return result
    content.append(
        mcp_types.TextContent(type="text", text=json.dumps({"warnings": lines}, ensure_ascii=False))
    )
    return result.model_copy(update={"content": content})


def _with_tool_warnings(response: Any, lines: list[str]) -> Any:
    """The call's response carrying the warnings python-hwpx raised while the tool ran (#244)."""

    if isinstance(response, mcp_types.ErrorData):
        if not lines:
            return response
        data = dict(response.data) if isinstance(response.data, dict) else {}
        data["warnings"] = list(lines)
        return response.model_copy(update={"data": data})
    root = getattr(response, "root", None)
    if isinstance(root, mcp_types.CallToolResult) and not root.isError:
        updated = _structured_with_warnings(root, lines)
        return response if updated is root else mcp_types.ServerResult(updated)
    return response


async def _strict_call_tool_handler(req: mcp_types.CallToolRequest):
    """The one gate every MCP tool call passes: python-hwpx's warnings ride on the result."""

    # Whether the call is served masked is the dispatch's to keep: every text the handler cuts short is
    # masked before the cut (masked_cut), and the whole result is masked once more on the way out.
    masked = masking_for_call(req.params.arguments)
    with masking(masked):
        with quality_contract.capture_tool_warnings() as caught:
            response = await _call_tool_strictly(req)
    if masked:
        response = _masked_response(response)
    return _with_tool_warnings(response, quality_contract.tool_warning_lines(caught))


async def _call_tool_strictly(req: mcp_types.CallToolRequest):
    # Every read of the gate error (the error paths and the embedded-failure check on a
    # structured result) happens inside this call's own error slot.
    with quality_contract.gate_error_scope():
        return await _call_tool_in_scope(req)


async def _call_tool_in_scope(req: mcp_types.CallToolRequest):
    tool_name = req.params.name
    arguments = req.params.arguments or {}
    try:
        resolver = WorkspaceResolver.from_environment()
        with active_workspace_resolver(resolver):
            # Every path the call names lies inside the workspace before the tool runs (tool_paths).
            check_path_arguments(tool_name, arguments, resolver)
            result = await RUNTIME_SERVICES.require_mcp().call_tool(tool_name, arguments)
    except Exception as exc:
        # FastMCP wraps a tool's exception in ToolError, so the structured gate/
        # skew error never matches a specific `except` here — recover it from the
        # stash the exception left on construction (plan §2 Phase F).
        return _gate_or_plain_error(tool_name, exc=exc)

    if isinstance(result, mcp_types.CreateTaskResult):
        return mcp_types.ServerResult(result)

    if isinstance(result, mcp_types.CallToolResult):
        if bool(result.isError):
            return _gate_or_plain_error(tool_name)
        embedded_failure = _result_failure_error(tool_name, result.structuredContent)
        if embedded_failure is not None:
            return embedded_failure
        return mcp_types.ServerResult(result)

    if isinstance(result, tuple) and len(result) == 2:
        unstructured_content = list(result[0])
        structured_content = result[1]
    elif isinstance(result, dict):
        structured_content = result
        unstructured_content = [
            mcp_types.TextContent(
                type="text", text=json.dumps(result, ensure_ascii=False, indent=2)
            )
        ]
    elif isinstance(result, str):
        structured_content = None
        unstructured_content = [mcp_types.TextContent(type="text", text=result)]
    elif hasattr(result, "__iter__"):
        structured_content = None
        unstructured_content = list(result)
    else:
        return _error_data(
            build_error_payload(
                code="TOOL_EXECUTION_FAILED",
                message="도구가 지원되지 않는 결과 형식을 반환했습니다.",
                details={"resultType": type(result).__name__},
            ),
            tool_name=tool_name,
        )

    embedded_failure = _result_failure_error(tool_name, structured_content)
    if embedded_failure is not None:
        return embedded_failure

    return mcp_types.ServerResult(
        mcp_types.CallToolResult(
            content=cast(list[mcp_types.ContentBlock], unstructured_content),
            structuredContent=cast(dict[str, Any] | None, structured_content),
            isError=False,
        )
    )


def _masked_response(response: Any) -> Any:
    """*response* with a successful result masked whole (:func:`_masked_output`); errors are already public."""

    root = getattr(response, "root", None)
    if not isinstance(root, mcp_types.CallToolResult) or root.isError:
        return response
    structured, content = _masked_output(root.structuredContent, list(root.content))
    return mcp_types.ServerResult(root.model_copy(update={"structuredContent": structured, "content": content}))


def _masked_output(structured: Any, content: list[Any]) -> tuple[Any, list[Any]]:
    """The whole result of a call that asked for masking, through the read tools' one masking step
    (:func:`~hwpx_automation.handlers._shared.mask_read_result`): the structured content and each text
    block, so a value a handler did not mask itself is masked here. Masking twice changes nothing."""

    from .handlers._shared import mask_read_result
    from .office.compliance.pii import DEFAULT_POLICY, mask_pii

    masked_structured = mask_read_result(structured, True) if structured is not None else None
    blocks: list[Any] = []
    for block in content:
        if isinstance(block, mcp_types.TextContent):
            try:
                parsed = json.loads(block.text)
            except ValueError:
                parsed = None
            if parsed is not None and parsed == structured:
                text = json.dumps(masked_structured, ensure_ascii=False, indent=2)
            elif isinstance(parsed, (dict, list)):
                text = json.dumps(mask_read_result(parsed, True), ensure_ascii=False, indent=2)
            else:
                text = mask_pii(block.text, DEFAULT_POLICY)
            block = block.model_copy(update={"text": text})
        blocks.append(block)
    return masked_structured, blocks


def _advanced_enabled() -> bool:
    return env_value("ADVANCED", "0") == "1"


def _compose_runtime(*, advanced: bool, replace: bool) -> tuple[FastMCP, Any]:
    composed = FastMCP("python-hwpx-automation")
    if replace:
        RUNTIME_SERVICES.reconfigure_runtime(
            mcp=composed,
            active_advanced=advanced,
            tool_bindings=TOOL_BINDINGS,
        )
    else:
        RUNTIME_SERVICES.configure_runtime(
            mcp=composed,
            active_advanced=advanced,
            tool_bindings=TOOL_BINDINGS,
        )
    configure_runtime(composed, __version__, _strict_call_tool_handler)
    registry = register_fastmcp_tools(composed, TOOL_BINDINGS, advanced=advanced)
    from .resources import register_canonical_resources

    register_canonical_resources(composed)
    RUNTIME_SERVICES.install_registry(registry)
    return composed, registry


def refresh_runtime_for_environment() -> None:
    """Recompose only when the released import-time profile flag changed."""

    global ACTIVE_ADVANCED, TOOL_REGISTRY, mcp
    requested = _advanced_enabled()
    if requested == ACTIVE_ADVANCED:
        return
    mcp, TOOL_REGISTRY = _compose_runtime(advanced=requested, replace=True)
    ACTIVE_ADVANCED = requested


ACTIVE_ADVANCED = _advanced_enabled()
mcp, TOOL_REGISTRY = _compose_runtime(
    advanced=ACTIVE_ADVANCED,
    replace=RUNTIME_SERVICES.mcp is not None,
)


__all__ = [
    "ACTIVE_ADVANCED",
    "TOOL_REGISTRY",
    "mcp",
    "refresh_runtime_for_environment",
    "_strict_call_tool_handler",
]
