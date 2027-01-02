# SPDX-License-Identifier: Apache-2.0
"""공통 에러 모델과 MCP 에러 변환 유틸리티."""

from __future__ import annotations

import re
from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

ErrorCategory = Literal[
    "validation",
    "permission",
    "not_found",
    "capability",
    "document",
    "network",
    "internal",
]


class CommonErrorModel(BaseModel):
    """클라이언트가 일관되게 처리할 수 있는 공통 에러 페이로드."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    schema_version: Literal["hwpx.mcp-error/v1"] = Field(
        default="hwpx.mcp-error/v1", alias="schemaVersion"
    )
    code: str
    category: ErrorCategory
    message: str
    retryable: bool = False
    details: Optional[Dict[str, Any]] = None
    hint: Optional[str] = None
    suggestion: Optional[str] = None


ERROR_CODE_TO_MCP_CODE: dict[str, int] = {
    "CLIENT_UPLOAD_PATH_UNAVAILABLE": -32602,
    "DOCUMENT_NOT_FOUND": -32044,
    "PERMISSION_DENIED": -32043,
    "TABLE_INDEX_OUT_OF_RANGE": -32042,
    "PARAGRAPH_INDEX_OUT_OF_RANGE": -32042,
    "PIPELINE_ERROR": -32041,
    "WORKSPACE_OUTSIDE_ROOT": -32043,
    "WORKSPACE_SYMLINK_ESCAPE": -32043,
    "WORKSPACE_ROOT_INVALID": -32043,
    "WORKSPACE_PATH_INVALID": -32602,
    "INVALID_ARGUMENT": -32602,
    "MAIL_MERGE_FILENAME_COLLISION": -32602,
    "NETWORK_DESTINATION_DENIED": -32040,
}


DEFAULT_MCP_ERROR_CODE = -32000


DEFAULT_ERROR_SUGGESTIONS: dict[str, str] = {
    "AMBIGUOUS_TARGET": "검색 조건을 더 구체화하거나 limit=1로 미리보기를 다시 생성하세요.",
    "BYTE_PATCH_OPEN_SAFETY_FAILED": "반환된 openSafety 진단을 확인하고 일반 저장/복구 경로로 다시 생성하세요.",
    "CAPABILITY_SKEW": "core/automation/plugin ToolSpec 계약 불일치로 쓰기가 차단되었습니다. mcp_server_health의 최소 버전과 contract hash에 맞춰 다시 설치한 뒤 호스트를 재시작하세요.",
    "CLIENT_UPLOAD_PATH_UNAVAILABLE": "대화에 업로드된 파일의 내부 경로는 로컬 MCP 서버에서 읽을 수 없습니다. 파일을 PC에 저장한 뒤 실제 로컬 경로를 전달하세요.",
    "FIELD_OVERFLOW": "값이 칸에 넘칩니다. fitPolicy(mode=wrap_then_shrink/shrink/truncate_with_report) 또는 overflow=warn으로 다시 채우거나 값을 줄이세요. details.visualComplete.suggestedRetry 참고.",
    "STALE_LINESEG_DETECTED": "오래된 lineseg 레이아웃 캐시가 남았습니다. 해당 문단을 다시 편집해 캐시를 무효화한 뒤 저장하세요.",
    "VISUAL_COMPLETE_FAILED": "한컴 렌더에서 겹침/넘침 등 시각 결함이 감지되었습니다. details.visualComplete를 확인하고 수정 후 다시 저장하세요.",
    "REQUIRED_FIELD_MISSING": "필수 폼 필드가 비어 있습니다. 값을 채운 뒤 다시 저장하세요.",
    "TABLE_STRUCTURE_INVALID": "표 구조가 한컴 필수 요소를 누락했습니다. repair_hwpx로 복구하거나 표를 다시 생성하세요.",
    "BYTE_PATCH_UNAVAILABLE": "설치된 python-hwpx 버전을 확인한 뒤 플러그인을 다시 설치하거나 일반 편집 도구를 사용하세요.",
    "CONFLICTING_TARGETS": "동일 범위를 겹쳐 수정하지 않도록 edit 목록을 분리해 다시 실행하세요.",
    "DOCUMENT_LOCATOR_REQUIRED": "path 또는 handleId 중 하나를 지정한 뒤 같은 작업을 다시 호출하세요.",
    "DOCUMENT_NOT_FOUND": "문서 경로가 허용된 workspace root 안에 존재하는지 확인하고 절대/상대 경로를 다시 전달하세요.",
    "DOCUMENT_OPEN_FAILED": "파일이 유효한 HWPX인지 확인하고 repair_hwpx로 복구한 뒤 다시 여세요.",
    "DOCUMENT_SAVE_FAILED": "출력 경로의 쓰기 권한과 남은 디스크 공간을 확인한 뒤 다시 저장하세요.",
    "EMPTY_MATCH": "찾을 텍스트나 앵커 조건을 실제 문서 내용에 맞게 수정하세요.",
    "HWP_CONVERSION_FAILED": "원본 HWP가 손상되지 않았는지 확인하고 변환 로그의 원인을 기준으로 다시 시도하세요.",
    "HWP_TEXT_EXTRACT_FAILED": "HWP 파일을 다른 뷰어에서 열어 유효성을 확인한 뒤 텍스트 추출을 다시 실행하세요.",
    "HWPX_PACKAGE_REQUIRED": ".hwp는 읽기만 합니다. copy_document로 .hwpx 사본을 만들어(destination을 .hwpx 경로로) 그 사본에 이 도구를 쓰고, 결과도 .hwpx로 내세요. 원본 .hwp는 그대로 둡니다. .hwp 파일이 꼭 필요하면 결과 .hwpx를 한/글에서 열어 .hwp로 저장하세요.",
    "IDEMPOTENT_REPLAY": "이미 적용된 planId입니다. 최신 preview/plan을 새로 만든 뒤 apply를 다시 호출하세요.",
    "MAIL_MERGE_FILENAME_COLLISION": "filename_pattern에 행마다 다른 값을 넣어 다시 호출하세요(예: {index:03d}_{name}.hwpx). 같은 파일로 풀린 이름과 행 번호는 details.collisions에 있습니다. 이번 호출은 아무 파일도 만들지 않았습니다.",
    "OUTPUT_ALREADY_EXISTS": "이 도구는 새 파일만 만듭니다. 없는 파일 이름을 출력으로 주세요. 이미 있던 파일(details.path)은 바뀌지 않았습니다.",
    "UNDO_BACKUP_STALE": "details.reason이 까닭입니다. no_record: 그 .bak은 이 프로그램의 직전 쓰기가 남긴 것이 아닙니다. backup_changed: .bak이 그 뒤에 바뀌었습니다. document_changed: 문서가 .bak을 남기지 않은 다른 쓰기(다른 프로그램 등)로 바뀌었습니다. 문서와 .bak은 그대로이니, 필요하면 .bak(또는 .bak.1 ...)을 직접 열어 비교한 뒤 copy_document로 되살리세요.",
    "MAIL_MERGE_PARTIAL_WRITE": "모든 문서를 만들고 검사한 뒤 쓰다가 도중에 멈췄습니다. 이번 실행이 쓴 파일은 details.written, 이미 있던 파일을 바꾼 것은 details.replaced(<이름>.bak에 옛 파일)입니다. 디스크 공간·파일 잠금을 확인한 뒤 같은 호출을 다시 하면 처음부터 다시 씁니다.",
    "MEMO_NOT_FOUND": "list_memos 또는 문서 리소스에서 memoId를 다시 확인한 뒤 호출하세요.",
    "MISSING_NODE": "대상 섹션, 문단, 표, 셀이 아직 존재하는지 조회한 뒤 새 앵커로 다시 실행하세요.",
    "PARAGRAPH_INDEX_OUT_OF_RANGE": "list_paragraphs 결과의 paragraphIndex 범위 안에서 다시 선택하세요.",
    "PERMISSION_DENIED": "허용된 workspace root와 파일 권한을 확인하고 쓰기 가능한 위치를 사용하세요.",
    "PIPELINE_ERROR": "details.pipelineCode와 hint를 확인한 뒤 preview부터 다시 생성하세요.",
    "PLAN_RECORD_MISSING": "preview_edit 또는 plan_edit으로 planId를 새로 발급받은 뒤 apply를 다시 호출하세요.",
    "PREVIEW_REQUIRED": "preview_edit으로 변경 내용을 확인한 뒤 반환된 planId로 apply_edit을 호출하세요.",
    "HWP_DOCUMENT_UNREADABLE": "한/글에서 문서를 열어 다시 저장한 뒤 사용하세요. details.hwp5Code가 원인입니다.",
    "HWP_ENCRYPTED_DOCUMENT": "한/글에서 문서 암호·배포용 보호를 풀고 다시 저장한 뒤 사용하세요. DRM 문서는 열 수 없습니다.",
    "HWP_WRITE_UNSUPPORTED": "HWP 5.0으로 쓸 수 없는 내용이 있습니다. 출력 경로를 .hwpx로 지정해 저장하세요.",
    "HWP_OVERWRITE_EXISTING": "이미 있는 .hwp 파일은 덮어쓰지 않습니다. 새 .hwp 파일 이름으로 쓰거나(실험 기능) .hwpx로 저장하세요. 원본 .hwp를 고치려면 copy_document로 .hwpx 사본(예: 같은 이름의 .hwpx, details.hwpxCopy)을 만들어 그 사본을 고치세요. .hwp는 읽기만 합니다.",
    "HWP_WRITE_LOSSY_SOURCE": "출력 경로를 .hwpx로 지정해 저장하세요. 원본 .hwp에서 옮기지 못한 내용(details.hwpConversion)은 원본에만 남아 있으니 한/글에서 원본과 비교해 확인하세요.",
    "READ_ONLY_HWP_DOCUMENT": "python-hwpx 6.6.0 이상을 설치하면 .hwp 문서를 열어 읽고, .hwpx 사본으로 고칠 수 있습니다.",
    "RENDER_PREVIEW_INVALID_MODE": "mode는 'pages' 또는 'long'으로 지정한 뒤 다시 실행하세요.",
    "RENDER_PREVIEW_INVALID_SCREENSHOT_MODE": "screenshot은 'auto', 'require', 'off' 중 하나로 지정하세요.",
    "RENDER_PREVIEW_UNAVAILABLE": "matching python-hwpx 버전을 설치하고 MCP 서버를 새로 시작한 뒤 다시 실행하세요.",
    "RANGE_OUT_OF_BOUNDS": "문단/문자 범위를 최신 문서 기준으로 다시 계산한 뒤 실행하세요.",
    "REPAIR_UNAVAILABLE": "설치된 python-hwpx에 repair helper가 있는지 확인하고 플러그인을 다시 설치하세요.",
    "SOURCE_FILE_TYPE_INVALID": "source에는 .hwp 파일을 전달하거나 HWPX 도구에는 .hwpx 경로를 사용하세요.",
    "STYLE_BORDER_FILL_HEADER_MISSING": "문서 스타일 헤더가 손상되었습니다. repair_hwpx를 실행한 뒤 다시 시도하세요.",
    "STYLE_CHAR_PROPERTY_ID_MISSING": "문서 문자 스타일 정의를 복구한 뒤 formatting 작업을 다시 실행하세요.",
    "STYLE_HEADER_MISSING": "문서 style.xml/header 구성이 유효한지 확인하고 repair_hwpx를 먼저 실행하세요.",
    "STYLE_ID_ALLOCATOR_MISSING": "문서 스타일 ID 할당 정보를 복구하거나 새 문서로 내용을 옮긴 뒤 다시 시도하세요.",
    "TABLE_CELL_INDEX_OUT_OF_RANGE": "list_tables 결과로 행/열 범위를 확인한 뒤 유효한 셀 좌표를 사용하세요.",
    "TABLE_CELL_OPERATION_FAILED": "병합 셀 구조와 행/열 좌표를 확인하고 단일 셀 대상으로 다시 실행하세요.",
    "TABLE_EMPTY": "표에 행과 셀이 있는지 확인하고 비어 있으면 표를 다시 생성하세요.",
    "TABLE_INDEX_OUT_OF_RANGE": "list_tables 결과의 tableIndex 범위 안에서 다시 선택하세요.",
    "UNSAFE_WILDCARD": "와일드카드 범위를 줄이거나 정확한 문자열 매칭으로 preview를 다시 생성하세요.",
    "WORKSPACE_OUTSIDE_ROOT": "mcp_server_health의 workspace.roots 안에 있는 경로를 사용하거나 호스트의 HWPX_AUTOMATION_WORKSPACE_ROOTS 설정을 갱신하세요(HWPX_MCP_WORKSPACE_ROOTS도 6.x에서 지원).",
    "WORKSPACE_SYMLINK_ESCAPE": "작업공간 밖을 가리키는 심볼릭 링크를 제거하고 허용된 루트 안의 실제 경로를 사용하세요.",
    "WORKSPACE_ROOT_INVALID": "기존 디렉터리를 HWPX_AUTOMATION_WORKSPACE_ROOTS JSON 배열로 지정한 뒤 호스트를 다시 시작하세요(HWPX_MCP_WORKSPACE_ROOTS도 6.x에서 지원).",
    "WORKSPACE_PATH_INVALID": "비어 있지 않은 파일 경로를 지정하고 출력에는 디렉터리가 아닌 파일명을 사용하세요.",
    "INVALID_ARGUMENT": "도구 스키마에 맞는 인자 형식과 값을 확인한 뒤 다시 호출하세요.",
    "NETWORK_DESTINATION_DENIED": "기본 정책은 사설·루프백·링크로컬·예약 주소를 차단합니다. 신뢰된 사설 서비스가 꼭 필요할 때만 명시적 private-network opt-in을 사용하세요.",
    "TOOL_EXECUTION_FAILED": "같은 입력을 반복하기 전에 오류 범주와 서버 상태를 확인하세요. 재현되면 민감정보를 제거한 최소 사례로 보고하세요.",
}


def category_for_error(error_code: str) -> ErrorCategory:
    if error_code in {
        "WORKSPACE_OUTSIDE_ROOT",
        "WORKSPACE_SYMLINK_ESCAPE",
        "WORKSPACE_ROOT_INVALID",
        "PERMISSION_DENIED",
    }:
        return "permission"
    if error_code in {"DOCUMENT_NOT_FOUND", "PLAN_RECORD_MISSING", "MEMO_NOT_FOUND"}:
        return "not_found"
    if error_code in {"CAPABILITY_SKEW", "REPAIR_UNAVAILABLE", "BYTE_PATCH_UNAVAILABLE"}:
        return "capability"
    if error_code.startswith("NETWORK_"):
        return "network"
    if error_code in {
        "CLIENT_UPLOAD_PATH_UNAVAILABLE",
        "INVALID_ARGUMENT",
        "MAIL_MERGE_FILENAME_COLLISION",
        "WORKSPACE_PATH_INVALID",
        "DOCUMENT_LOCATOR_REQUIRED",
        "RANGE_OUT_OF_BOUNDS",
        "TABLE_INDEX_OUT_OF_RANGE",
        "PARAGRAPH_INDEX_OUT_OF_RANGE",
    }:
        return "validation"
    if error_code in {"TOOL_EXECUTION_FAILED", "INTERNAL_ERROR"}:
        return "internal"
    return "document"


def mcp_code_for_error(error_code: str) -> int:
    return ERROR_CODE_TO_MCP_CODE.get(error_code, DEFAULT_MCP_ERROR_CODE)


def suggestion_for_error(
    error_code: str,
    *,
    details: Optional[Dict[str, Any]] = None,
    hint: Optional[str] = None,
) -> Optional[str]:
    if error_code == "PIPELINE_ERROR" and details:
        pipeline_code = details.get("pipelineCode")
        if isinstance(pipeline_code, str):
            mapped = DEFAULT_ERROR_SUGGESTIONS.get(pipeline_code)
            if mapped:
                return mapped
    if error_code == "DOCUMENT_SAVE_FAILED" and details:
        core_code = details.get("coreCode")
        if isinstance(core_code, str) and core_code in CORE_SAVE_REFUSAL_SUGGESTIONS:
            return CORE_SAVE_REFUSAL_SUGGESTIONS[core_code]
    return DEFAULT_ERROR_SUGGESTIONS.get(error_code) or hint


def build_error_payload(
    *,
    code: str,
    message: str,
    details: Optional[Dict[str, Any]] = None,
    hint: Optional[str] = None,
    suggestion: Optional[str] = None,
    category: Optional[ErrorCategory] = None,
    retryable: bool = False,
) -> Dict[str, Any]:
    return CommonErrorModel(
        code=code,
        category=category or category_for_error(code),
        message=message,
        retryable=retryable,
        details=details,
        hint=hint,
        suggestion=suggestion
        or suggestion_for_error(code, details=details, hint=hint),
    ).model_dump(exclude_none=True, by_alias=True)


class HwpDocumentError(RuntimeError):
    """A document request refused with an error code: an ``.hwp`` request the installed
    engine cannot carry out, or a file the open gate does not admit."""

    def __init__(
        self, message: str, *, code: str, details: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_payload(self) -> Dict[str, Any]:
        return build_error_payload(
            code=self.code, message=self.message, details=self.details
        )


#: python-hwpx 7.0 refuses these saves before writing anything (``HwpxError.code``).
#: They are not bad tool arguments: the document as edited cannot be saved as is.
CORE_SAVE_REFUSALS: Dict[str, str] = {
    "note-memo-unanchored": "문단에 걸지 않은 메모가 있어 저장하지 않았습니다. 한/글은 메모를 문단의 메모 누름틀 안에만 둡니다.",
    "master-page-unlinked": "어느 구역에도 잇지 않은 새 바탕쪽이 있어 저장하지 않았습니다. 한/글은 그런 바탕쪽을 버립니다.",
    "open-safety-failed": "만든 문서가 한/글 열기 안전성 검사를 통과하지 못해 저장하지 않았습니다.",
    # python-hwpx 7.0.0 and 7.0.1 refuse this save; 7.0.2 moves the settings and saves.
    "section-properties-not-first": "구역 설정(hp:secPr)이 구역 첫 문단이 아닌 뒤 문단에 있어 저장하지 않았습니다. 한/글은 그 문단에서 새 구역을 시작합니다. 더 새로운 python-hwpx는 이 파일을 그대로 저장합니다. repair_hwpx로 고친 사본을 만들어 그 사본으로 작업할 수도 있습니다.",
    # The file itself cannot be written back (python-hwpx #794, #799): the document save and every
    # byte patch refuse it before writing. Reading it stays allowed.
    "save-duplicate-entry-names": "파일(ZIP) 안에 이름이 같은 항목이 둘 이상 있어 저장하지 않았습니다. 그대로 쓰면 그 가운데 하나의 내용만 남습니다. 한/글에서 열어 다시 저장한 파일로 작업하세요.",
    "save-archive-content-mismatch": "써 놓은 파일의 내용이 저장하려던 것과 달라 저장하지 않았습니다.",
}

#: What to do about each refusal. None is about the output path or the disk, so saving the same
#: document again, elsewhere or not, is refused again.
CORE_SAVE_REFUSAL_SUGGESTIONS: Dict[str, str] = {
    "note-memo-unanchored": "메모를 달 문단을 지정해 메모를 문단에 걸거나, 필요 없는 메모면 지운 뒤 저장하세요. 저장 위치를 바꿔도 해결되지 않습니다.",
    "master-page-unlinked": "새 바탕쪽을 쓸 구역에 연결하거나, 필요 없는 바탕쪽이면 만들지 말고 저장하세요. 저장 위치를 바꿔도 해결되지 않습니다.",
    "open-safety-failed": "원본은 그대로 두고 validate_structure로 진단을 확인해, 문제를 만든 편집을 고친 뒤 저장하세요. 검사를 건너뛰고 저장하지 마세요.",
    "section-properties-not-first": "원본은 그대로 두고 repair_hwpx로 고친 사본을 만들어 그 사본으로 작업하거나, python-hwpx를 7.0.2 이상으로 올리세요.",
    "save-duplicate-entry-names": "원본은 그대로 보관하고, 한/글에서 열어 다른 이름으로 다시 저장한 정상 사본으로 작업하세요. 저장 위치를 바꿔도 해결되지 않습니다.",
    "save-archive-content-mismatch": "원본은 그대로 보관하고, 원본에서 새로 연 문서로 같은 편집을 한 번만 다시 해 보세요. 또 거부되면 그 결과를 쓰지 말고 민감정보를 뺀 최소 사례로 보고하세요.",
}


def core_save_refusal_payload(exc: BaseException) -> Optional[Dict[str, Any]]:
    """The MCP error for a save python-hwpx refused (see ``CORE_SAVE_REFUSALS``); None otherwise.

    Matched by the core error's ``code`` so this module needs no core import.
    """

    core_code = getattr(exc, "code", None)
    if not isinstance(core_code, str) or core_code not in CORE_SAVE_REFUSALS:
        return None
    return build_error_payload(
        code="DOCUMENT_SAVE_FAILED",
        message=CORE_SAVE_REFUSALS[core_code],
        details={"coreCode": core_code},
    )


_HWP5_ENCRYPTED_CODES = frozenset({"hwp5-password", "hwp5-distribution", "hwp5-drm"})


def hwp5_error_payload(exc: BaseException) -> Optional[Dict[str, Any]]:
    """The MCP error for python-hwpx's ``Hwp5Error``; None for any other exception.

    Matched by its ``hwp5-*`` code so this module needs no core import.
    """

    hwp5_code = getattr(exc, "code", None)
    if not isinstance(hwp5_code, str) or not hwp5_code.startswith("hwp5-"):
        return None
    details: dict[str, Any] = {"hwp5Code": hwp5_code}
    if hwp5_code == "hwp5-write-lossy-source":
        # python-hwpx 7.0 refuses to write .hwp from a document whose .hwp source opened
        # with content left out (to_bytes(format="hwp") and save to .hwp).
        context = getattr(exc, "context", None)
        if isinstance(context, dict):
            details["hwpConversion"] = {
                "unconverted": dict(context.get("unconverted") or {}),
                "dropped": dict(context.get("dropped") or {}),
            }
        return build_error_payload(
            code="HWP_WRITE_LOSSY_SOURCE",
            message="원본 .hwp를 열 때 옮기지 못한 내용이 있어 .hwp로 저장하지 않았습니다. 그대로 쓰면 그 내용이 빠진 .hwp가 됩니다.",
            details=details,
        )
    if hwp5_code in ("hwp5-overwrite-source", "hwp5-overwrite-existing"):
        # -source: the .hwp the document was opened from. -existing (python-hwpx 7.0.2):
        # any .hwp already at the target, on every write path of the engine.
        return build_error_payload(
            code="HWP_OVERWRITE_EXISTING",
            message="이미 있는 .hwp 파일은 덮어쓰지 않습니다. 그 파일은 바뀌지 않았습니다.",
            details=details,
        )
    if hwp5_code == "hwp5-write-unsupported":
        return build_error_payload(
            code="HWP_WRITE_UNSUPPORTED",
            message="문서에 HWP 5.0(.hwp)으로 쓸 수 없는 내용이 있어 아무것도 저장하지 않았습니다.",
            details=details,
        )
    if hwp5_code in _HWP5_ENCRYPTED_CODES:
        return build_error_payload(
            code="HWP_ENCRYPTED_DOCUMENT",
            message="암호·배포용·DRM으로 보호된 HWP 문서는 열 수 없습니다.",
            details=details,
        )
    return build_error_payload(
        code="HWP_DOCUMENT_UNREADABLE",
        message="HWP 5.0(.hwp) 문서를 읽을 수 없습니다.",
        details=details,
    )


# --------------------------------------------------------------------------- #
# A tool's own "ok: false" report, told in the MCP error it becomes (#246): the
# refusal's code, the step that failed and the reason reach the agent in
# ``error.details``. Absolute paths are cut to their last name.
# --------------------------------------------------------------------------- #
_ABSOLUTE_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|(?<![\w.~-])/(?=[^\s/'\"]+/))[^\s'\"<>|]*")
_REASON_KEYS = ("error", "message", "reason", "note", "summary")
_GUIDANCE_KEYS = {
    "next_action": "nextAction",
    "nextAction": "nextAction",
    "next_tool": "nextTool",
    "nextTool": "nextTool",
    "handoff_status": "handoffStatus",
}
_MAX_TEXT = 1000


def scrub_paths(text: str) -> str:
    """*text* with every absolute path replaced by ``<path>``: no folder or file name leaves the server."""

    return _ABSOLUTE_PATH.sub("<path>", text)


def public_text(text: str) -> str:
    """*text* as an error, a refusal or a warning may say it to the client: no absolute path (``<path>``)
    and no personal number (masked). The one cleanup every message of either profile goes through."""

    from .office.compliance.pii import scrub_exception_message

    return scrub_exception_message(scrub_paths(text))


def _scrubbed(value: Any, depth: int = 0) -> Any:
    if isinstance(value, str):
        return public_text(value)[:_MAX_TEXT]
    if depth > 6:
        return None
    if isinstance(value, dict):
        return {str(key): _scrubbed(item, depth + 1) for key, item in list(value.items())[:50]}
    if isinstance(value, (list, tuple)):
        return [_scrubbed(item, depth + 1) for item in list(value)[:50]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return public_text(str(value))[:_MAX_TEXT]


def _failed_step_error(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    failed = payload.get("failedStepId")
    steps = payload.get("steps")
    if not isinstance(failed, str) or not isinstance(steps, list):
        return None
    for step in steps:
        if not isinstance(step, dict) or step.get("stepId") != failed:
            continue
        error = step.get("error")
        if not isinstance(error, dict):
            return None
        raw = error.get("structured")
        structured: Dict[str, Any] = raw if isinstance(raw, dict) else {}
        told: Dict[str, Any] = {}
        for key, value in (
            ("op", step.get("op")),
            ("code", structured.get("code")),
            ("type", error.get("type")),
            ("message", error.get("message") or structured.get("message")),
            ("suggestion", structured.get("suggestion")),
        ):
            if isinstance(value, str) and value:
                told[key] = _scrubbed(value)
        return told or None
    return None


def refusal_details(payload: Any) -> Dict[str, Any]:
    """What a tool's ``ok: false`` report says about why: ``refusalCode`` (the code the tool gave),
    ``failedStepId`` and ``stepError`` (an edit plan's failed step), ``reason``, the first
    ``errors``, ``planValidation`` and the tool's next-step guidance."""

    if not isinstance(payload, dict):
        return {}
    details: Dict[str, Any] = {}
    raw_error = payload.get("error")
    nested: Dict[str, Any] = raw_error if isinstance(raw_error, dict) else {}
    for code in (payload.get("errorCode"), payload.get("code"), nested.get("code"), nested.get("errorCode")):
        if isinstance(code, str) and code:
            details["refusalCode"] = code[:64]
            break
    for source in (payload, nested):
        for key in _REASON_KEYS:
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                details["reason"] = _scrubbed(value)
                break
        if "reason" in details:
            break
    failed = payload.get("failedStepId")
    if isinstance(failed, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", failed):
        details["failedStepId"] = failed
        step_error = _failed_step_error(payload)
        if step_error:
            details["stepError"] = step_error
    errors = payload.get("errors")
    if isinstance(errors, list) and errors:
        details["errors"] = [
            _scrubbed({k: v for k, v in item.items() if k in {"code", "message", "kind", "rule", "path"}})
            for item in errors[:5]
            if isinstance(item, dict)
        ]
    for key in ("plan_validation", "planValidation"):
        if isinstance(payload.get(key), dict):
            details["planValidation"] = _scrubbed(payload[key])
            break
    for key, told in _GUIDANCE_KEYS.items():
        value = payload.get(key)
        if isinstance(value, str) and value and told not in details:
            details[told] = _scrubbed(value)
    return details
