# SPDX-License-Identifier: Apache-2.0
"""Declarative document-plan authoring for agent-generated HWPX files."""

from __future__ import annotations

import hashlib
import re
from ast import literal_eval as _literal
from dataclasses import dataclass, field
from dataclasses import fields as dataclass_fields
from pathlib import Path
from typing import Any, Callable, Iterable, Literal, Mapping, Sequence, cast, overload

from hwpx.document import HwpxDocument
from hwpx.tools.package_validator import validate_package

from ...upstream import content_seed, date_new_document, request_seed
from .. import school_terms as _school_terms
from ..utilities.report_utils import (
    calculate_age,
    calculate_ratios,
    format_delta,
    format_delta_percent,
    format_krw_hangul,
    format_number_commas,
    normalize_korean_date,
)
from ..utilities.table_cleanup import normalize_cell_text
from .advanced_generators import build_image_grid
from .builder import (
    Bullet as BuilderBullet,
)
from .builder import (
    Document as BuilderDocument,
)
from .builder import (
    Footer as BuilderFooter,
)
from .builder import (
    Header as BuilderHeader,
)
from .builder import (
    Heading as BuilderHeading,
)
from .builder import (
    Image as BuilderImage,
)
from .builder import (
    Margins as BuilderMargins,
)
from .builder import (
    Metadata as BuilderMetadata,
)
from .builder import (
    NumberedList as BuilderNumberedList,
)
from .builder import (
    PageBreak as BuilderPageBreak,
)
from .builder import (
    PageNumber as BuilderPageNumber,
)
from .builder import (
    PageSize as BuilderPageSize,
)
from .builder import (
    Paragraph as BuilderParagraph,
)
from .builder import (
    Run as BuilderRun,
)
from .builder import (
    Section as BuilderSection,
)
from .builder import (
    Table as BuilderTable,
)
from .builder import (
    approval_box as BuilderApprovalBox,
)
from .builder.core import NativeToc as BuilderNativeToc
from .builder.core import Toc as BuilderToc
from .report_design import (
    DESIGN_BLOCK_TYPES,
    DesignOptions,
    design_options_schema,
    designed_blocks_schema,
    normalize_design_blocks,
    resolve_design_options,
    validate_design_plan,
)

DOCUMENT_PLAN_SCHEMA_VERSION = "hwpx.document_plan.v1"
DOCUMENT_PLAN_V2_SCHEMA_VERSION = "hwpx.document_plan.v2"
AUTHORING_REPORT_VERSION = "hwpx-authoring-quality-v1"
OPERATING_PLAN_QUALITY_VERSION = "operating-plan-quality-v1"
DEFAULT_STYLE_PRESET = "standard_korean_business"
_DEFAULT_TABLE_WIDTH = 45_000  # ~158.7mm (HWPUNIT): fits A4(210mm) content at 25mm margins (~160mm). 48000(~169mm) overflowed the right margin in Hancom.
_METADATA_LABELS = {
    "organization": "기관",
    "author": "작성자",
    "date": "작성일",
    "document_type": "문서 유형",
}
_SUPPORTED_BLOCK_TYPES = frozenset(
    {"heading", "paragraph", "bullets", "table", "page_break", "memo"}
)
_SUPPORTED_STYLE_TOKENS = frozenset(
    {"body", "title", "subtitle", "heading", "bullet", "table_header", "table_cell"}
)
#: Table profiles a plan's table may name (``tableProfile``). Every table of a new document takes the
#: one table look (the report look's, 8.0), which is the government report table (a bold, centred,
#: shaded header row repeated on each page): ``"government"`` names that look and draws the same table
#: as no profile. It is kept so the plans that name it stay valid.
_SUPPORTED_TABLE_PROFILES = frozenset({"government"})
_DEFAULT_PAGE_MARGIN_MM = 25
_TABLE_BORDER_COLOR = "#BFBFBF"
_TABLE_HEADER_FILL = "#F2F2F2"
_TABLE_CELL_MARGIN = "425"
_BOOLEAN_QUALITY_GATES = frozenset(
    {"validatePackage", "validateDocument", "reopen", "visualReviewRequired"}
)
_INTEGER_QUALITY_GATES = frozenset({"minNonEmptyParagraphs", "minTableCount"})
_LIST_QUALITY_GATES = frozenset({"requiredText"})
_COMPUTED_FIELD_RE = re.compile(r"\{\{\s*(.*?)\s*\}\}")
_PLAN_HEX_COLOR_RE = re.compile(r"#?([0-9A-Fa-f]{6})")
_COMPUTED_CALL_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)$", re.DOTALL)


@dataclass(slots=True)
class DocumentBlock:
    """A normalized block in a declarative HWPX document plan."""

    type: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DocumentPlan:
    """Normalized representation of ``hwpx.document_plan.v1``."""

    title: str
    subtitle: str = ""
    metadata: dict[str, str] = field(default_factory=dict)
    blocks: list[DocumentBlock] = field(default_factory=list)
    style_preset: str = DEFAULT_STYLE_PRESET
    quality_gates: dict[str, Any] = field(default_factory=dict)
    schema_version: str = DOCUMENT_PLAN_SCHEMA_VERSION
    builder_document: BuilderDocument | None = None
    design: DesignOptions | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of this plan."""

        result: dict[str, Any] = {
            "schemaVersion": self.schema_version,
            "title": self.title,
            "subtitle": self.subtitle,
            "metadata": dict(self.metadata),
            "stylePreset": self.style_preset,
            "blocks": [
                {"type": block.type, **dict(block.data)}
                for block in self.blocks
            ],
            "qualityGates": dict(self.quality_gates),
        }
        if self.design is not None:
            result["design"] = self.design.to_dict()
        return result


@dataclass(frozen=True, slots=True)
class PlanValidationIssue:
    """Machine-readable issue from validating a declarative document plan."""

    code: str
    path: str
    message: str
    severity: str = "error"
    suggestion: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation of this issue."""

        return {
            "code": self.code,
            "path": self.path,
            "message": self.message,
            "severity": self.severity,
            "suggestion": self.suggestion,
        }

    def __str__(self) -> str:  # pragma: no cover - human readable helper
        return f"{self.path}: {self.message}"


@dataclass(frozen=True, slots=True)
class PlanValidationReport:
    """Validation result for a declarative document plan."""

    ok: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    schema_version: str | None = None
    issues: tuple[PlanValidationIssue, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""

        issues = _report_plan_issues(self)
        return {
            "ok": self.ok,
            "schemaVersion": self.schema_version,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "issues": [issue.to_dict() for issue in issues],
            "repairHints": _plan_repair_hints(issues),
        }


@dataclass(frozen=True, slots=True)
class DocumentStylePreset:
    """Semantic style-token preset for generated HWPX documents."""

    name: str = DEFAULT_STYLE_PRESET
    title_bold: bool = True
    subtitle_italic: bool = False
    heading_bold: bool = True
    heading_underline: bool = False
    table_header_bold: bool = True
    title_size: int = 20
    subtitle_size: int = 12
    heading_size: int = 14
    body_size: int = 11
    meta_size: int = 10
    font: str = "함초롬돋움"
    title_color: str | None = "#1F3864"
    heading_color: str | None = "#1F3864"
    subtitle_color: str | None = "#595959"
    meta_color: str | None = "#595959"
    title_rule: bool = True
    heading_rule: bool = True
    rule_color: str = "#BFBFBF"

    def ensure_tokens(self, document: HwpxDocument) -> dict[str, str]:
        """Create/reuse run styles and return semantic token IDs."""

        return {
            "title": document.styles.ensure_run(
                bold=self.title_bold,
                size=self.title_size,
                font=self.font,
                color=self.title_color,
            ),
            "subtitle": document.styles.ensure_run(
                italic=self.subtitle_italic,
                size=self.subtitle_size,
                font=self.font,
                color=self.subtitle_color,
            ),
            "heading": document.styles.ensure_run(
                bold=self.heading_bold,
                underline=self.heading_underline,
                size=self.heading_size,
                font=self.font,
                color=self.heading_color,
            ),
            "body": document.styles.ensure_run(size=self.body_size, font=self.font),
            "bullet": document.styles.ensure_run(size=self.body_size, font=self.font),
            "meta": document.styles.ensure_run(
                size=self.meta_size,
                font=self.font,
                color=self.meta_color,
            ),
            "table_header": document.styles.ensure_run(
                bold=self.table_header_bold,
                size=self.body_size,
                font=self.font,
            ),
            "table_cell": document.styles.ensure_run(
                size=self.body_size,
                font=self.font,
            ),
        }


def _outline_style_refs(document: HwpxDocument, level: int) -> dict[str, str | int]:
    """Return paragraph style refs for a HWP outline heading level, if available."""

    safe_level = min(10, max(1, int(level)))
    for style in document.styles.values():
        name = str(style.name or "")
        eng_name = str(style.eng_name or "")
        if name == f"개요 {safe_level}" or eng_name == f"Outline {safe_level}":
            refs: dict[str, str | int] = {}
            style_id = style.raw_id if style.raw_id is not None else style.id
            if style_id is None:
                continue
            refs["style_id_ref"] = style_id
            if style.para_pr_id_ref is not None:
                refs["para_pr_id_ref"] = int(style.para_pr_id_ref)
            return refs
    return {}


def _plan_issue(
    code: str,
    path: str,
    message: str,
    *,
    severity: str = "error",
    suggestion: str = "",
) -> PlanValidationIssue:
    return PlanValidationIssue(
        code=code,
        path=path,
        message=message,
        severity=severity,
        suggestion=suggestion,
    )


_PLAN_FAMILY_PREFIX = "hwpx.document_plan.v"


def _is_forward_plan_version(version: str) -> bool:
    """True if *version* is a newer same-family plan schema (forward-compat).

    e.g. ``hwpx.document_plan.v3`` when the latest known is v2 — validate
    best-effort with a warning rather than hard-rejecting.
    """
    if not version.startswith(_PLAN_FAMILY_PREFIX):
        return False
    suffix = version[len(_PLAN_FAMILY_PREFIX):]
    if not suffix.isdigit():
        return False
    latest_known = max(
        int(DOCUMENT_PLAN_SCHEMA_VERSION.rsplit("v", 1)[-1]),
        int(DOCUMENT_PLAN_V2_SCHEMA_VERSION.rsplit("v", 1)[-1]),
    )
    return int(suffix) > latest_known


def _plan_validation_report(
    issues: list[PlanValidationIssue],
    *,
    schema_version: str | None,
) -> PlanValidationReport:
    errors = tuple(issue.message for issue in issues if issue.severity == "error")
    warnings = tuple(issue.message for issue in issues if issue.severity != "error")
    return PlanValidationReport(
        ok=not errors,
        errors=errors,
        warnings=warnings,
        schema_version=schema_version,
        issues=tuple(issues),
    )


# Typed now that the helpers live in office.utilities (8.0); their signatures
# differ, so the table is called through Callable[..., object].
_COMPUTED_FUNCTIONS: dict[str, Callable[..., object]] = {
    "krw_hangul": format_krw_hangul,
    "commas": format_number_commas,
    "age": calculate_age,
    "delta": format_delta,
    "delta_percent": format_delta_percent,
    "ratio": calculate_ratios,
    "date": normalize_korean_date,
}


class _ComputedFieldError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def replace_computed_fields(text: str) -> str:
    """Replace safe ``{{ function(args) }}`` report utility placeholders."""

    def replacement(match: re.Match[str]) -> str:
        return _evaluate_computed_field(match.group(1))

    result = _COMPUTED_FIELD_RE.sub(replacement, text)
    if "{{" in result or "}}" in result:
        raise _ComputedFieldError(
            "invalid_computed_field",
            "computed field marker is malformed or unresolved",
        )
    return result


def _evaluate_computed_field(expression: str) -> str:
    match = _COMPUTED_CALL_RE.match(expression.strip())
    if not match:
        raise _ComputedFieldError(
            "invalid_computed_field",
            f"computed field must be a function call: {expression!r}",
        )
    function_name, raw_args = match.groups()
    function = _COMPUTED_FUNCTIONS.get(function_name)
    if function is None:
        raise _ComputedFieldError(
            "unknown_computed_field",
            f"unknown computed field function: {function_name}",
        )
    args = [_parse_computed_arg(arg) for arg in _split_computed_args(raw_args)]
    try:
        return str(function(*args))
    except Exception as exc:
        raise _ComputedFieldError(
            "invalid_computed_field",
            f"computed field failed: {expression!r}",
        ) from exc


def _split_computed_args(raw_args: str) -> list[str]:
    if not raw_args.strip():
        return []
    args: list[str] = []
    start = 0
    quote: str | None = None
    escaped = False
    for index, char in enumerate(raw_args):
        if escaped:
            escaped = False
            continue
        if char == "\\" and quote:
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
            continue
        if char == ",":
            args.append(raw_args[start:index].strip())
            start = index + 1
    if quote:
        raise _ComputedFieldError("invalid_computed_field", "unterminated string argument")
    args.append(raw_args[start:].strip())
    return args


def _parse_computed_arg(token: str) -> object:
    if not token:
        raise _ComputedFieldError("invalid_computed_field", "empty computed field argument")
    if token[0] in {"'", '"'}:
        try:
            value = _literal(token)
        except (SyntaxError, ValueError) as exc:
            raise _ComputedFieldError("invalid_computed_field", "invalid string argument") from exc
        if not isinstance(value, str):
            raise _ComputedFieldError("invalid_computed_field", "only string literals are supported")
        return value
    if re.fullmatch(r"[+-]?\d+", token):
        return int(token)
    if re.fullmatch(r"[+-]?\d+\.\d+", token):
        return float(token)
    raise _ComputedFieldError(
        "invalid_computed_field",
        f"unsupported computed field argument: {token!r}",
    )


def _computed_field_issues(text: Any, *, path: str) -> list[PlanValidationIssue]:
    value = str(text or "")
    if "{{" not in value and "}}" not in value:
        return []
    issues: list[PlanValidationIssue] = []
    for match in _COMPUTED_FIELD_RE.finditer(value):
        try:
            _evaluate_computed_field(match.group(1))
        except _ComputedFieldError as exc:
            issues.append(
                _plan_issue(
                    exc.code,
                    path,
                    str(exc),
                    suggestion="Use a supported computed function such as krw_hangul, commas, delta, ratio, or date.",
                )
            )
    residue = _COMPUTED_FIELD_RE.sub("", value)
    if "{{" in residue or "}}" in residue:
        issues.append(
            _plan_issue(
                "invalid_computed_field",
                path,
                "computed field marker is malformed or unresolved",
                suggestion="Use balanced computed field delimiters such as {{ commas(1234) }}.",
            )
        )
    return issues


def _design_computed_field_issues(value: Any, *, path: str) -> list[PlanValidationIssue]:
    """Computed-field problems in every string of designed blocks (block ``type`` excluded)."""
    if isinstance(value, str):
        return _computed_field_issues(value, path=path)
    issues: list[PlanValidationIssue] = []
    if isinstance(value, list):
        for index, item in enumerate(value):
            issues.extend(_design_computed_field_issues(item, path=f"{path}[{index}]"))
    elif isinstance(value, Mapping):
        for key, item in value.items():
            if key != "type":
                issues.extend(_design_computed_field_issues(item, path=f"{path}.{key}"))
    return issues


def _expand_design_text(value: Any) -> Any:
    """A detached copy of designed blocks with computed fields replaced, as v1 text is."""
    if isinstance(value, str):
        return replace_computed_fields(value)
    if isinstance(value, list):
        return [_expand_design_text(item) for item in value]
    if isinstance(value, Mapping):
        return {key: item if key == "type" else _expand_design_text(item) for key, item in value.items()}
    return value


def _report_plan_issues(report: PlanValidationReport) -> tuple[PlanValidationIssue, ...]:
    if report.issues:
        return report.issues
    issues: list[PlanValidationIssue] = []
    issues.extend(
        _plan_issue("validation_error", "$", message)
        for message in report.errors
    )
    issues.extend(
        _plan_issue("validation_warning", "$", message, severity="warning")
        for message in report.warnings
    )
    return tuple(issues)


def _plan_repair_hints(issues: tuple[PlanValidationIssue, ...]) -> list[dict[str, str]]:
    hints: list[dict[str, str]] = []
    for issue in issues:
        if not issue.suggestion:
            continue
        hints.append(
            {
                "path": issue.path,
                "code": issue.code,
                "action": "fix" if issue.severity == "error" else "review",
                "message": issue.suggestion,
            }
        )
    return hints


DOCUMENT_PLAN_SCHEMA_ID = "https://airmang.github.io/hwpx-plugins/schemas/document_plan.schema.json"


def get_document_plan_schema() -> dict[str, Any]:
    """Return a JSON Schema (draft 2020-12) for the declarative document plan.

    Built live from the validator's own constants so it never drifts from the
    accepted contract. Usable directly as an LLM Structured-Outputs / external
    JSON-Schema-validation contract: it constrains the envelope (schemaVersion,
    a non-empty ``blocks`` array, each block carrying a known ``type``) while
    leaving block bodies open (``additionalProperties``) for forward-compat.
    """

    schema: dict[str, Any] = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": DOCUMENT_PLAN_SCHEMA_ID,
        "title": "HWPX Document Plan",
        "type": "object",
        "required": ["schemaVersion", "blocks"],
        "additionalProperties": True,
        "properties": {
            "schemaVersion": {
                "type": "string",
                "enum": [DOCUMENT_PLAN_SCHEMA_VERSION, DOCUMENT_PLAN_V2_SCHEMA_VERSION],
                "description": "Plan schema version. Newer same-family versions validate best-effort.",
            },
            "title": {"type": "string"},
            "metadata": {"type": "object"},
            "design": design_options_schema(),
            "blocks": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "required": ["type"],
                    "additionalProperties": True,
                    "properties": {
                        "type": {
                            "type": "string",
                            "enum": sorted(_SUPPORTED_BLOCK_TYPES | set(DESIGN_BLOCK_TYPES)),
                            "description": "Block kind. Body fields depend on the type.",
                        }
                    },
                },
            },
        },
    }
    designed = designed_blocks_schema()
    schema["$defs"] = designed.pop("$defs")
    schema["allOf"] = [{
        "if": {"required": ["design"]},
        "then": {
            "properties": {
                "schemaVersion": {"const": DOCUMENT_PLAN_SCHEMA_VERSION},
                "title": {"type": "string", "maxLength": 80},
                "subtitle": {"type": "string", "maxLength": 160},
                "stylePreset": {"const": DEFAULT_STYLE_PRESET},
                "blocks": designed,
            },
            "not": {"anyOf": [{"required": [name]} for name in ("look", "designProfile", "preset", "sections", "gyeolmun")]},
        },
        "else": {
            "properties": {"blocks": {"items": {"properties": {
                "type": {"enum": sorted(_SUPPORTED_BLOCK_TYPES)},
            }}}},
        },
    }]
    return schema


def _validate_plan_envelope(plan: Mapping[str, Any]) -> list[PlanValidationIssue]:
    """Shared metadata and quality-gate checks for legacy and designed plans."""
    issues: list[PlanValidationIssue] = []
    metadata = plan.get("metadata", {})
    if metadata is not None and not isinstance(metadata, Mapping):
        issues.append(
            _plan_issue(
                "invalid_metadata",
                "metadata",
                "metadata must be a mapping when provided",
                suggestion="Use an object such as {'organization': '...', 'date': '...'} or omit metadata.",
            )
        )

    quality_gates = plan.get("qualityGates", {})
    if quality_gates is not None and not isinstance(quality_gates, Mapping):
        issues.append(
            _plan_issue(
                "invalid_quality_gates",
                "qualityGates",
                "qualityGates must be a mapping when provided",
                suggestion="Use a JSON object with boolean quality gates, or omit qualityGates.",
            )
        )
    elif isinstance(quality_gates, Mapping):
        issues.extend(_validate_quality_gates(quality_gates))

    return issues


def validate_document_plan(plan: Mapping[str, Any]) -> PlanValidationReport:
    """Return validation errors for a ``hwpx.document_plan.v1`` mapping."""

    issues: list[PlanValidationIssue] = []
    schema_version: str | None = None
    if not isinstance(plan, Mapping):
        return _plan_validation_report(
            [
                _plan_issue(
                    "plan_not_object",
                    "$",
                    "document plan must be a mapping",
                    suggestion=(
                        "Send a JSON object with schemaVersion, title, blocks, "
                        "and optional metadata or qualityGates."
                    ),
                )
            ],
            schema_version=None,
        )

    schema_version = str(plan.get("schemaVersion") or "").strip()
    if "design" in plan:
        # Block text takes the same {{ ... }} computed fields as the v1 route. Lengths
        # and sizes are checked on the expanded text, the text that is written.
        computed = _design_computed_field_issues(plan.get("blocks"), path="blocks")
        issues.extend(computed)
        checked = plan if computed else {**plan, "blocks": _expand_design_text(plan.get("blocks"))}
        issues.extend(
            _plan_issue(problem.code, problem.path, problem.message, suggestion=problem.suggestion)
            for problem in validate_design_plan(checked)
        )
        issues.extend(_design_routed_form_issues(plan))
        issues.extend(_validate_plan_envelope(plan))
        return _plan_validation_report(issues, schema_version=schema_version or None)
    if schema_version not in {DOCUMENT_PLAN_SCHEMA_VERSION, DOCUMENT_PLAN_V2_SCHEMA_VERSION}:
        if _is_forward_plan_version(schema_version):
            # Forward-compat: a newer same-family version warns and validates as
            # the latest known schema (best-effort) instead of hard-rejecting, so
            # a plan emitted against a newer schema still generates. Unknown newer
            # fields are simply ignored by the v2 validator.
            issues.append(
                _plan_issue(
                    "forward_schema_version",
                    "schemaVersion",
                    (
                        f"schemaVersion {schema_version!r} is newer than the latest "
                        f"known {DOCUMENT_PLAN_V2_SCHEMA_VERSION!r}; validating as "
                        "latest known (best-effort)."
                    ),
                    severity="warning",
                    suggestion="Unknown newer fields are ignored; verify the output.",
                )
            )
            v2_report = _validate_document_plan_v2(
                plan, schema_version=DOCUMENT_PLAN_V2_SCHEMA_VERSION
            )
            return _plan_validation_report(
                [*issues, *v2_report.issues],
                schema_version=schema_version,
            )
        issues.append(
            _plan_issue(
                "invalid_schema_version",
                "schemaVersion",
                (
                    f"schemaVersion must be {DOCUMENT_PLAN_SCHEMA_VERSION!r} "
                    f"or {DOCUMENT_PLAN_V2_SCHEMA_VERSION!r}"
                ),
                suggestion=f"Set schemaVersion to {DOCUMENT_PLAN_SCHEMA_VERSION!r}.",
            )
        )
    elif schema_version == DOCUMENT_PLAN_V2_SCHEMA_VERSION:
        return _validate_document_plan_v2(plan, schema_version=schema_version)

    title = str(plan.get("title") or "").strip()
    if not title:
        issues.append(
            _plan_issue(
                "empty_title",
                "title",
                "title is empty; generated document will start with blocks",
                severity="warning",
                suggestion="Add a title or accept that generation starts with the first content block.",
            )
        )

    blocks = plan.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        issues.append(
            _plan_issue(
                "missing_blocks",
                "blocks",
                "blocks must be a non-empty list",
                suggestion=(
                    "Add at least one heading, paragraph, bullets, table, "
                    "page_break, or memo block."
                ),
            )
        )
    else:
        for index, raw_block in enumerate(blocks):
            issues.extend(_validate_block(raw_block, index=index))

    issues.extend(_validate_plan_envelope(plan))

    return _plan_validation_report(issues, schema_version=schema_version or None)


def normalize_document_plan(plan: Mapping[str, Any] | DocumentPlan) -> DocumentPlan:
    """Normalize and validate a document-plan mapping.

    Raises:
        ValueError: if the plan does not conform to ``hwpx.document_plan.v1``.
    """

    if isinstance(plan, DocumentPlan):
        return plan
    report = validate_document_plan(plan)
    if not report.ok:
        raise ValueError("; ".join(report.errors))

    schema_version = str(plan.get("schemaVersion") or "").strip()
    if "design" in plan:
        return DocumentPlan(
            title=str(plan.get("title") or "").strip(),
            subtitle=str(plan.get("subtitle") or "").strip(),
            metadata=_string_mapping(plan.get("metadata") or {}),
            blocks=[DocumentBlock(block["type"], {key: value for key, value in block.items() if key != "type"})
                    for block in normalize_design_blocks(_expand_design_text(plan["blocks"]))],
            # Keep caller choices only: the quality evaluator supplies its
            # defaults. Injected defaults (minTableCount=0, requiredText=[])
            # are not valid explicit requests in the legacy input contract.
            quality_gates=dict(plan.get("qualityGates") or {}),
            design=resolve_design_options(plan["design"]),
        )
    if schema_version == DOCUMENT_PLAN_V2_SCHEMA_VERSION:
        return DocumentPlan(
            schema_version=DOCUMENT_PLAN_V2_SCHEMA_VERSION,
            title="",
            subtitle="",
            metadata={},
            blocks=[],
            style_preset=str(plan.get("stylePreset") or DEFAULT_STYLE_PRESET).strip()
            or DEFAULT_STYLE_PRESET,
            quality_gates=dict(_default_quality_gates() | dict(plan.get("qualityGates") or {})),
            builder_document=_normalize_v2_builder_document(plan),
        )

    blocks = [
        _normalize_block(raw_block, index=index)
        for index, raw_block in enumerate(plan.get("blocks") or [])
    ]
    return DocumentPlan(
        schema_version=DOCUMENT_PLAN_SCHEMA_VERSION,
        title=str(plan.get("title") or "").strip(),
        subtitle=str(plan.get("subtitle") or "").strip(),
        metadata=_string_mapping(plan.get("metadata") or {}),
        blocks=blocks,
        style_preset=str(plan.get("stylePreset") or DEFAULT_STYLE_PRESET).strip()
        or DEFAULT_STYLE_PRESET,
        quality_gates=dict(_default_quality_gates() | dict(plan.get("qualityGates") or {})),
    )


def _v2_top_level_blocks(plan: Mapping[str, Any]) -> list[Any] | None:
    """A v2 plan's top-level ``blocks`` when it gives its body that way (no ``sections``): the
    blocks of a one-section document, the plan shape :func:`get_document_plan_schema` describes.
    ``None``: the plan gives ``sections`` (or nothing)."""

    blocks = plan.get("blocks")
    if isinstance(blocks, list) and blocks and not plan.get("sections"):
        return blocks
    return None


def _v2_sections_to_validate(plan: Mapping[str, Any], issues: list[PlanValidationIssue]) -> list[Any] | None:
    """The sections of a v2 plan still to validate, adding to *issues* what is wrong with how the plan
    gives its body. Top-level ``blocks`` are validated here (none left: ``[]``); ``None``: the plan
    gives no body, and validation stops."""

    sections = plan.get("sections")
    top_blocks = plan.get("blocks")
    one_section = _v2_top_level_blocks(plan)
    if one_section is not None:
        # The plan shape get_document_plan_schema() describes: the blocks of a one-section document.
        for block_index, raw_block in enumerate(one_section):
            issues.extend(_validate_v2_block(raw_block, path=f"blocks[{block_index}]"))
        return []
    if isinstance(top_blocks, list) and top_blocks:
        issues.append(
            _plan_issue(
                "conflicting_plan_body",
                "blocks",
                "blocks and sections are both given; a plan gives its blocks one way",
                suggestion=(
                    "Move the top-level blocks into a section's blocks, or drop sections "
                    "and give a one-section document's blocks at the top level."
                ),
            )
        )
        return sections if isinstance(sections, list) else []
    if not isinstance(sections, list) or not sections:
        issues.append(
            _plan_issue(
                "missing_sections",
                "sections",
                "sections must be a non-empty list",
                suggestion=(
                    "Add at least one section with a blocks array, or give a one-section "
                    "document's blocks at the top level (blocks)."
                ),
            )
        )
        return None
    return sections


def _validate_document_plan_v2(
    plan: Mapping[str, Any],
    *,
    schema_version: str,
) -> PlanValidationReport:
    issues: list[PlanValidationIssue] = []
    sections = _v2_sections_to_validate(plan, issues)
    if sections is None:
        return _plan_validation_report(issues, schema_version=schema_version)

    for section_index, raw_section in enumerate(sections):
        section_path = f"sections[{section_index}]"
        if not isinstance(raw_section, Mapping):
            issues.append(
                _plan_issue(
                    "section_not_object",
                    section_path,
                    f"{section_path} must be a mapping",
                    suggestion="Use an object with optional header/footer and a blocks array.",
                )
            )
            continue
        blocks = raw_section.get("blocks", raw_section.get("children"))
        if not isinstance(blocks, list) or not blocks:
            issues.append(
                _plan_issue(
                    "missing_section_blocks",
                    f"{section_path}.blocks",
                    f"{section_path}.blocks must be a non-empty list",
                    suggestion="Add builder blocks such as heading, paragraph, table, image, or page_break.",
                )
            )
            continue
        for block_index, raw_block in enumerate(blocks):
            issues.extend(
                _validate_v2_block(
                    raw_block,
                    path=f"{section_path}.blocks[{block_index}]",
                )
            )

    metadata = plan.get("metadata", {})
    if metadata is not None and not isinstance(metadata, Mapping):
        issues.append(
            _plan_issue(
                "invalid_metadata",
                "metadata",
                "metadata must be a mapping when provided",
                suggestion="Use an object with title, author, and organization fields or omit metadata.",
            )
        )
    return _plan_validation_report(issues, schema_version=schema_version)


_V2_SUPPORTED_BLOCK_TYPES = {
    "heading",
    "paragraph",
    "bullets",
    "bullet",
    "numbered_list",
    "numberedList",
    "table",
    "image",
    "image_grid",
    "imageGrid",
    "toc",
    "page_break",
    "pageBreak",
    "approval_box",
    "approvalBox",
}
_V2_BULLET_TYPES = frozenset({"bullets", "bullet"})

#: How deep the items of a bullets block may nest (``children``): Hancom's ten list levels.
_MAX_BULLET_DEPTH = 10
#: The left margin each depth of a nested bullet item adds, in HWPUNIT (about 5.3 mm: one and a
#: half characters of 10 pt text, as a Markdown look indents a list inside a list).
_NESTED_BULLET_STEP = 1500
#: The bullet of each depth of a bullets block in the v1 general layout; the first is the one a list
#: without nested items has always had.
_PLAN_BULLET_CHARS = ("•", "-", "·")


def _is_text_item(item: Any) -> bool:
    """Whether a list item is text the document can hold as it is: a string or a number."""

    return isinstance(item, str) or (isinstance(item, (int, float)) and not isinstance(item, bool))


def _bullet_entries(
    items: Any, *, path: str
) -> tuple[list[tuple[str, int, str]], list[PlanValidationIssue]]:
    """The items of a bullets block as ``(text, depth, path)`` in reading order, and what is wrong
    with them.

    An item is text (a string or a number) at depth 0, or an object ``{"text": ..., "children":
    [...]}`` whose ``children`` are items one depth further in. Empty text items are left out, as
    they always were. An item the document cannot hold as list text (an object without text, a
    list, ``null``) is an error, never written as its Python form.
    """

    entries: list[tuple[str, int, str]] = []
    issues: list[PlanValidationIssue] = []
    if isinstance(items, str):
        if items.strip():
            entries.append((items.strip(), 0, path))
    elif isinstance(items, list):
        _walk_bullet_items(items, 0, path, entries, issues)
    return entries, issues


def _walk_bullet_items(
    values: list[Any],
    depth: int,
    base: str,
    entries: list[tuple[str, int, str]],
    issues: list[PlanValidationIssue],
) -> None:
    """Add the items *values* (at *depth*, under path *base*) and their children to *entries*."""

    if depth >= _MAX_BULLET_DEPTH and values:
        issues.append(
            _plan_issue(
                "bullet_too_deep",
                base,
                f"{base} is nested {depth + 1} deep; bullets nest at most {_MAX_BULLET_DEPTH} deep",
                suggestion="Move the deepest items up a level.",
            )
        )
        return
    for index, item in enumerate(values):
        item_path = f"{base}[{index}]"
        if _is_text_item(item):
            if str(item).strip():
                entries.append((str(item).strip(), depth, item_path))
            continue
        children = _bullet_object_item(item, depth, item_path, entries, issues)
        if children is not None:
            _walk_bullet_items(children, depth + 1, f"{item_path}.children", entries, issues)


def _bullet_object_item(
    item: Any,
    depth: int,
    item_path: str,
    entries: list[tuple[str, int, str]],
    issues: list[PlanValidationIssue],
) -> list[Any] | None:
    """Add a bullet item that is not text (``{"text": ..., "children": [...]}``) to *entries*, or
    what is wrong with it to *issues*; its children, if it has a list of them."""

    if not isinstance(item, Mapping):
        issues.append(
            _plan_issue(
                "unsupported_bullet_item",
                item_path,
                f"{item_path} must be text or an object with text and children, not {type(item).__name__}",
                suggestion='Write the item as text, or as {"text": "...", "children": ["..."]}.',
            )
        )
        return None
    text = item.get("text")
    if not _is_text_item(text) or not str(text).strip():
        issues.append(
            _plan_issue(
                "unsupported_bullet_item",
                f"{item_path}.text",
                f"{item_path}.text must be non-empty text",
                suggestion="Give the item its own text in text; the items under it go in children.",
            )
        )
        return None
    entries.append((str(text).strip(), depth, item_path))
    ignored = sorted(str(key) for key in item if key not in ("text", "children"))
    if ignored:
        issues.append(
            _plan_issue(
                "ignored_bullet_item_fields",
                item_path,
                f"{item_path} fields are not written: {', '.join(ignored)}",
                severity="warning",
                suggestion="A bullet item holds only text and children; drop the other fields.",
            )
        )
    children = item.get("children")
    if children is None or isinstance(children, list):
        return children
    issues.append(
        _plan_issue(
            "unsupported_bullet_item",
            f"{item_path}.children",
            f"{item_path}.children must be a list of items",
            suggestion='Write children as a list, e.g. ["...", "..."].',
        )
    )
    return None


def _bullet_texts_and_depths(items: Any, *, path: str) -> tuple[list[str], list[int]]:
    """The texts of a bullets block's items and the depth of each; an item the document cannot hold
    raises ``ValueError`` (a validated plan has none)."""

    entries, issues = _bullet_entries(items, path=path)
    errors = [issue.message for issue in issues if issue.severity == "error"]
    if errors:
        raise ValueError("; ".join(errors))
    return [text for text, _depth, _path in entries], [depth for _text, depth, _path in entries]


def _unwritable_list_item_issues(items: Any, *, path: str) -> list[PlanValidationIssue]:
    """Errors for the items of a numbered list that are not text: a numbered list does not nest."""

    if not isinstance(items, list):
        return []
    return [
        _plan_issue(
            "unsupported_list_item",
            f"{path}[{index}]",
            f"{path}[{index}] must be text, not {type(item).__name__}",
            suggestion=(
                "Write each numbered item as text; to nest items, use a bullets block, whose items "
                'may be {"text": "...", "children": [...]}.'
            ),
        )
        for index, item in enumerate(items)
        if not _is_text_item(item)
    ]


def _validate_v2_block(raw_block: Any, *, path: str) -> list[PlanValidationIssue]:
    if not isinstance(raw_block, Mapping):
        return [
            _plan_issue(
                "block_not_object",
                path,
                f"{path} must be a mapping",
                suggestion="Replace this block with a JSON object containing a supported builder type.",
            )
        ]
    block_type = str(raw_block.get("type") or "").strip()
    if block_type not in _V2_SUPPORTED_BLOCK_TYPES:
        return [
            _plan_issue(
                "unsupported_block_type",
                f"{path}.type",
                f"{path}.type is unsupported: {block_type!r}",
                suggestion="Use a public builder block type.",
            )
        ]
    required_field_issues = _validate_v2_block_required_fields(raw_block, block_type, path=path)
    if required_field_issues is not None:
        return required_field_issues
    return _v2_block_computed_field_issues(raw_block, block_type, path=path)


def _validate_v2_block_required_fields(
    raw_block: Mapping[str, Any], block_type: str, *, path: str
) -> list[PlanValidationIssue] | None:
    """Return issues for a missing required field, or None when the block is complete."""

    if block_type in {"heading", "image"}:
        return _require_v2_text_field(raw_block, block_type, path=path)
    if block_type in {"image_grid", "imageGrid"}:
        return _require_v2_image_grid_images(raw_block, path=path)
    if block_type in {"bullets", "bullet", "numbered_list", "numberedList"}:
        return _require_v2_list_items(raw_block, block_type, path=path)
    if block_type == "table":
        return _require_v2_table_content(raw_block, path=path)
    return None


def _require_v2_text_field(
    raw_block: Mapping[str, Any], block_type: str, *, path: str
) -> list[PlanValidationIssue] | None:
    text_key = "text" if block_type == "heading" else "path"
    if not str(raw_block.get(text_key) or "").strip():
        return [
            _plan_issue(
                "missing_text",
                f"{path}.{text_key}",
                f"{path}.{text_key} is required",
                suggestion=f"Add non-empty {text_key}.",
            )
        ]
    return None


def _require_v2_image_grid_images(
    raw_block: Mapping[str, Any], *, path: str
) -> list[PlanValidationIssue] | None:
    images = raw_block.get("images")
    if not isinstance(images, list) or not images:
        return [
            _plan_issue(
                "missing_image_grid_images",
                f"{path}.images",
                f"{path}.images must be a non-empty list",
                suggestion="Add image items with path and optional caption fields.",
            )
        ]
    for image_index, image in enumerate(images):
        if not isinstance(image, Mapping) or not str(image.get("path") or "").strip():
            return [
                _plan_issue(
                    "missing_image_path",
                    f"{path}.images[{image_index}].path",
                    f"{path}.images[{image_index}].path is required",
                    suggestion="Set a non-empty image path.",
                )
            ]
    return None


def _require_v2_list_items(
    raw_block: Mapping[str, Any], block_type: str, *, path: str
) -> list[PlanValidationIssue] | None:
    items = raw_block.get("items")
    if block_type in _V2_BULLET_TYPES:
        entries, item_issues = _bullet_entries(items, path=f"{path}.items")
        errors = [issue for issue in item_issues if issue.severity == "error"]
        if errors:
            return errors
        if entries:
            return None
    else:
        unwritable = _unwritable_list_item_issues(items, path=f"{path}.items")
        if unwritable:
            return unwritable
    if not _string_list(items):
        return [
            _plan_issue(
                "missing_list_items",
                f"{path}.items",
                f"{path}.items must be a non-empty list",
                suggestion="Add one or more list items.",
            )
        ]
    return None


def _require_v2_table_content(
    raw_block: Mapping[str, Any], *, path: str
) -> list[PlanValidationIssue] | None:
    header = raw_block.get("header")
    rows = raw_block.get("rows")
    if not isinstance(header, list) and not isinstance(rows, list):
        return [
            _plan_issue(
                "missing_table_content",
                path,
                f"{path} must define header or rows",
                suggestion="Add a header array or rows array.",
            )
        ]
    return None


def _v2_block_computed_field_issues(
    raw_block: Mapping[str, Any], block_type: str, *, path: str
) -> list[PlanValidationIssue]:
    if block_type == "heading":
        return _computed_field_issues(raw_block.get("text"), path=f"{path}.text")
    if block_type == "paragraph":
        return _v2_paragraph_computed_field_issues(raw_block, path=path)
    if block_type in {"bullets", "bullet", "numbered_list", "numberedList"}:
        return _v2_list_computed_field_issues(raw_block, block_type, path=path)
    if block_type == "table":
        return _v2_table_computed_field_issues(raw_block, path=path)
    if block_type in {"image_grid", "imageGrid"}:
        return _v2_image_grid_computed_field_issues(raw_block, path=path)
    if block_type in {"approval_box", "approvalBox"}:
        return _v2_approval_box_computed_field_issues(raw_block, path=path)
    if block_type == "toc":
        return _v2_toc_computed_field_issues(raw_block, path=path)
    return []


def _v2_paragraph_computed_field_issues(
    raw_block: Mapping[str, Any], *, path: str
) -> list[PlanValidationIssue]:
    issues = _computed_field_issues(raw_block.get("text"), path=f"{path}.text")
    children = raw_block.get("children")
    if children is None:
        children = raw_block.get("runs")
    for child_index, child in enumerate(children or []):
        if isinstance(child, Mapping):
            issues.extend(
                _computed_field_issues(
                    child.get("text"),
                    path=f"{path}.runs[{child_index}].text",
                )
            )
    return issues


def _v2_list_computed_field_issues(
    raw_block: Mapping[str, Any], block_type: str, *, path: str
) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    if block_type in _V2_BULLET_TYPES:
        entries, item_issues = _bullet_entries(raw_block.get("items"), path=f"{path}.items")
        issues.extend(issue for issue in item_issues if issue.severity != "error")
        for text, _depth, item_path in entries:
            issues.extend(_computed_field_issues(text, path=item_path))
        return issues
    for item_index, item in enumerate(_string_list(raw_block.get("items"))):
        issues.extend(_computed_field_issues(item, path=f"{path}.items[{item_index}]"))
    return issues


def _v2_table_computed_field_issues(
    raw_block: Mapping[str, Any], *, path: str
) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    table_profile = str(raw_block.get("tableProfile") or "").strip()
    if table_profile and table_profile not in _SUPPORTED_TABLE_PROFILES:
        issues.append(
            _plan_issue(
                "unknown_table_profile",
                f"{path}.tableProfile",
                f"{path}.tableProfile is unknown: {table_profile!r}",
                severity="warning",
                suggestion="Use tableProfile='government' or omit tableProfile.",
            )
        )
    for header_index, header_value in enumerate(raw_block.get("header") or []):
        issues.extend(_computed_field_issues(header_value, path=f"{path}.header[{header_index}]"))
    for row_index, row in enumerate(raw_block.get("rows") or []):
        if isinstance(row, (list, tuple)):
            for col_index, value in enumerate(row):
                issues.extend(_computed_field_issues(value, path=f"{path}.rows[{row_index}][{col_index}]"))
    return issues


def _v2_image_grid_computed_field_issues(
    raw_block: Mapping[str, Any], *, path: str
) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    for image_index, image in enumerate(raw_block.get("images") or []):
        if isinstance(image, Mapping):
            issues.extend(_computed_field_issues(image.get("caption"), path=f"{path}.images[{image_index}].caption"))
    return issues


def _v2_approval_box_computed_field_issues(
    raw_block: Mapping[str, Any], *, path: str
) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    for label_index, label in enumerate(raw_block.get("labels") or []):
        issues.extend(_computed_field_issues(label, path=f"{path}.labels[{label_index}]"))
    issues.extend(_computed_field_issues(raw_block.get("delegated"), path=f"{path}.delegated"))
    return issues


def _v2_toc_computed_field_issues(
    raw_block: Mapping[str, Any], *, path: str
) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    native = raw_block.get("native")
    if native is not None and not isinstance(native, bool):
        issues.append(
            _plan_issue(
                "invalid_native_flag",
                f"{path}.native",
                f"{path}.native must be a boolean when provided",
                suggestion=(
                    "Set native to true for a Hancom-native auto TOC "
                    "(entries regenerate on open) or omit it for the static list."
                ),
            )
        )
    issues.extend(_computed_field_issues(raw_block.get("title"), path=f"{path}.title"))
    for entry_index, entry in enumerate(raw_block.get("entries") or []):
        if isinstance(entry, Mapping):
            issues.extend(_computed_field_issues(entry.get("text"), path=f"{path}.entries[{entry_index}].text"))
    return issues


# --- document-type -> design profile routing ----------------------------------
# Maps a plan's document_type (Korean label or profile id) to a committed
# hwpx.design profile. When it resolves, create_document_from_plan composes from
# the harvested, Hancom-opens-clean profile skeleton instead of the from-scratch
# builder. Unknown types keep the legacy from-scratch path (regression-safe).
_DOCTYPE_TO_PROFILE = {
    "공문": "official_notice",
    "공문서": "official_notice",
    "official_notice": "official_notice",
    "보고서": "report",
    "report": "report",
    "government_report": "report",
    "가정통신문": "home_notice",
    "home_notice": "home_notice",
}
_DOCTYPE_METADATA_KEYS = (
    "document_type",
    "문서 유형",
    "문서유형",
    "문서 종류",
    "문서종류",
    "documentType",
)
# 결문 (closing block) fields in their canonical render order.
_GYEOLMUN_FIELDS = (
    ("issuer", "발신명의"),
    ("productionNumber", "생산등록번호"),
    ("enforcementDate", "시행일"),
    ("disclosure", "공개구분"),
)


def _plan_document_type(plan: Any) -> str:
    """Read the plan's document type from metadata (preferred) or top level."""

    if not isinstance(plan, Mapping):
        return ""
    metadata = plan.get("metadata")
    metadata = metadata if isinstance(metadata, Mapping) else {}
    for key in _DOCTYPE_METADATA_KEYS:
        value = metadata.get(key) or plan.get(key)
        if value:
            return str(value).strip()
    return ""


#: Document types written in the named report look (``from_markdown``'s), not from a profile: the
#: report design profile is used only when the plan names it (``designProfile``). Owner, 2026-11-17.
_REPORT_LOOK_DOCTYPES = frozenset({"보고서", "report"})


#: Profiles a document_type routes to whose 두문·결문 the opt-in ``design`` report does not write.
_DESIGN_UNSUPPORTED_FORMS = {"official_notice": "공문", "home_notice": "가정통신문"}


def _design_routed_form_issues(plan: Mapping[str, Any]) -> list[PlanValidationIssue]:
    """Refuse ``design`` with a document_type that would otherwise select the 공문/가정통신문 form."""

    metadata = plan.get("metadata")
    metadata = metadata if isinstance(metadata, Mapping) else {}
    # Same precedence as _plan_document_type: metadata first, then the top level, per key.
    for key in _DOCTYPE_METADATA_KEYS:
        source, path = (metadata, f"metadata.{key}") if metadata.get(key) else (plan, key)
        if source.get(key):
            document_type = str(source[key]).strip()
            break
    else:
        return []
    form = _DESIGN_UNSUPPORTED_FORMS.get(_DOCTYPE_TO_PROFILE.get(document_type, ""))
    if form is None:
        return []
    return [_plan_issue(
        "conflicting_design_options",
        path,
        f"document_type {document_type!r} selects the {form} form (with its 두문·결문), which design does not write",
        suggestion=f"Omit design to write a {form}, or give the designed report another document_type label.",
    )]


def _resolve_design_profile(plan: Any) -> str | None:
    """The committed design profile the plan is composed from, or None.

    ``plan["designProfile"]`` names one outright (the user chose that form). Otherwise the plan's
    document type picks the profile of its genre (공문, 가정통신문); a 보고서 takes no profile, it is
    written in the report look (:func:`_write_in_named_look`).
    """

    from .design import available_profiles

    if not isinstance(plan, Mapping):
        return None
    chosen = str(plan.get("designProfile") or "").strip()
    if chosen:
        if chosen not in available_profiles():
            raise ValueError(
                f"designProfile {chosen!r} is not a design profile; available: {sorted(available_profiles())}"
            )
        return chosen
    raw = _plan_document_type(plan)
    profile_id = _DOCTYPE_TO_PROFILE.get(raw) if raw else None
    # The report profile is a form a user picks; no document type picks it. A government_report plan
    # is written with its own style preset (create_government_report_document).
    if profile_id and profile_id != "report" and profile_id in available_profiles():
        return profile_id
    return None


def _bridge_to_design_plan(plan: Mapping[str, Any], profile_id: str):
    """Lower a document_plan mapping onto a :class:`hwpx.design.plan.DocumentPlan`.

    Heading level 1 -> ``heading`` role, level >= 2 -> ``subheading``; paragraphs
    and bullet items -> ``body``; tables -> an ``info`` table block. 결문 메타
    fields are appended as trailing ``body`` blocks in canonical order (P0 proved
    these survive a Hancom render).

    Every supported block type is carried (audit ENG-18): ``page_break`` makes
    the next block start a new page, and ``memo`` keeps its body text as a
    ``body`` paragraph; the memo itself is attached after composition (see
    :func:`_attach_profile_memos`). A block type this path cannot place raises
    instead of disappearing from a document reported as created.

    Returns ``(design_plan, memos)`` where *memos* is the ordered list of
    ``(anchor text, memo text)`` pairs still to attach.
    """

    from .design.plan import Block as _Block
    from .design.plan import DocumentPlan as _DesignPlan

    blocks: list = []
    memos: list[tuple[str, str]] = []
    pending_break = False

    def emit(block: Any) -> None:
        nonlocal pending_break
        if pending_break:
            block.page_break_before = True
            pending_break = False
        blocks.append(block)

    for index, raw in enumerate(plan.get("blocks") or []):
        if not isinstance(raw, Mapping):
            continue
        block_type = str(raw.get("type") or "paragraph")
        if block_type == "heading":
            level = int(raw.get("level") or 1)
            role: Literal["heading", "subheading"] = (
                "heading" if level <= 1 else "subheading"
            )
            emit(_Block(type="paragraph", role=role, text=str(raw.get("text") or "")))
        elif block_type == "paragraph":
            emit(_Block(type="paragraph", role="body", text=str(raw.get("text") or "")))
        elif block_type == "bullets":
            # A profile writes list items as body paragraphs; nested items (children) follow their
            # parent in reading order.
            texts, _depths = _bullet_texts_and_depths(raw.get("items") or [], path=f"blocks[{index}].items")
            for text in texts:
                emit(_Block(type="paragraph", role="body", text=text))
        elif block_type == "table":
            emit(_bridge_table_block(raw, _Block))
        elif block_type == "page_break":
            pending_break = True
        elif block_type == "memo":
            text = str(raw.get("text") or "")
            emit(_Block(type="paragraph", role="body", text=text))
            memos.append((text, str(raw.get("memo") or "")))
        else:
            raise ValueError(
                f"profile {profile_id!r} cannot place blocks[{index}] of type "
                f"{block_type!r}; remove metadata.document_type to use the general layout"
            )
    official = profile_id == "official_notice"
    blocks[:0] = [_Block(type="paragraph", role="body", text=line) for line in _dumun_lines(plan, official=official)]
    for line in _gyeolmun_lines(plan, official=official):
        emit(_Block(type="paragraph", role="body", text=line))
    if pending_break:
        # A trailing page break still opens a new (empty) page, as in the general layout.
        emit(_Block(type="paragraph", role="body", text=""))
    title = _shown_title(
        str(plan.get("title") or ""),
        (str(raw.get("text") or "") for raw in plan.get("blocks") or [] if isinstance(raw, Mapping)),
    )
    design_plan = _DesignPlan(profile=profile_id, title=title, blocks=blocks)
    return design_plan, memos


def _shown_title(title: str, block_texts: Iterable[str]) -> str:
    """The plan title to print above the blocks, or ``""`` when a block already prints it: as it is,
    or as a 기안문's ``제목  <title>`` line (compose_official_draft), which is where a 공문 shows it."""

    wanted = "".join(title.split())
    if not wanted:
        return ""
    for text in block_texts:
        compact = "".join(text.split())
        if compact == wanted or compact == "제목" + wanted:
            return ""
    return title


#: metadata keys a 공문 plan may give its 두문·결문 in, by the field they fill.
_DUMUN_METADATA = (("수신", ("수신", "수신자", "recipient")), ("(경유)", ("경유", "via")))
_GYEOLMUN_METADATA = {
    "issuer": ("발신명의", "발신", "sender", "issuer"),
    "productionNumber": ("생산등록번호", "productionNumber"),
    "enforcementDate": ("시행", "시행일", "enforcementDate"),
    "disclosure": ("공개구분", "공개 구분", "disclosure"),
}


def _plan_metadata(plan: Mapping[str, Any]) -> Mapping[str, Any]:
    metadata = plan.get("metadata")
    return metadata if isinstance(metadata, Mapping) else {}


def _dumun_lines(plan: Mapping[str, Any], *, official: bool) -> list[str]:
    """``수신  …``/``(경유)  …`` from a 공문 (*official*) plan's metadata, unless a block already
    starts with it."""

    if not official:
        return []
    metadata = _plan_metadata(plan)
    written = [
        "".join(str(raw.get("text") or "").split())
        for raw in plan.get("blocks") or []
        if isinstance(raw, Mapping)
    ]
    lines: list[str] = []
    for label, keys in _DUMUN_METADATA:
        value = next((str(metadata[key]).strip() for key in keys if str(metadata.get(key) or "").strip()), "")
        bare = label.strip("()")
        if value and not any(text.startswith(label) or text.startswith(bare) for text in written):
            lines.append(f"{label}  {value}")
    return lines


def _gyeolmun_lines(plan: Mapping[str, Any], *, official: bool = False) -> list[str]:
    """The 결문 lines of ``plan["gyeolmun"]``; for a 공문 (*official*) a field it leaves out is taken
    from ``metadata`` (``발신명의``/``발신``, ``시행``, ``공개구분`` ...)."""

    gyeolmun = plan.get("gyeolmun")
    values = dict(gyeolmun) if isinstance(gyeolmun, Mapping) else {}
    if official:
        metadata = _plan_metadata(plan)
        for field_name, keys in _GYEOLMUN_METADATA.items():
            if not values.get(field_name):
                values[field_name] = next((metadata[key] for key in keys if metadata.get(key)), "")
    return [f"{label}  {values[key]}" for key, label in _GYEOLMUN_FIELDS if values.get(key)]


def _bridge_table_block(raw: Mapping[str, Any], block_type: Any) -> Any:
    raw_cols = list(raw.get("columns") or raw.get("header") or [])
    if raw_cols and isinstance(raw_cols[0], Mapping):
        # document_plan schema: columns=[{key,label}], rows=[{key: value}]
        keys = [str(c.get("key") or c.get("label") or "") for c in raw_cols]
        columns = [str(c.get("label") or c.get("key") or "") for c in raw_cols]
        rows = []
        for row in raw.get("rows") or []:
            if isinstance(row, Mapping):
                rows.append([str(row.get(k, "")) for k in keys])
            elif isinstance(row, (list, tuple)):
                rows.append([str(c) for c in row])
    else:
        columns = [str(c) for c in raw_cols]
        rows = [[str(c) for c in row] for row in (raw.get("rows") or [])]
    return block_type(
        type="table", role="info", columns=columns, rows=rows, show_header=raw.get("showHeader") is not False
    )


def _attach_profile_memos(document: HwpxDocument, memos: Sequence[tuple[str, str]]) -> None:
    """Attach each plan memo to the composed paragraph that holds its text.

    Paragraphs are matched in document order, so two memo blocks with the same
    text anchor to two different paragraphs. A memo whose paragraph cannot be
    found fails the creation: a plan block must not vanish silently.
    """

    if not memos:
        return
    paragraphs = list(document.paragraphs)
    cursor = 0
    for anchor_text, memo_text in memos:
        wanted = "".join(anchor_text.split())
        found = next(
            (
                position
                for position in range(cursor, len(paragraphs))
                if "".join((paragraphs[position].text or "").split()) == wanted
            ),
            None,
        )
        if found is None:
            raise ValueError(
                "profile compose could not place a memo block: no paragraph holds "
                f"its text {anchor_text[:40]!r}"
            )
        document.notes.add_memo(memo_text, paragraph=paragraphs[found])
        cursor = found + 1


def _plan_carry_gaps(
    normalized_plan: "DocumentPlan | None", document: HwpxDocument, *, page_break_count: int
) -> list[str]:
    """Plan blocks that left no trace in the document, as quality gaps.

    The response of ``create_document_from_plan`` reports these in
    ``quality.gaps`` so a page break or memo that a layout path failed to carry
    can never again read as ``pass: true`` (audit ENG-18).
    """

    if normalized_plan is None:
        return []
    counts = _block_counts(normalized_plan)
    gaps: list[str] = []
    expected_breaks = int(counts.get("page_break", 0) or 0)
    if page_break_count < expected_breaks:
        gaps.append(
            f"plan blocks not carried: page_break (plan {expected_breaks}, document {page_break_count})"
        )
    expected_memos = int(counts.get("memo", 0) or 0)
    if expected_memos:
        actual_memos = len(list(document.notes.memos))
        if actual_memos < expected_memos:
            gaps.append(
                f"plan blocks not carried: memo (plan {expected_memos}, document {actual_memos})"
            )
    return gaps


def _korean_proofing_status(plan: Any, normalized_plan: "DocumentPlan | None") -> str:
    """Honest 맞춤법/공공언어 status (Constitution V/IX) — never asserts 'passed'.

    No free offline Korean spell/spacing oracle exists, so the default is
    ``unverified``. If the plan signals an LLM self-proof pass it is labelled
    ``llm_proofed_not_oracle_verified`` — proofed, but NOT oracle-verified.
    """

    metadata: Mapping[str, Any] = {}
    if isinstance(plan, Mapping) and isinstance(plan.get("metadata"), Mapping):
        metadata = plan["metadata"]
    elif normalized_plan is not None:
        metadata = normalized_plan.metadata
    signal = str(
        metadata.get("korean_proofing") or metadata.get("korean_proofing_status") or ""
    ).strip().lower()
    if signal in {"llm", "llm_proofed", "llm-proofed", "llm_proofed_not_oracle_verified"}:
        return "llm_proofed_not_oracle_verified"
    return "unverified"


def create_document_from_plan(
    plan: Mapping[str, Any] | DocumentPlan,
    *,
    preset: str | DocumentStylePreset | None = None,
) -> HwpxDocument:
    """Create a formatted HWPX document from a declarative document plan."""

    return _create_document_from_plan(plan, preset=preset, notices=None)


def _create_validated_designed_report(
    plan: Mapping[str, Any] | DocumentPlan,
    preset: str | DocumentStylePreset | None,
) -> HwpxDocument:
    # The existing MCP tool always supplies its neutral default. A named
    # non-default preset is a conflicting choice, not that adapter default.
    if preset not in (None, DEFAULT_STYLE_PRESET):
        raise ValueError("preset cannot be combined with plan.design; choose one authoring route")
    normalized = normalize_document_plan(plan)
    # A caller may construct DocumentPlan directly; it gets the same checks
    # as a JSON plan, rather than bypassing the designed input contract.
    payload = normalized.to_dict()
    report = validate_document_plan(payload)
    if not report.ok:
        raise ValueError("; ".join(report.errors))
    # A JSON plan arrives expanded; a constructed DocumentPlan may still hold {{ ... }}.
    payload["blocks"] = _expand_design_text(payload["blocks"])
    from .designed_report import create_designed_report

    assert normalized.design is not None
    return create_designed_report(payload, design=normalized.design)


def _create_document_from_plan(
    plan: Mapping[str, Any] | DocumentPlan,
    *,
    preset: str | DocumentStylePreset | None,
    notices: list[str] | None,
) -> HwpxDocument:
    """:func:`create_document_from_plan`; *notices*, a list, receives what the document was made
    differently from the plan asked (a design profile with no fitting table fragment writes the
    table as a plain table). The MCP tool reports them as ``warnings``."""

    has_design = (isinstance(plan, Mapping) and "design" in plan) or (
        isinstance(plan, DocumentPlan) and plan.design is not None
    )
    if has_design:
        return _create_validated_designed_report(plan, preset)

    if isinstance(plan, Mapping):
        profile_id = _resolve_design_profile(plan)
        looked = _write_in_named_look(plan, profile_id, notices)
        if looked is not None:
            return looked
        if profile_id is not None:
            return _compose_from_profile(plan, profile_id, notices)

    normalized = normalize_document_plan(plan)
    if normalized.builder_document is not None:
        return normalized.builder_document.lower()
    style_preset = (
        preset
        if isinstance(preset, DocumentStylePreset)
        else DocumentStylePreset(name=str(preset or normalized.style_preset or DEFAULT_STYLE_PRESET))
    )
    # 6.x layout (core 7.0 default changed); ids seeded from the plan: same plan, same bytes.
    document = HwpxDocument.new(empty_first_line=True, seed=request_seed(plan))
    date_new_document(document)
    document.page.setup(
        margins_mm={
            "left": _DEFAULT_PAGE_MARGIN_MM,
            "right": _DEFAULT_PAGE_MARGIN_MM,
            "top": _DEFAULT_PAGE_MARGIN_MM,
            "bottom": _DEFAULT_PAGE_MARGIN_MM,
        }
    )
    tokens = style_preset.ensure_tokens(document)
    builder_document = _lower_plan_to_builder_document(normalized)

    title = _shown_title(normalized.title, (str(block.data.get("text") or "") for block in normalized.blocks))
    if title:
        paragraph = document.add_paragraph(
            title,
            char_pr_id_ref=tokens["title"],
            inherit_style=False,
        )
        _format_para(
            document,
            paragraph,
            alignment="center",
            line_spacing=130,
            after_pt=2,
            bottom_border=style_preset.title_rule,
            border_color=style_preset.rule_color,
        )
    if normalized.subtitle:
        paragraph = document.add_paragraph(
            normalized.subtitle,
            char_pr_id_ref=tokens["subtitle"],
            inherit_style=False,
        )
        _format_para(document, paragraph, line_spacing=130, after_pt=10)

    if normalized.metadata:
        paragraph = document.add_paragraph(
            "문서 정보",
            char_pr_id_ref=tokens["heading"],
            inherit_style=False,
        )
        _format_para(
            document,
            paragraph,
            line_spacing=150,
            before_pt=14,
            after_pt=4,
            bottom_border=style_preset.heading_rule,
            border_color=style_preset.rule_color,
        )
        _add_key_value_table(document, normalized.metadata, tokens)

    for block in builder_document.sections[0].children:
        _render_block(document, block, tokens, style_preset=style_preset)

    return document


def _write_in_named_look(
    plan: Mapping[str, Any], profile_id: str | None, notices: list[str] | None
) -> HwpxDocument | None:
    """A plan that asks for a named Markdown look (``plan["look"]``, which
    ``markdown_to_document_plan`` sets to ``"report"``), or whose document type is 보고서, is
    written by ``from_markdown`` in that look, unless it is composed from a design profile (its
    genre's, 공문 or 가정통신문, or one it names in ``designProfile``). ``None``: the plan goes the
    profile or general way."""

    from ...markdown_plan import LOOKS, plan_to_markdown

    look = plan.get("look") or ("report" if _plan_document_type(plan) in _REPORT_LOOK_DOCTYPES else None)
    if look not in LOOKS or profile_id is not None:
        return None
    markdown = plan_to_markdown(plan)
    if markdown is None:
        if notices is not None:
            notices.append(
                f"LOOK_NOT_APPLIED: 계획에 '{look}' 모양이 담지 못하는 블록(쪽 나눔·메모·색·칸 서식)이 있어 "
                "일반 꼴로 지음"
            )
        return None
    from ...markdown import from_markdown

    metadata = plan.get("metadata")
    byline = str(metadata.get("byline") or "").strip() if isinstance(metadata, Mapping) else ""
    return from_markdown(markdown, style=str(look), byline=byline or None)


def _compose_from_profile(
    plan: Mapping[str, Any], profile_id: str, notices: list[str] | None
) -> HwpxDocument:
    from .design import compose_bytes
    from .design.composer import TABLE_FALLBACK_NOTICE

    design_plan, memos = _bridge_to_design_plan(plan, profile_id)
    data, result = compose_bytes(design_plan, production=True)
    if not result.ok:
        raise ValueError(f"profile compose failed for {profile_id!r}: {result.errors}")
    if notices is not None:
        notices.extend(
            warning
            for warning in result.warnings
            if warning.startswith(TABLE_FALLBACK_NOTICE) or warning.startswith("table column-count")
        )
    document = HwpxDocument.open(data, seed=content_seed(data))  # the memos' ids follow the composed bytes
    try:
        _attach_profile_memos(document, memos)
    except Exception:
        document.close()
        raise
    return document


def _source_changed_during_inspection(path: Path | None, payload: bytes) -> bool:
    if path is None:
        return False
    try:
        return path.read_bytes() != payload
    except OSError:
        return True


def _check_authoring_render(payload: bytes, *, verify_render: bool) -> bool:
    if not verify_render:
        return False
    from ..rendering import MacHancomOracle

    oracle = MacHancomOracle()
    if not oracle.available():
        return False
    import tempfile

    with tempfile.TemporaryDirectory() as temporary:
        source = Path(temporary) / "render_check.hwpx"
        source.write_bytes(payload)
        rendered = oracle.render_pdf(str(source), str(Path(temporary) / "render_check.pdf"))
        if not rendered or not Path(rendered).exists():
            return False
        try:
            import pymupdf

            with pymupdf.open(rendered) as pdf:
                return len(pdf) > 0
        except Exception:
            return False


def inspect_document_authoring_quality(
    source: str | Path | HwpxDocument,
    *,
    plan: Mapping[str, Any] | DocumentPlan | None = None,
    quality_profile: str | Mapping[str, Any] | None = None,
    verify_render: bool = False,
) -> dict[str, Any]:
    """Return deterministic structural quality evidence for generated HWPX.

    When *verify_render* is true AND a Mac Hancom oracle is reachable, the
    document may be rendered, but rendering alone does not establish visual
    completeness. That verdict remains unverified without a scoped review.
    """

    normalized_plan: DocumentPlan | None = None
    plan_validation: dict[str, Any] | None = None
    if plan is not None:
        validation = (
            PlanValidationReport(ok=True, schema_version=DOCUMENT_PLAN_SCHEMA_VERSION)
            if isinstance(plan, DocumentPlan)
            else validate_document_plan(plan)
        )
        plan_validation = validation.to_dict()
        if validation.ok:
            normalized_plan = normalize_document_plan(plan)

    path: Path | None = None
    close_doc = False
    if isinstance(source, HwpxDocument):
        document = source
        source_payload = document.to_bytes()
    else:
        path = Path(source)
        source_payload = path.read_bytes()
        document = HwpxDocument.open(source_payload)
        close_doc = True

    try:
        package_report = validate_package(source_payload)
        document_report = document.validate()
        reopened = _can_reopen(None, source_payload)
        source_hash = "sha256:" + hashlib.sha256(source_payload).hexdigest()
        render_checked = _check_authoring_render(source_payload, verify_render=verify_render)
        visual_complete: Any = "unverified"
        non_empty_texts = [
            (paragraph.text or "").strip()
            for paragraph in document.paragraphs
            if (paragraph.text or "").strip()
        ]
        full_text = document.text.plain()
        table_count = len(_iter_tables(document))
        page_break_count = sum(
            1
            for paragraph in document.paragraphs
            if paragraph.page_break
        )
        gates = (
            normalized_plan.quality_gates
            if normalized_plan is not None
            else _default_quality_gates()
        )
        gate_results = _evaluate_quality_gates(
            gates,
            package_ok=bool(getattr(package_report, "ok", False)),
            document_ok=bool(getattr(document_report, "ok", False)),
            reopened=reopened,
            # Text in table cells counts too: a title banner, a boxed section heading or a
            # nameplate sheet holds its paragraphs in a table.
            non_empty_paragraph_count=len(non_empty_texts) + _non_empty_cell_paragraphs(document),
            table_count=table_count,
            full_text=full_text,
        )
        gaps = [
            f"quality gate failed: {name}"
            for name, passed in gate_results.items()
            if name != "visualReviewRequired" and not passed
        ]
        if plan_validation is not None and not plan_validation["ok"]:
            gaps.append("document plan validation failed")
        gaps.extend(
            _plan_carry_gaps(normalized_plan, document, page_break_count=page_break_count)
        )
        style_usage = _style_usage(document)
        package_issues = _report_issue_dicts(package_report, kind="package")
        document_issues = _report_issue_dicts(document_report, kind="schema")
        recovery = _recovery_summary(
            plan_validation=plan_validation,
            package_issues=package_issues,
            document_issues=document_issues,
            gate_results=gate_results,
        )
        profiles = _profile_reports(
            document,
            normalized_plan=normalized_plan,
            quality_profile=quality_profile,
        )
        if (
            "operating_plan" in profiles
            and not profiles["operating_plan"].get("pass", False)
        ):
            gaps.append("operating plan quality failed")

        document_type = ""
        if isinstance(plan, Mapping):
            document_type = _plan_document_type(plan)
        elif normalized_plan is not None:
            document_type = str(normalized_plan.metadata.get("document_type", "") or "")
        gongmun_structure: dict[str, Any] | None = None
        if _DOCTYPE_TO_PROFILE.get(document_type.strip()) == "official_notice":
            from ..compliance import (
                inspect_official_document_style as _gongmun_lint,
            )

            gongmun_structure = _gongmun_lint(document, document_type="공문")
            if not gongmun_structure.get("structure_pass", True):
                gaps.append("공문 structure gate failed")
        korean_proofing_status = _korean_proofing_status(plan, normalized_plan)
        if _source_changed_during_inspection(path, source_payload):
            gaps.append("source changed during inspection")
            render_checked = False
        return {
            "report_version": AUTHORING_REPORT_VERSION,
            "schemaVersion": DOCUMENT_PLAN_SCHEMA_VERSION,
            "plan_validation": plan_validation,
            "pass": not gaps,
            "korean_proofing_status": korean_proofing_status,
            "gongmun_structure": gongmun_structure,
            "block_counts": _block_counts(normalized_plan),
            "document": {
                "paragraph_count": len(document.paragraphs),
                "non_empty_paragraph_count": len(non_empty_texts),
                "table_count": table_count,
                "page_break_count": page_break_count,
            },
            "render_checked": render_checked,
            "visual_complete": visual_complete,
            "source_content_hash": source_hash,
            "validation": {
                "reopened": reopened,
                "validate_package": {
                    "ok": bool(getattr(package_report, "ok", False)),
                    "errors": _report_errors(package_report),
                    "issues": package_issues,
                },
                "validate_document": {
                    "ok": bool(getattr(document_report, "ok", False)),
                    "errors": _report_errors(document_report),
                    "issues": document_issues,
                },
            },
            "content_evidence": _content_evidence(gates, full_text=full_text),
            "quality_gates": gate_results,
            "style_token_usage": style_usage,
            "recovery": recovery,
            "profiles": profiles,
            "visual_review_required": bool(gates.get("visualReviewRequired", True)) and visual_complete is not True,
            "gaps": gaps,
        }
    finally:
        if close_doc:
            document.close()


def inspect_operating_plan_quality(
    source: str | Path | HwpxDocument,
    *,
    plan: Mapping[str, Any] | DocumentPlan | None = None,
    profile: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a deterministic operating-plan quality report for generated HWPX."""

    normalized_plan: DocumentPlan | None = None
    if plan is not None:
        if isinstance(plan, DocumentPlan):
            normalized_plan = plan
        else:
            validation = validate_document_plan(plan)
            if validation.ok:
                normalized_plan = normalize_document_plan(plan)

    path: Path | None = None
    close_doc = False
    if isinstance(source, HwpxDocument):
        document = source
    else:
        path = Path(source)
        document = HwpxDocument.open(path)
        close_doc = True

    try:
        return _inspect_operating_plan_quality(
            document,
            normalized_plan=normalized_plan,
            profile=profile,
        )
    finally:
        if close_doc:
            document.close()


def _validate_block(raw_block: Any, *, index: int) -> list[PlanValidationIssue]:
    path = f"blocks[{index}]"
    if not isinstance(raw_block, Mapping):
        return [
            _plan_issue(
                "block_not_object",
                path,
                f"{path} must be a mapping",
                suggestion="Replace this block with a JSON object containing a supported type.",
            )
        ]

    issues: list[PlanValidationIssue] = []
    block_type = str(raw_block.get("type") or "").strip()
    if block_type not in _SUPPORTED_BLOCK_TYPES:
        return [
            _plan_issue(
                "unsupported_block_type",
                f"{path}.type",
                f"{path}.type is unsupported: {block_type!r}",
                suggestion=(
                    "Use one of: heading, paragraph, bullets, table, "
                    "page_break, memo."
                ),
            )
        ]

    if block_type == "heading":
        issues.extend(_validate_heading_block(raw_block, path=path))
        issues.extend(_computed_field_issues(raw_block.get("text"), path=f"{path}.text"))
    elif block_type == "paragraph":
        issues.extend(_validate_paragraph_block(raw_block, path=path))
        issues.extend(_computed_field_issues(raw_block.get("text"), path=f"{path}.text"))
        for run_index, run in enumerate(raw_block.get("runs") or []):
            if isinstance(run, Mapping):
                issues.extend(
                    _computed_field_issues(
                        run.get("text"),
                        path=f"{path}.runs[{run_index}].text",
                    )
                )
    elif block_type == "bullets":
        entries, item_issues = _bullet_entries(
            raw_block.get("items") or raw_block.get("bullets"), path=f"{path}.items"
        )
        issues.extend(item_issues)
        if not entries and not any(issue.severity == "error" for issue in item_issues):
            issues.append(
                _plan_issue(
                    "missing_bullet_items",
                    f"{path}.items",
                    f"{path}.items must be a non-empty list",
                    suggestion="Add a non-empty items array, or use a paragraph block instead.",
                )
            )
        for text, _depth, item_path in entries:
            issues.extend(_computed_field_issues(text, path=item_path))
    elif block_type == "table":
        column_keys, column_issues = _validate_table_columns(raw_block.get("columns"), path=path)
        issues.extend(column_issues)
        issues.extend(_validate_table_rows(raw_block.get("rows"), column_keys, path=path))
        raw_rows = raw_block.get("rows")
        issues.extend(
            _validate_table_cell_styles(
                raw_block.get("cellStyles"),
                column_keys,
                len(raw_rows) if isinstance(raw_rows, list) else 0,
                path=path,
            )
        )
        issues.extend(_computed_field_issues(raw_block.get("caption"), path=f"{path}.caption"))
        issues.extend(_computed_field_issues(raw_block.get("unit"), path=f"{path}.unit"))
        table_profile = str(raw_block.get("tableProfile") or "").strip()
        if table_profile and table_profile not in _SUPPORTED_TABLE_PROFILES:
            issues.append(
                _plan_issue(
                    "unknown_table_profile",
                    f"{path}.tableProfile",
                    f"{path}.tableProfile is unknown: {table_profile!r}",
                    severity="warning",
                    suggestion="Use tableProfile='government' or omit tableProfile.",
                )
            )
        for column_index, column in enumerate(raw_block.get("columns") or []):
            if isinstance(column, Mapping):
                issues.extend(
                    _computed_field_issues(
                        column.get("label"),
                        path=f"{path}.columns[{column_index}].label",
                    )
                )
        for row_index, row in enumerate(raw_block.get("rows") or []):
            if isinstance(row, Mapping):
                for key, value in row.items():
                    if isinstance(value, Mapping):
                        value = value.get("text", value.get("value"))
                    issues.extend(
                        _computed_field_issues(
                            value,
                            path=f"{path}.rows[{row_index}].{key}",
                        )
                    )
    elif block_type == "memo":
        issues.extend(_validate_required_text_fields(raw_block, path=path, fields=("text", "memo")))
        issues.extend(_computed_field_issues(raw_block.get("text"), path=f"{path}.text"))
        issues.extend(_computed_field_issues(raw_block.get("memo"), path=f"{path}.memo"))

    return issues


def _validate_heading_block(raw_block: Mapping[str, Any], *, path: str) -> list[PlanValidationIssue]:
    issues = _validate_required_text_fields(raw_block, path=path, fields=("text",))
    if "level" not in raw_block or raw_block.get("level") in (None, ""):
        return issues
    try:
        level = int(cast(Any, raw_block.get("level")))
    except (TypeError, ValueError):
        issues.append(
            _plan_issue(
                "invalid_heading_level",
                f"{path}.level",
                f"{path}.level must be between 1 and 3",
                suggestion="Use level 1, 2, or 3.",
            )
        )
        return issues
    if level < 1 or level > 3:
        issues.append(
            _plan_issue(
                "invalid_heading_level",
                f"{path}.level",
                f"{path}.level must be between 1 and 3",
                suggestion="Use level 1, 2, or 3.",
            )
        )
    return issues


#: Keys a v1 paragraph accepts syntactically but cannot honour.
#:
#: v1 is the role-driven design plan: presentation follows ``role``
#: (heading/body/info), and the plan has no direct-formatting model. v2 is the
#: direct-formatting plan and does honour these. Silently dropping them made a
#: plan that asked for a centred 기관명 validate clean and render flush left,
#: so they are reported instead.
_V1_UNSUPPORTED_PARAGRAPH_KEYS = ("align",)


def _validate_paragraph_block(raw_block: Mapping[str, Any], *, path: str) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    for key in _V1_UNSUPPORTED_PARAGRAPH_KEYS:
        if raw_block.get(key) is not None:
            issues.append(
                _plan_issue(
                    f"unsupported_v1_{key}",
                    f"{path}.{key}",
                    (
                        f"{path}.{key} is ignored by "
                        f"{DOCUMENT_PLAN_SCHEMA_VERSION}: this schema derives "
                        "presentation from role, not from direct formatting"
                    ),
                    severity="warning",
                    suggestion=(
                        f"Use {DOCUMENT_PLAN_V2_SCHEMA_VERSION}, which honours "
                        f"{key}, or drop the key."
                    ),
                )
            )
    text = str(raw_block.get("text") or "").strip()
    runs = raw_block.get("runs")
    has_rich_runs = False
    if runs is not None:
        if not isinstance(runs, list):
            issues.append(
                _plan_issue(
                    "invalid_runs",
                    f"{path}.runs",
                    f"{path}.runs must be a list of run objects",
                    suggestion="Use runs=[{'text': '...', 'bold': true, 'color': '#1F3864'}].",
                )
            )
        else:
            for run_index, run in enumerate(runs):
                run_path = f"{path}.runs[{run_index}]"
                if not isinstance(run, Mapping):
                    issues.append(
                        _plan_issue(
                            "invalid_run",
                            run_path,
                            f"{run_path} must be a mapping",
                            suggestion="Use a run object with text and optional bold/color fields.",
                        )
                    )
                    continue
                if str(run.get("text") or "").strip():
                    has_rich_runs = True
    if not text and not has_rich_runs:
        issues.extend(_validate_required_text_fields(raw_block, path=path, fields=("text",)))
    style = str(raw_block.get("style") or "body").strip() or "body"
    if style not in _SUPPORTED_STYLE_TOKENS:
        issues.append(
            _plan_issue(
                "unknown_style_token",
                f"{path}.style",
                f"{path}.style is unknown: {style!r}",
                severity="warning",
                suggestion=(
                    "Use body, title, subtitle, heading, bullet, "
                    "table_header, table_cell, or omit style."
                ),
            )
        )
    return issues


def _validate_required_text_fields(
    raw_block: Mapping[str, Any],
    *,
    path: str,
    fields: tuple[str, ...],
) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    for field_name in fields:
        value = str(raw_block.get(field_name) or "").strip()
        if value:
            continue
        issues.append(
            _plan_issue(
                "missing_text",
                f"{path}.{field_name}",
                f"{path}.{field_name} is required",
                suggestion=f"Add non-empty {field_name} text.",
            )
        )
    return issues


def _validate_table_columns(
    value: Any,
    *,
    path: str,
) -> tuple[list[str], list[PlanValidationIssue]]:
    issues: list[PlanValidationIssue] = []
    if not isinstance(value, list) or not value:
        return [], [
            _plan_issue(
                "missing_table_columns",
                f"{path}.columns",
                f"{path}.columns must be a non-empty list",
                suggestion="Add column objects with unique key values and optional labels.",
            )
        ]

    column_keys: list[str] = []
    seen: set[str] = set()
    for col_index, raw_column in enumerate(value):
        column_path = f"{path}.columns[{col_index}]"
        if not isinstance(raw_column, Mapping):
            issues.append(
                _plan_issue(
                    "invalid_table_column",
                    column_path,
                    f"{column_path} must be a mapping",
                    suggestion="Use an object such as {'key': 'item', 'label': 'Item'}.",
                )
            )
            continue

        key = str(raw_column.get("key") or "").strip()
        if not key:
            issues.append(
                _plan_issue(
                    "missing_table_column_key",
                    f"{column_path}.key",
                    f"{column_path}.key is required",
                    suggestion="Add a stable, unique key such as 'item' or 'amount'.",
                )
            )
        elif key in seen:
            issues.append(
                _plan_issue(
                    "duplicate_table_column_key",
                    f"{column_path}.key",
                    f"{path}.columns contains duplicate key: {key!r}",
                    suggestion=f"Rename or remove the duplicate column key {key!r}.",
                )
            )
        else:
            seen.add(key)
            column_keys.append(key)

        if "widthWeight" in raw_column:
            try:
                width_weight = int(cast(Any, raw_column.get("widthWeight")))
            except (TypeError, ValueError):
                width_weight = 0
            if width_weight <= 0:
                issues.append(
                    _plan_issue(
                        "invalid_width_weight",
                        f"{column_path}.widthWeight",
                        f"{column_path}.widthWeight should be a positive integer",
                        severity="warning",
                        suggestion="Use a positive integer; the current value will be coerced to 1.",
                    )
                )
    return column_keys, issues


def _validate_table_rows(
    value: Any,
    column_keys: list[str],
    *,
    path: str,
) -> list[PlanValidationIssue]:
    if not isinstance(value, list) or not value:
        return [
            _plan_issue(
                "missing_table_rows",
                f"{path}.rows",
                f"{path}.rows must be a non-empty list",
                suggestion="Add at least one row object whose keys match the table columns.",
            )
        ]

    issues: list[PlanValidationIssue] = []
    for row_index, raw_row in enumerate(value):
        row_path = f"{path}.rows[{row_index}]"
        if not isinstance(raw_row, Mapping):
            issues.append(
                _plan_issue(
                    "invalid_table_row",
                    row_path,
                    f"{row_path} must be a mapping",
                    suggestion="Use a row object whose keys match the table columns.",
                )
            )
            continue
        if not column_keys:
            continue
        row_keys = {str(key) for key in raw_row.keys()}
        missing_keys = [key for key in column_keys if key not in row_keys]
        if missing_keys:
            issues.append(
                _plan_issue(
                    "table_row_missing_cells",
                    row_path,
                    f"{row_path} is missing cells for columns: {', '.join(missing_keys)}",
                    severity="warning",
                    suggestion=(
                        "Add keys "
                        + ", ".join(repr(key) for key in missing_keys)
                        + " or accept blank generated cells."
                    ),
                )
            )
        extra_keys = sorted(row_keys - set(column_keys))
        if extra_keys:
            issues.append(
                _plan_issue(
                    "table_row_extra_cells",
                    row_path,
                    f"{row_path} has cells that do not match columns: {', '.join(extra_keys)}",
                    severity="warning",
                    suggestion=(
                        "Remove ignored keys: "
                        + ", ".join(repr(key) for key in extra_keys)
                        + "."
                    ),
                )
            )
    return issues


def _validate_table_cell_styles(
    value: Any,
    column_keys: list[str],
    row_count: int,
    *,
    path: str,
) -> list[PlanValidationIssue]:
    """Check ``cellStyles``: per-cell fill and text colours of body rows."""

    if value is None:
        return []
    styles_path = f"{path}.cellStyles"
    if not isinstance(value, list):
        return [
            _plan_issue(
                "invalid_cell_styles",
                styles_path,
                f"{styles_path} must be a list",
                suggestion='Use [{"row": 0, "column": "<key>", "fillColor": "#RRGGBB"}].',
            )
        ]
    issues: list[PlanValidationIssue] = []
    for style_index, raw_style in enumerate(value):
        style_path = f"{styles_path}[{style_index}]"
        if not isinstance(raw_style, Mapping):
            issues.append(
                _plan_issue(
                    "invalid_cell_style",
                    style_path,
                    f"{style_path} must be a mapping",
                    suggestion="Give row, column and fillColor and/or textColor.",
                )
            )
            continue
        row = raw_style.get("row")
        if isinstance(row, bool) or not isinstance(row, int) or not 0 <= row < row_count:
            issues.append(
                _plan_issue(
                    "invalid_cell_style_row",
                    f"{style_path}.row",
                    f"{style_path}.row must be a row index from 0 to {row_count - 1}",
                    suggestion="Count rows from 0 in the rows array; the header row is not counted.",
                )
            )
        column = str(raw_style.get("column") or "")
        if column_keys and column not in column_keys:
            issues.append(
                _plan_issue(
                    "invalid_cell_style_column",
                    f"{style_path}.column",
                    f"{style_path}.column is not a column key: {column!r}",
                    suggestion="Use one of: " + ", ".join(repr(key) for key in column_keys) + ".",
                )
            )
        colors = [key for key in ("fillColor", "textColor") if raw_style.get(key) is not None]
        if not colors:
            issues.append(
                _plan_issue(
                    "missing_cell_style_color",
                    style_path,
                    f"{style_path} must set fillColor or textColor",
                    suggestion="Add fillColor and/or textColor as #RRGGBB.",
                )
            )
        for key in colors:
            if _plan_hex_color(raw_style.get(key)) is None:
                issues.append(
                    _plan_issue(
                        "invalid_cell_style_color",
                        f"{style_path}.{key}",
                        f"{style_path}.{key} must be a #RRGGBB colour",
                        suggestion="Use six hex digits, with or without a leading #.",
                    )
                )
    return issues


def _plan_hex_color(value: Any) -> str | None:
    """Return ``#RRGGBB`` (upper case) for a six-digit hex colour, else None."""

    match = _PLAN_HEX_COLOR_RE.fullmatch(str(value or "").strip())
    return f"#{match.group(1).upper()}" if match else None


def _validate_quality_gates(gates: Mapping[str, Any]) -> list[PlanValidationIssue]:
    issues: list[PlanValidationIssue] = []
    for key, value in gates.items():
        gate = str(key)
        path = f"qualityGates.{gate}"
        if gate in _BOOLEAN_QUALITY_GATES:
            if not isinstance(value, bool):
                issues.append(
                    _plan_issue(
                        "invalid_quality_gate_type",
                        path,
                        f"{path} must be a boolean",
                        suggestion=f"Use true or false for {gate}.",
                    )
                )
            continue
        if gate in _INTEGER_QUALITY_GATES:
            try:
                minimum = int(value)
            except (TypeError, ValueError):
                minimum = 0
            if minimum < 1:
                issues.append(
                    _plan_issue(
                        "invalid_quality_gate_minimum",
                        path,
                        f"{path} must be a positive integer",
                        suggestion=f"Use a positive integer for {gate}.",
                    )
                )
            continue
        if gate in _LIST_QUALITY_GATES:
            values = _string_list(value)
            raw_count = len(value) if isinstance(value, list) else 0
            if not values or len(values) != raw_count:
                issues.append(
                    _plan_issue(
                        "invalid_required_text",
                        path,
                        f"{path} must be a non-empty list of non-empty strings",
                        suggestion="Provide required text snippets such as section headings.",
                    )
                )
            continue
    return issues


def _normalize_block(raw_block: Any, *, index: int) -> DocumentBlock:
    if not isinstance(raw_block, Mapping):
        raise TypeError(f"blocks[{index}] must be a mapping")
    block_type = str(raw_block.get("type") or "").strip()
    if block_type not in {"heading", "paragraph", "bullets", "table", "page_break", "memo"}:
        raise ValueError(f"blocks[{index}].type is unsupported: {block_type!r}")

    if block_type == "heading":
        level = _int_value(raw_block.get("level", 1), default=1)
        if level < 1 or level > 3:
            raise ValueError(f"blocks[{index}].level must be between 1 and 3")
        text = _required_text(raw_block, "text", index)
        return DocumentBlock("heading", {"level": level, "text": replace_computed_fields(text)})

    if block_type == "paragraph":
        runs = _normalize_paragraph_runs(raw_block.get("runs"), index=index)
        text = (
            replace_computed_fields(str(raw_block.get("text") or ""))
            if runs
            else replace_computed_fields(_required_text(raw_block, "text", index))
        )
        data: dict[str, Any] = {
            "text": text,
            "style": str(raw_block.get("style") or "body").strip() or "body",
        }
        if runs:
            data["runs"] = runs
        return DocumentBlock(
            "paragraph",
            data,
        )

    if block_type == "bullets":
        return _normalize_bullets_block(raw_block, index=index)

    if block_type == "table":
        columns = _normalize_columns(raw_block.get("columns"), index=index)
        rows = _normalize_rows(raw_block.get("rows"), columns, index=index)
        caption = replace_computed_fields(normalize_cell_text(raw_block.get("caption")))
        unit = replace_computed_fields(normalize_cell_text(raw_block.get("unit")))
        table_profile = str(raw_block.get("tableProfile") or "").strip()
        columns = [
            {**column, "label": replace_computed_fields(normalize_cell_text(column["label"]))}
            for column in columns
        ]
        rows = [
            {key: replace_computed_fields(value) for key, value in row.items()}
            for row in rows
        ]
        table_data: dict[str, Any] = {
            "caption": caption,
            "columns": columns,
            "rows": rows,
            **_plan_table_header_extras(raw_block),
        }
        if unit:
            table_data["unit"] = unit
        if table_profile:
            table_data["tableProfile"] = table_profile
        return DocumentBlock("table", {**table_data, **_plan_table_cell_style_extras(raw_block)})

    if block_type == "memo":
        return DocumentBlock(
            "memo",
            {
                "text": replace_computed_fields(_required_text(raw_block, "text", index)),
                "memo": replace_computed_fields(_required_text(raw_block, "memo", index)),
            },
        )

    return DocumentBlock("page_break", {})


def _normalize_bullets_block(raw_block: Mapping[str, Any], *, index: int) -> DocumentBlock:
    items, depths = _bullet_texts_and_depths(
        raw_block.get("items") or raw_block.get("bullets"), path=f"blocks[{index}].items"
    )
    if not items:
        raise ValueError(f"blocks[{index}].items must be a non-empty list")
    data: dict[str, Any] = {"items": [replace_computed_fields(item) for item in items]}
    if any(depths):
        # Nested items (children): the depth of each item, which a list without them leaves out.
        data["levels"] = depths
    return DocumentBlock("bullets", data)


def _normalize_paragraph_runs(value: Any, *, index: int) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"blocks[{index}].runs must be a list")
    runs: list[dict[str, Any]] = []
    for run_index, raw_run in enumerate(value):
        if not isinstance(raw_run, Mapping):
            raise ValueError(f"blocks[{index}].runs[{run_index}] must be a mapping")
        text = replace_computed_fields(str(raw_run.get("text") or ""))
        if not text:
            continue
        run: dict[str, Any] = {"text": text}
        if "bold" in raw_run:
            run["bold"] = bool(raw_run.get("bold"))
        if "color" in raw_run:
            color = _optional_str(raw_run.get("color"))
            if color is not None:
                run["color"] = color
        runs.append(run)
    return runs


def _normalize_v2_builder_document(plan: Mapping[str, Any]) -> BuilderDocument:
    metadata = plan.get("metadata") or {}
    builder_metadata = None
    if isinstance(metadata, Mapping):
        title = str(metadata.get("title") or plan.get("title") or "").strip()
        author = str(metadata.get("author") or "").strip()
        organization = str(metadata.get("organization") or "").strip()
        if title or author or organization:
            builder_metadata = BuilderMetadata(
                title=title,
                author=author,
                organization=organization,
            )
    top_blocks = _v2_top_level_blocks(plan)
    raw_sections = [{"blocks": top_blocks}] if top_blocks is not None else plan.get("sections") or []
    return BuilderDocument(
        sections=tuple(
            _normalize_v2_section(raw_section, index=index)
            for index, raw_section in enumerate(raw_sections)
        ),
        metadata=builder_metadata,
        visual_review_required=_optional_bool(plan.get("visualReviewRequired")),
        preset=str(plan.get("preset") or plan.get("stylePreset") or DEFAULT_STYLE_PRESET).strip()
        or DEFAULT_STYLE_PRESET,
    )


def _normalize_v2_section(raw_section: Any, *, index: int) -> BuilderSection:
    if not isinstance(raw_section, Mapping):
        raise TypeError(f"sections[{index}] must be a mapping")
    raw_blocks = raw_section.get("blocks", raw_section.get("children"))
    children: list[Any] = []
    for block_index, raw_block in enumerate(raw_blocks or []):
        normalized = _normalize_v2_block(raw_block, path=f"sections[{index}].blocks[{block_index}]")
        if isinstance(normalized, tuple):
            children.extend(normalized)
        else:
            children.append(normalized)
    return BuilderSection(
        children=tuple(children),
        page=_normalize_v2_page(raw_section.get("page")),
        margins=_normalize_v2_margins(raw_section.get("margins")),
        header=_normalize_v2_header_footer(raw_section.get("header"), kind="header"),
        footer=_normalize_v2_header_footer(raw_section.get("footer"), kind="footer"),
    )


def _normalize_v2_page(value: Any) -> BuilderPageSize | None:
    if not isinstance(value, Mapping):
        return None
    preset = str(value.get("preset") or "").strip().upper()
    if preset == "A4":
        return BuilderPageSize.A4
    width = _float_value(value.get("widthMm", value.get("width_mm")), default=210)
    height = _float_value(value.get("heightMm", value.get("height_mm")), default=297)
    orientation = str(value.get("orientation") or "PORTRAIT").strip() or "PORTRAIT"
    # Hancom's own landscape values, as read from a document: WIDELY is
    # portrait, NARROWLY landscape. Hand the builder the plain names so every
    # python-hwpx version draws the same page.
    orientation = {"WIDELY": "PORTRAIT", "NARROWLY": "LANDSCAPE"}.get(orientation.upper(), orientation)
    return BuilderPageSize(width_mm=width, height_mm=height, orientation=orientation)


def _normalize_v2_margins(value: Any) -> BuilderMargins | None:
    if not isinstance(value, Mapping):
        return None
    return BuilderMargins(
        top_mm=_float_value(value.get("topMm", value.get("top_mm")), default=20),
        right_mm=_float_value(value.get("rightMm", value.get("right_mm")), default=20),
        bottom_mm=_float_value(value.get("bottomMm", value.get("bottom_mm")), default=20),
        left_mm=_float_value(value.get("leftMm", value.get("left_mm")), default=20),
        header_mm=_float_value(value.get("headerMm", value.get("header_mm")), default=10),
        footer_mm=_float_value(value.get("footerMm", value.get("footer_mm")), default=10),
        gutter_mm=_float_value(value.get("gutterMm", value.get("gutter_mm")), default=0),
    )


@overload
def _normalize_v2_header_footer(
    value: Any, *, kind: Literal["header"]
) -> BuilderHeader | None: ...


@overload
def _normalize_v2_header_footer(
    value: Any, *, kind: Literal["footer"]
) -> BuilderFooter | None: ...


def _normalize_v2_header_footer(
    value: Any, *, kind: Literal["header", "footer"]
) -> BuilderHeader | BuilderFooter | None:
    if not isinstance(value, Mapping):
        return None
    children = tuple(_normalize_v2_header_footer_child(child) for child in value.get("children") or [])
    if kind == "header":
        return BuilderHeader(children=children)
    return BuilderFooter(children=children)


def _normalize_v2_header_footer_child(value: Any) -> BuilderParagraph | BuilderPageNumber:
    if not isinstance(value, Mapping):
        raise TypeError("header/footer children must be mappings")
    child_type = str(value.get("type") or "paragraph").strip()
    if child_type == "page_number":
        return BuilderPageNumber(format=str(value.get("format") or "page"))
    if child_type != "paragraph":
        raise ValueError(f"unsupported header/footer child type: {child_type!r}")
    children = tuple(_normalize_v2_paragraph_child(child) for child in value.get("children") or [])
    return BuilderParagraph(
        text=replace_computed_fields(str(value.get("text") or "")),
        children=children,
        align=_optional_str(value.get("align")),
    )


def _normalize_v2_paragraph_child(value: Any) -> BuilderRun | BuilderPageNumber:
    if not isinstance(value, Mapping):
        raise TypeError("paragraph children must be mappings")
    child_type = str(value.get("type") or "run").strip()
    if child_type == "page_number":
        return BuilderPageNumber(format=str(value.get("format") or "page"))
    if child_type != "run":
        raise ValueError(f"unsupported paragraph child type: {child_type!r}")
    return BuilderRun(
        text=replace_computed_fields(str(value.get("text") or "")),
        bold=bool(value.get("bold", False)),
        italic=bool(value.get("italic", False)),
        underline=bool(value.get("underline", False)),
        color=_optional_str(value.get("color")),
        font=_optional_str(value.get("font")),
        size=_optional_number(value.get("size")),
        highlight=_optional_str(value.get("highlight")),
        strike=bool(value.get("strike", False)),
    )


def _normalize_v2_block(raw_block: Any, *, path: str) -> Any:
    if not isinstance(raw_block, Mapping):
        raise TypeError(f"{path} must be a mapping")
    block_type = str(raw_block.get("type") or "").strip()
    if block_type == "heading":
        return BuilderHeading(
            level=_int_value(raw_block.get("level", 1), default=1),
            text=replace_computed_fields(str(raw_block.get("text") or "")),
        )
    if block_type == "paragraph":
        raw_children = raw_block.get("children")
        if raw_children is None:
            raw_children = raw_block.get("runs")
        children = tuple(
            child
            for child in (_normalize_v2_paragraph_child(child) for child in raw_children or [])
            if isinstance(child, BuilderRun)
        )
        return BuilderParagraph(
            text=replace_computed_fields(str(raw_block.get("text") or "")),
            children=children,
            align=_optional_str(raw_block.get("align")),
            style=_optional_str(raw_block.get("style")),
        )
    if block_type in {"bullets", "bullet"}:
        return _normalize_v2_bullets(raw_block, path=path)
    if block_type in {"numbered_list", "numberedList"}:
        return BuilderNumberedList(
            items=tuple(replace_computed_fields(item) for item in _string_list(raw_block.get("items"))),
            level=_int_value(raw_block.get("level", 0), default=0),
        )
    if block_type == "table":
        return _PlanBuilderTable(
            header=tuple(replace_computed_fields(str(item)) for item in raw_block.get("header") or ()),
            rows=tuple(
                tuple(replace_computed_fields(str(cell)) for cell in row)
                for row in raw_block.get("rows") or ()
            ),
            merges=tuple(str(item) for item in raw_block.get("merges") or ()),
            header_shading=_optional_str(raw_block.get("headerShading", raw_block.get("header_shading"))),
            column_widths=tuple(
                _optional_number(item) or 0
                for item in raw_block.get("columnWidths", raw_block.get("column_widths")) or ()
            ),
        )
    if block_type in {"approval_box", "approvalBox"}:
        labels = tuple(replace_computed_fields(str(item)) for item in _string_list(raw_block.get("labels")))
        return BuilderApprovalBox(
            labels=labels or None,
            approver_rows=_int_value(
                raw_block.get("approverRows", raw_block.get("approver_rows")),
                default=2,
            ),
            delegated=(
                replace_computed_fields(str(raw_block.get("delegated")))
                if raw_block.get("delegated") is not None
                else None
            ),
            header_shading=str(raw_block.get("headerShading", raw_block.get("header_shading")) or "EAF1FB"),
        )
    if block_type in {"image_grid", "imageGrid"}:
        return _image_grid_builder_nodes(raw_block)
    if block_type == "image":
        return BuilderImage(
            path=str(raw_block.get("path") or ""),
            width_mm=_optional_number(raw_block.get("widthMm", raw_block.get("width_mm"))),
            align=_optional_str(raw_block.get("align")),
            caption=(
                replace_computed_fields(str(raw_block.get("caption")))
                if raw_block.get("caption") is not None
                else None
            ),
            image_format=_optional_str(raw_block.get("imageFormat", raw_block.get("image_format"))),
        )
    if block_type == "toc":
        if bool(raw_block.get("native")):
            # M9-full FR-005: lower to the Hancom-native TABLEOFCONTENTS field
            # (M7 contract) instead of the static plaintext list. Entries are
            # generated from the document's outline headings after the whole
            # plan is composed; any static "entries" are ignored (Hancom
            # regenerates the region on open with dirty=1).
            native_kwargs: dict[str, Any] = {}
            if raw_block.get("title"):
                native_kwargs["title"] = replace_computed_fields(str(raw_block["title"]))
            return BuilderNativeToc(
                level=_int_value(raw_block.get("level", 2), default=2),
                leader=_int_value(raw_block.get("leader", 3), default=3),
                hyperlink=bool(raw_block.get("hyperlink", True)),
                dirty=bool(raw_block.get("dirty", True)),
                **native_kwargs,
            )
        return BuilderToc(
            title=replace_computed_fields(str(raw_block.get("title") or "목차")),
            entries=tuple(
                {**entry, "text": replace_computed_fields(str(entry.get("text") or ""))}
                for entry in raw_block.get("entries") or ()
                if isinstance(entry, Mapping)
            ),
        )
    if block_type in {"page_break", "pageBreak"}:
        return BuilderPageBreak()
    raise ValueError(f"{path}.type is unsupported: {block_type!r}")


def _normalize_v2_bullets(raw_block: Mapping[str, Any], *, path: str) -> BuilderBullet:
    texts, depths = _bullet_texts_and_depths(raw_block.get("items"), path=f"{path}.items")
    level = _int_value(raw_block.get("level", 0), default=0)
    items = tuple(replace_computed_fields(item) for item in texts)
    style = _optional_str(raw_block.get("style"))
    if any(depths):
        return _NestedBullet(items=items, level=level, style=style, levels=tuple(level + depth for depth in depths))
    return BuilderBullet(items=items, level=level, style=style)


def _image_grid_builder_nodes(raw_block: Mapping[str, Any]) -> tuple[Any, ...]:
    block = build_image_grid(
        [
            {
                "path": str(image.get("path") or ""),
                "caption": replace_computed_fields(str(image.get("caption") or "")),
            }
            for image in raw_block.get("images") or ()
            if isinstance(image, Mapping)
        ],
        columns=_int_value(raw_block.get("columns"), default=2),
        image_width_mm=_optional_number(raw_block.get("imageWidthMm", raw_block.get("image_width_mm"))),
    )
    columns = int(block["columns"])
    images = list(block["images"])
    rows: list[tuple[str, ...]] = []
    for offset in range(0, len(images), columns):
        row = []
        for image_index, image in enumerate(images[offset : offset + columns], start=offset + 1):
            row.append(f"{image_index}. {image['caption']} ({Path(str(image['path'])).name})")
        row.extend("" for _ in range(columns - len(row)))
        rows.append(tuple(row))
    image_width = _optional_number(raw_block.get("imageWidthMm", raw_block.get("image_width_mm")))
    nodes: list[Any] = [
        BuilderTable(
            header=tuple(f"사진 {index + 1}" for index in range(columns)),
            rows=tuple(rows),
            header_shading=_optional_str(raw_block.get("headerShading", raw_block.get("header_shading"))) or "EAF1FB",
            column_widths=tuple(1 for _ in range(columns)),
        )
    ]
    for image_index, image in enumerate(images, start=1):
        nodes.append(
            BuilderImage(
                path=str(image["path"]),
                width_mm=image_width,
                align=_optional_str(raw_block.get("align")) or "center",
                caption=f"{image_index}. {image['caption']}",
            )
        )
    return tuple(nodes)


def _lower_plan_to_builder_document(plan: DocumentPlan) -> BuilderDocument:
    """Lower a normalized document plan to builder nodes.

    v1 authoring keeps its historical title, metadata, style-token, and memo
    rendering contracts, so this helper lowers the body blocks into public
    builder nodes while ``create_document_from_plan`` supplies the existing
    document-level framing.
    """

    if plan.builder_document is not None:
        return plan.builder_document
    children: list[Any] = []
    for block in plan.blocks:
        children.extend(_block_to_builder_nodes(block))
    return BuilderDocument(sections=(BuilderSection(children=tuple(children)),))


@dataclass(frozen=True)
class _PlanCellStyle:
    """Fill and text colour of one body cell (``row`` counts from the first body row)."""

    row: int
    col: int
    fill_color: str | None = None
    text_color: str | None = None


@dataclass(frozen=True)
class _PlanTable(BuilderTable):
    """A v1 plan table: the public builder table plus the plan's ``cellStyles``, its columns'
    alignments, and whether the plan gave the columns widths of its own (``widthWeight``)."""

    cell_styles: tuple[_PlanCellStyle, ...] = ()
    aligns: tuple[str | None, ...] = ()
    given_widths: bool = False


@dataclass(frozen=True, repr=False)
class _PlanBuilderTable(BuilderTable):
    """A v2 plan's table. One that gives a look of its own (header shading, column widths, merged
    cells) is drawn as given, and its header row still takes the table look's: bold, centred,
    shaded (its own shading, else the look's), repeated on each page. Without widths of its own its
    columns are as wide as their text needs, as the table look's are."""

    def __repr__(self) -> str:
        # The public Table's: a builder document seeds its ids from its repr, so a plan's table
        # keeps the ids (and the bytes) it had.
        return repr(BuilderTable(**{item.name: getattr(self, item.name) for item in dataclass_fields(BuilderTable)}))

    def _finish_given_look(self, document: HwpxDocument, table: Any, rows: list[list[str]]) -> None:
        from ...markdown._import import fit_column_widths, header_row_look

        cols = table.column_count
        if not self.column_widths:
            fit_column_widths(table, rows)
        if self.header:
            header_row_look(document, table, cols, shading=self.header_shading)


@dataclass(frozen=True)
class _NestedBullet(BuilderBullet):
    """A bullets block whose items nest (``children``): ``levels`` gives each item's list level.

    Each level has its own bullet (the preset's for that level) and stands one step
    (``_NESTED_BULLET_STEP``) further right than the block's own level, as a Markdown look draws a
    list inside a list."""

    levels: tuple[int, ...] = ()

    def lower(
        self,
        document: HwpxDocument,
        *,
        section_index: int = 0,
        preset: Any = None,
    ) -> None:
        from .builder.core import _BuilderPreset, _computed_text

        style_preset = preset or _BuilderPreset()
        deepest = max((*self.levels, self.level))
        refs = document.styles.ensure_numbering(
            kind="bullet",
            levels=[
                {"char": style_preset.bullet_char(level=index, style=self.style if index == self.level else None)}
                for index in range(deepest + 1)
            ],
        )
        shapes = _nested_list_shapes(document, refs, base_level=self.level)
        for item, level in zip(self.items, self.levels):
            document.add_paragraph(
                _computed_text(item),
                section=section_index,
                para_pr_id_ref=shapes[level],
                inherit_style=False,
            )


def _nested_list_shapes(document: HwpxDocument, refs: Sequence[str], *, base_level: int) -> dict[int, str]:
    """The paragraph shape of each list level of *refs* (a level's bullet, from
    ``ensure_numbering``): a level below *base_level* stands ``_NESTED_BULLET_STEP`` further right
    for each level it is below."""

    shapes: dict[int, str] = {}
    for level, ref in enumerate(refs):
        indent = (level - base_level) * _NESTED_BULLET_STEP
        shapes[level] = (
            document.styles.ensure_paragraph_format(base_para_pr_id_ref=ref, margins={"left": indent})
            if indent > 0
            else ref
        )
    return shapes


def _block_to_builder_nodes(block: DocumentBlock) -> tuple[Any, ...]:
    if block.type == "heading":
        return (
            BuilderHeading(
                level=int(block.data["level"]),
                text=str(block.data["text"]),
            ),
        )
    if block.type == "paragraph":
        runs = block.data.get("runs") or []
        if runs:
            return (
                BuilderParagraph(
                    text=str(block.data.get("text") or ""),
                    children=tuple(_builder_run_from_plan(run) for run in runs),
                    style=str(block.data.get("style") or "body"),
                ),
            )
        return (
            BuilderParagraph(
                text=str(block.data["text"]),
                style=str(block.data.get("style") or "body"),
            ),
        )
    if block.type == "bullets":
        return (_plan_bullet_node(block),)
    if block.type == "table":
        columns = list(block.data["columns"])
        rows = list(block.data["rows"])
        nodes: list[Any] = []
        caption = str(block.data.get("caption") or "").strip()
        if caption:
            nodes.append(BuilderParagraph(text=caption, style="heading"))
        show_header = block.data.get("showHeader") is not False
        column_index = {str(column["key"]): index for index, column in enumerate(columns)}
        nodes.append(
            _PlanTable(
                header=(
                    tuple(str(column["label"]) for column in columns)
                    if show_header
                    else ()
                ),
                rows=tuple(
                    tuple(str(row.get(column["key"], "")) for column in columns)
                    for row in rows
                ),
                column_widths=tuple(_plan_table_column_widths(columns)),
                aligns=tuple(column.get("align") for column in columns),
                given_widths=any(int(column.get("widthWeight", 1)) != 1 for column in columns),
                cell_styles=tuple(
                    _PlanCellStyle(
                        row=int(style["row"]),
                        col=column_index[str(style["column"])],
                        fill_color=style.get("fillColor"),
                        text_color=style.get("textColor"),
                    )
                    for style in block.data.get("cellStyles") or ()
                ),
            ),
        )
        unit = str(block.data.get("unit") or "").strip()
        if unit:
            nodes.append(BuilderParagraph(text=unit, style="body"))
        return tuple(nodes)
    if block.type == "memo":
        return (block,)
    if block.type == "page_break":
        return (BuilderPageBreak(),)
    raise ValueError(f"unsupported block type: {block.type!r}")


def _plan_bullet_node(block: DocumentBlock) -> BuilderBullet:
    items = tuple(str(item) for item in block.data["items"])
    if block.data.get("levels"):
        return _NestedBullet(items=items, levels=tuple(int(level) for level in block.data["levels"]))
    return BuilderBullet(items=items)


def _builder_run_from_plan(run: Mapping[str, Any]) -> BuilderRun:
    return BuilderRun(
        text=str(run.get("text") or ""),
        bold=bool(run.get("bold", False)),
        color=_optional_str(run.get("color")),
    )


def _plan_table_column_widths(columns: list[dict[str, Any]]) -> list[int]:
    total = sum(max(int(column.get("widthWeight", 1)), 1) for column in columns)
    if total <= 0:
        return []
    widths = [
        round(_DEFAULT_TABLE_WIDTH * max(int(column.get("widthWeight", 1)), 1) / total)
        for column in columns
    ]
    if widths:
        widths[-1] += _DEFAULT_TABLE_WIDTH - sum(widths)
    return widths


def _plan_table_header_extras(raw_block: Mapping[str, Any]) -> dict[str, Any]:
    """Carry the additive header-suppression flag (section chips, title bands)."""

    if raw_block.get("showHeader") is False:
        return {"showHeader": False}
    return {}


def _plan_table_cell_style_extras(raw_block: Mapping[str, Any]) -> dict[str, Any]:
    """Carry validated ``cellStyles`` with ``#RRGGBB`` colours, dropping unset ones."""

    styles: list[dict[str, Any]] = []
    for raw_style in raw_block.get("cellStyles") or ():
        style: dict[str, Any] = {"row": int(raw_style["row"]), "column": str(raw_style["column"])}
        for key in ("fillColor", "textColor"):
            color = _plan_hex_color(raw_style.get(key))
            if color is not None:
                style[key] = color
        styles.append(style)
    return {"cellStyles": styles} if styles else {}


def _normalize_columns(value: Any, *, index: int) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"blocks[{index}].columns must be a non-empty list")
    columns: list[dict[str, Any]] = []
    seen: set[str] = set()
    for col_index, raw_column in enumerate(value):
        if not isinstance(raw_column, Mapping):
            raise ValueError(f"blocks[{index}].columns[{col_index}] must be a mapping")
        key = str(raw_column.get("key") or "").strip()
        if not key:
            raise ValueError(f"blocks[{index}].columns[{col_index}].key is required")
        if key in seen:
            raise ValueError(f"blocks[{index}].columns contains duplicate key: {key!r}")
        seen.add(key)
        label = normalize_cell_text(raw_column.get("label") or key)
        width_weight = _int_value(raw_column.get("widthWeight", 1), default=1)
        column = {
            "key": key,
            "label": label,
            "widthWeight": max(width_weight, 1),
        }
        align = str(raw_column.get("align") or "").strip().lower()
        if align in ("left", "center", "right"):
            column["align"] = align
        columns.append(column)
    return columns


def _normalize_rows(
    value: Any,
    columns: list[dict[str, Any]],
    *,
    index: int,
) -> list[dict[str, str]]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"blocks[{index}].rows must be a non-empty list")
    column_keys = [column["key"] for column in columns]
    rows: list[dict[str, str]] = []
    for row_index, raw_row in enumerate(value):
        if not isinstance(raw_row, Mapping):
            raise ValueError(f"blocks[{index}].rows[{row_index}] must be a mapping")
        rows.append({key: _normalize_table_cell_value(raw_row.get(key, "")) for key in column_keys})
    return rows


def _normalize_table_cell_value(value: Any) -> str:
    if isinstance(value, Mapping):
        text = value.get("text", value.get("value", ""))
        if bool(value.get("preserveWhitespace", False)):
            return str(text or "")
        return normalize_cell_text(text)
    return normalize_cell_text(value)


def _format_para(
    document: HwpxDocument,
    paragraph: Any,
    *,
    alignment: str | None = None,
    line_spacing: int | None = None,
    before_pt: float | None = None,
    after_pt: float | None = None,
    bottom_border: bool = False,
    border_color: str = "#BFBFBF",
) -> None:
    """Apply breathing-room paragraph spacing to a freshly added paragraph.

    Uses the public ``set_paragraph_format`` so unit conversion and paraPr
    deduplication are handled by the engine. Failures are non-fatal: spacing is
    a presentation nicety, never a reason to abort document generation.
    """

    kwargs: dict[str, Any] = {}
    if alignment is not None:
        kwargs["alignment"] = alignment
    if line_spacing is not None:
        kwargs["line_spacing"] = line_spacing
    if before_pt is not None:
        kwargs["spacing_before_pt"] = before_pt
    if after_pt is not None:
        kwargs["spacing_after_pt"] = after_pt
    if bottom_border:
        kwargs["bottom_border"] = True
        kwargs["border_color"] = border_color
    if not kwargs:
        return
    try:
        index = document.paragraphs.index(paragraph)
        document.styles.apply_paragraph_format(paragraph=index, **kwargs)
    except (ValueError, KeyError):
        return


def _add_rich_runs(
    document: HwpxDocument,
    paragraph: Any,
    runs: Any,
    *,
    base_char_pr_id: str,
) -> None:
    for run in runs:
        if not isinstance(run, BuilderRun):
            raise ValueError(f"unsupported paragraph child: {type(run).__name__}")
        char_pr_id = document.styles.ensure_run(
            bold=bool(run.bold),
            italic=bool(run.italic),
            underline=bool(run.underline),
            color=run.color,
            font=run.font,
            size=run.size,
            highlight=run.highlight,
            strike=run.strike,
            base_char_pr_id_ref=base_char_pr_id,
        )
        paragraph.add_run(str(run.text or ""), char_pr_id_ref=char_pr_id)


def _render_heading(
    document: HwpxDocument,
    block: Any,
    tokens: Mapping[str, str],
    *,
    style_preset: DocumentStylePreset,
) -> None:
    refs = dict(_outline_style_refs(document, block.level))
    # Core 7.0 dropped style_id_ref=; set the label only (style= would also apply shapes).
    style_id = refs.pop("style_id_ref", None)
    if "para_pr_id_ref" in refs and _heading_has_own_number(block.text):
        # The outline shape draws Hancom's number ("1.", "가." ...) before the text; a heading that
        # starts with the writer's own number would show two. The writer's number stays, as the
        # design profiles and from_markdown keep it, and this heading's shape draws none.
        refs["para_pr_id_ref"] = int(
            document.styles.ensure_paragraph_format(
                base_para_pr_id_ref=refs["para_pr_id_ref"],
                heading={"type": "NONE", "idRef": "0", "level": "0"},
            )
        )
    paragraph = document.add_paragraph(
        block.text,
        char_pr_id_ref=tokens["heading"],
        inherit_style=False,
        **cast(Any, refs),
    )
    if style_id is not None:
        paragraph.style_id_ref = style_id
    _format_para(
        document,
        paragraph,
        line_spacing=150,
        before_pt=14,
        after_pt=4,
        bottom_border=style_preset.heading_rule,
        border_color=style_preset.rule_color,
    )


def _render_block(
    document: HwpxDocument,
    block: Any,
    tokens: Mapping[str, str],
    *,
    style_preset: DocumentStylePreset,
) -> None:
    if isinstance(block, BuilderHeading):
        _render_heading(document, block, tokens, style_preset=style_preset)
        return
    if isinstance(block, BuilderParagraph):
        style = str(block.style or "body")
        if block.children:
            paragraph = document.add_paragraph("", include_run=False, inherit_style=False)
            _add_rich_runs(
                document,
                paragraph,
                block.children,
                base_char_pr_id=tokens.get(style, tokens["body"]),
            )
            _format_para(
                document,
                paragraph,
                line_spacing=165,
                after_pt=4,
                bottom_border=style == "heading" and style_preset.heading_rule,
                border_color=style_preset.rule_color,
            )
            return
        paragraph = document.add_paragraph(
            block.text,
            char_pr_id_ref=tokens.get(style, tokens["body"]),
            inherit_style=False,
        )
        _format_para(
            document,
            paragraph,
            line_spacing=165,
            after_pt=4,
            bottom_border=style == "heading" and style_preset.heading_rule,
            border_color=style_preset.rule_color,
        )
        return
    if isinstance(block, BuilderBullet):
        bullet_shape = bullet_paragraph_shape(document)
        levels: Sequence[int] = block.levels if isinstance(block, _NestedBullet) else ()
        shapes: dict[int, str] = {}
        if levels:
            # Nested items: a bullet of its own for each depth, each depth one step further right.
            refs = document.styles.ensure_numbering(
                kind="bullet",
                levels=[
                    {"char": _PLAN_BULLET_CHARS[depth % len(_PLAN_BULLET_CHARS)]}
                    for depth in range(max(levels) + 1)
                ],
            )
            shapes = _nested_list_shapes(document, refs, base_level=0)
        for item_index, item in enumerate(block.items):
            paragraph = document.add_paragraph(
                str(item),
                char_pr_id_ref=tokens["bullet"],
                para_pr_id_ref=shapes[levels[item_index]] if levels else bullet_shape,
                inherit_style=False,
            )
            _format_para(document, paragraph, line_spacing=150, after_pt=2)
        return
    if isinstance(block, BuilderTable):
        _add_builder_table(document, block, tokens)
        return
    if isinstance(block, DocumentBlock) and block.type == "memo":
        paragraph = document.add_paragraph(
            str(block.data["text"]),
            char_pr_id_ref=tokens["body"],
            inherit_style=False,
        )
        document.notes.add_memo(str(block.data["memo"]), paragraph=paragraph)
        return
    if isinstance(block, BuilderPageBreak):
        document.add_paragraph("", inherit_style=False).page_break = True
        return
    raise ValueError(f"unsupported builder block: {type(block).__name__}")


def bullet_paragraph_shape(document: HwpxDocument, char: str = "•") -> str:
    """The paragraph shape of a one-level bullet list whose bullet is *char*.

    The bullet is Hancom's own (a ``hh:bullet`` definition the paragraph shape's heading points to), so
    Hancom draws it and the item's text holds no bullet character. The same definition is reused.
    """

    return document.styles.ensure_numbering(kind="bullet", levels=[{"char": char}])[0]


def _heading_has_own_number(text: str) -> bool:
    """Whether a heading starts with a number its writer typed (``1.``, ``가.``, ``Ⅰ``, ``(1)`` ...)."""

    from ...markdown._import import _OWN_NUMBER

    return bool(_OWN_NUMBER.match(text.strip()))


def _add_key_value_table(
    document: HwpxDocument,
    metadata: Mapping[str, str],
    tokens: Mapping[str, str],
) -> None:
    rows = [
        {"key": _metadata_label(key), "value": value}
        for key, value in metadata.items()
    ]
    block = {
        "caption": "",
        "columns": [
            {"key": "key", "label": "항목", "widthWeight": 1},
            {"key": "value", "label": "내용", "widthWeight": 2},
        ],
        "rows": rows,
    }
    _add_plan_table(document, block, tokens)


def _metadata_label(key: str) -> str:
    return _METADATA_LABELS.get(key, key)


def _add_plan_table(
    document: HwpxDocument,
    block: Mapping[str, Any],
    tokens: Mapping[str, str],
) -> None:
    caption = str(block.get("caption") or "").strip()
    if caption:
        document.add_paragraph(
            caption,
            char_pr_id_ref=tokens["heading"],
            inherit_style=False,
        )
    columns = list(block["columns"])
    rows = list(block["rows"])
    _look_table(
        document,
        [[str(column["label"]) for column in columns]]
        + [[str(row.get(column["key"], "")) for column in columns] for row in rows],
        header=True,
        tokens=tokens,
    )


def _add_builder_table(
    document: HwpxDocument,
    table_node: BuilderTable,
    tokens: Mapping[str, str],
) -> None:
    rows = (
        [list(table_node.header)] if table_node.header else []
    ) + [list(row) for row in table_node.rows]
    if not rows:
        raise ValueError("table must contain a header or at least one row")
    if _takes_table_look(table_node):
        _look_table(
            document,
            [[str(value) for value in row] for row in rows],
            header=bool(table_node.header),
            tokens=tokens,
            aligns=getattr(table_node, "aligns", ()),
        )
    else:
        _add_given_look_table(document, table_node, rows, tokens)


def _add_given_look_table(
    document: HwpxDocument,
    table_node: BuilderTable,
    rows: list[list[Any]],
    tokens: Mapping[str, str],
) -> None:
    """A plan table that gives its own look (cell styles, widths, header shading), drawn as given."""

    column_count = max(len(row) for row in rows)
    table = document.add_table(
        len(rows),
        column_count,
        width=_DEFAULT_TABLE_WIDTH,
        char_pr_id_ref=tokens["table_cell"],
    )
    if table_node.column_widths:
        for row in table.rows:
            for col_index, cell in enumerate(row.cells):
                if col_index < len(table_node.column_widths):
                    cell.set_size(width=int(table_node.column_widths[col_index]))
    for col_index, label in enumerate(table_node.header):
        _set_table_cell_text(
            table,
            0,
            col_index,
            str(label),
            char_pr_id_ref=tokens["table_header"],
        )
    row_offset = 1 if table_node.header else 0
    for row_index, row in enumerate(table_node.rows, start=row_offset):
        for col_index, value in enumerate(row):
            _set_table_cell_text(
                table,
                row_index,
                col_index,
                str(value),
                char_pr_id_ref=tokens["table_cell"],
            )
    _given_look_table_rules(table_node, table, rows)
    _style_plan_table(
        document,
        table,
        header_fill=table_node.header_shading or _TABLE_HEADER_FILL,
        header_rows=1 if table_node.header else 0,
    )
    if table_node.header and len(rows) > 1:
        from ...markdown._import import repeat_header_row

        repeat_header_row(table, column_count)  # the header row again on each page, as the look's
    if isinstance(table_node, _PlanTable) and table_node.cell_styles:
        _apply_plan_cell_styles(
            document,
            table,
            table_node.cell_styles,
            row_offset=row_offset,
            base_char_pr_id=tokens["table_cell"],
        )
    _flow_oversized_authored_table(table)


def _given_look_table_rules(table_node: BuilderTable, table: Any, rows: list[list[Any]]) -> None:
    """Widths a v1 plan table with a look of its own did not give: as wide as the text needs, as the
    table look's columns are."""

    if isinstance(table_node, _PlanTable) and not table_node.given_widths:
        from ...markdown._import import fit_column_widths

        fit_column_widths(table, [[str(value) for value in row] for row in rows])


def _takes_table_look(table_node: Any) -> bool:
    """Whether a new document's table is drawn in the one table look (``draw_table``): the plan gave
    it no look of its own (cell styles, header shading, column widths, merged cells)."""

    if getattr(table_node, "cell_styles", ()) or getattr(table_node, "merges", ()):
        return False
    if isinstance(table_node, _PlanTable):
        return not table_node.given_widths and not table_node.header_shading
    return not table_node.header_shading and not table_node.column_widths


def _look_table(
    document: HwpxDocument,
    rows: list[list[str]],
    *,
    header: bool,
    tokens: Mapping[str, str],
    aligns: Sequence[str | None] = (),
) -> Any:
    """A table at the end of *document* in the one table look new documents share
    (:func:`hwpx_automation.markdown._import.draw_table`, the report look's), its text in the
    document's own table character shapes."""

    from ...markdown._import import draw_table

    cols = max(len(row) for row in rows)
    table = document.add_table(len(rows), cols, width=_DEFAULT_TABLE_WIDTH, char_pr_id_ref=tokens["table_cell"])

    def write(paragraph: Any, text: str, bold: bool, size: Any, font: Any) -> None:
        del size, font  # the document's own table shapes
        paragraph.add_run(text, char_pr_id_ref=tokens["table_header"] if bold else tokens["table_cell"])

    draw_table(document, table, rows, header=header, aligns=aligns, style="report", write=write)
    _flow_oversized_authored_table(table)
    return table


def _apply_plan_cell_styles(
    document: HwpxDocument,
    table: Any,
    cell_styles: tuple[_PlanCellStyle, ...],
    *,
    row_offset: int,
    base_char_pr_id: str,
) -> None:
    """Paint the plan's per-cell colours over the table's default styling."""

    for style in cell_styles:
        cell = table.cell(row_offset + style.row, style.col)
        if style.fill_color is not None:
            cell.border_fill_id_ref = document.styles.ensure_border_fill(
                border_color=_TABLE_BORDER_COLOR,
                fill_color=style.fill_color,
            )
        if style.text_color is not None:
            char_pr_id = document.styles.ensure_run(
                color=style.text_color,
                base_char_pr_id_ref=base_char_pr_id,
            )
            for paragraph in cell.paragraphs:
                paragraph.char_pr_id_ref = char_pr_id
    table.mark_dirty()


def _flow_oversized_authored_table(table: Any) -> None:
    """Let a newly authored table taller than the page body continue on later pages."""
    section = table.paragraph.section
    page = section.properties.page_size
    margins = section.properties.page_margins
    # Hancom turns every page but landscape="WIDELY", so a landscape page's
    # drawn height is its stored width.
    drawn_height = (page.height if page.orientation == "WIDELY" else page.width) or 0
    # python-hwpx 7.0 reads an unwritten margin as None; 6.x read it as 0.
    body_height = drawn_height - (margins.top or 0) - (margins.bottom or 0)
    if body_height > 0 and table.height > body_height:
        table.set_treat_as_char(False)


def _set_table_cell_text(
    table: Any,
    row_index: int,
    col_index: int,
    text: str,
    *,
    char_pr_id_ref: str,
) -> None:
    table.set_cell_text(row_index, col_index, text)
    cell = table.cell(row_index, col_index)
    for paragraph in cell.paragraphs:
        paragraph.char_pr_id_ref = char_pr_id_ref


def _style_plan_table(
    document: HwpxDocument,
    table: Any,
    *,
    header_fill: str,
    header_rows: int = 1,
) -> None:
    border_fill_id = document.styles.ensure_border_fill(border_color=_TABLE_BORDER_COLOR)
    header_fill_id = document.styles.ensure_border_fill(
        border_color=_TABLE_BORDER_COLOR,
        fill_color=header_fill,
    )
    table.border_fill_id_ref = border_fill_id
    center_para_pr_id: str | None = None
    if header_rows and document.parts.headers:
        center_para_pr_id = document.styles.ensure_paragraph_format(alignment="center")

    for row_index, row in enumerate(table.rows):
        for cell in row.cells:
            is_header = row_index < header_rows
            cell.border_fill_id_ref = header_fill_id if is_header else border_fill_id
            margin = int(_TABLE_CELL_MARGIN)
            cell.set_margins(left=margin, right=margin, top=margin, bottom=margin)
            cell.vertical_alignment = "CENTER"
            if is_header and center_para_pr_id is not None:
                for paragraph in cell.paragraphs:
                    paragraph.para_pr_id_ref = center_para_pr_id
    table.mark_dirty()


def _apply_column_widths(table: Any, columns: list[dict[str, Any]]) -> None:
    total = sum(max(int(column.get("widthWeight", 1)), 1) for column in columns)
    if total <= 0:
        return
    widths = [
        round(_DEFAULT_TABLE_WIDTH * max(int(column.get("widthWeight", 1)), 1) / total)
        for column in columns
    ]
    if widths:
        widths[-1] += _DEFAULT_TABLE_WIDTH - sum(widths)
    for row in table.rows:
        for col_index, cell in enumerate(row.cells):
            if col_index < len(widths):
                cell.set_size(width=widths[col_index])


def _default_quality_gates() -> dict[str, Any]:
    return {
        "validatePackage": True,
        "validateDocument": True,
        "reopen": True,
        "minNonEmptyParagraphs": 1,
        "minTableCount": 0,
        "requiredText": [],
        "visualReviewRequired": True,
    }


def _evaluate_quality_gates(
    gates: Mapping[str, Any],
    *,
    package_ok: bool,
    document_ok: bool,
    reopened: bool,
    non_empty_paragraph_count: int,
    table_count: int,
    full_text: str,
) -> dict[str, bool]:
    min_paragraphs = _int_value(gates.get("minNonEmptyParagraphs", 1), default=1)
    min_tables = _int_value(gates.get("minTableCount", 0), default=0)
    required_text = _string_list(gates.get("requiredText") or [])
    return {
        "validatePackage": (not gates.get("validatePackage", True)) or package_ok,
        "validateDocument": (not gates.get("validateDocument", True)) or document_ok,
        "reopen": (not gates.get("reopen", True)) or reopened,
        "minNonEmptyParagraphs": non_empty_paragraph_count >= min_paragraphs,
        "minTableCount": table_count >= min_tables,
        "requiredText": all(text in full_text for text in required_text),
        "visualReviewRequired": bool(gates.get("visualReviewRequired", True)),
    }


def _block_counts(plan: DocumentPlan | None) -> dict[str, int]:
    counts: dict[str, int] = {}
    if plan is None:
        return counts
    for block in plan.blocks:
        counts[block.type] = counts.get(block.type, 0) + 1
    return counts


def _style_usage(document: HwpxDocument) -> dict[str, Any]:
    used_ids: set[str] = set()
    for run in _iter_runs_deep(document):
        value = getattr(run, "char_pr_id_ref", None)
        if value is not None:
            used_ids.add(str(value))
    return {
        "used_run_style_ids": sorted(used_ids),
        "used_run_style_count": len(used_ids),
        "available_char_style_count": len(document.styles.char_properties),
    }


def _content_evidence(gates: Mapping[str, Any], *, full_text: str) -> dict[str, Any]:
    required_text = _string_list(gates.get("requiredText") or [])
    return {
        "text_char_count": len(full_text),
        "required_text": [
            {"text": text, "present": text in full_text}
            for text in required_text
        ],
    }


def _profile_reports(
    document: HwpxDocument,
    *,
    normalized_plan: DocumentPlan | None,
    quality_profile: str | Mapping[str, Any] | None,
) -> dict[str, Any]:
    profile_name = _requested_profile_name(
        quality_profile,
        normalized_plan=normalized_plan,
    )
    if profile_name != "operating_plan":
        return {}

    profile_options = quality_profile if isinstance(quality_profile, Mapping) else None
    return {
        "operating_plan": _inspect_operating_plan_quality(
            document,
            normalized_plan=normalized_plan,
            profile=profile_options,
        )
    }


def _requested_profile_name(
    quality_profile: str | Mapping[str, Any] | None,
    *,
    normalized_plan: DocumentPlan | None,
) -> str | None:
    if isinstance(quality_profile, str):
        value = quality_profile.strip().lower().replace("-", "_")
        return value or None
    if isinstance(quality_profile, Mapping):
        value = str(
            quality_profile.get("name")
            or quality_profile.get("profile")
            or quality_profile.get("profileName")
            or "operating_plan"
        )
        return value.strip().lower().replace("-", "_") or None
    if normalized_plan is None:
        return None

    document_type = normalized_plan.metadata.get("document_type", "")
    title = normalized_plan.title
    haystack = f"{document_type} {title}".lower()
    if "operating_plan" in haystack or "운영계획서" in haystack:
        return "operating_plan"
    return None


def _inspect_operating_plan_quality(
    document: HwpxDocument,
    *,
    normalized_plan: DocumentPlan | None,
    profile: Mapping[str, Any] | None,
) -> dict[str, Any]:
    options = _operating_plan_profile(profile)
    full_text = document.text.plain()
    table_text = _table_text(document)
    plan_text = _plan_text(normalized_plan)
    all_text = "\n".join(text for text in (full_text, table_text, plan_text) if text)
    file_lines = _document_text_lines(document)
    table_blocks = (
        _plan_table_blocks(normalized_plan)
        if normalized_plan is not None
        else _document_table_blocks(document)
    )
    non_empty_paragraphs = [
        (paragraph.text or "").strip()
        for paragraph in document.paragraphs
        if (paragraph.text or "").strip()
    ]
    amount_count = len(re.findall(r"\d[\d,]*(?:\.\d+)?\s*(?:원|만원|천원|%)", all_text))

    section_results = {
        name: _contains_any(all_text, values)
        for name, values in options["required_sections"].items()
    }
    front_matter = (
        _front_matter_dimension(normalized_plan, options)
        if normalized_plan is not None
        else _front_matter_from_file_text(file_lines, options)
    )
    dimensions = {
        "front_matter": front_matter,
        "required_outline": _dimension(
            present=all(section_results.values()),
            score=5.0 if all(section_results.values()) else max(
                2.0,
                5.0 * sum(section_results.values()) / len(section_results),
            ),
            metrics={"required_sections": section_results},
            fail_reason="missing required operating-plan sections",
            repair_hint=(
                "Add the missing operating-plan headings and body content: "
                + ", ".join(name for name, present in section_results.items() if not present)
                + "."
            ),
        ),
        "content_density": _dimension(
            present=(
                len(all_text) >= int(options["min_text_chars"])
                and len(non_empty_paragraphs) >= int(options["min_non_empty_paragraphs"])
            ),
            score=5.0
            if len(all_text) >= int(options["min_text_chars"])
            and len(non_empty_paragraphs) >= int(options["min_non_empty_paragraphs"])
            else 3.0,
            metrics={
                "text_char_count": len(all_text),
                "non_empty_paragraph_count": len(non_empty_paragraphs),
                "min_text_chars": int(options["min_text_chars"]),
                "min_non_empty_paragraphs": int(options["min_non_empty_paragraphs"]),
            },
            fail_reason="operating-plan content is too sparse",
            repair_hint="Expand section body text with school context, implementation detail, evidence, and review criteria.",
        ),
        "schedule_table": _schedule_table_dimension(all_text, table_blocks, options),
        "budget_resource_evidence": _budget_dimension(
            all_text,
            table_blocks,
            amount_count=amount_count,
            options=options,
        ),
        "expected_outcomes": _dimension(
            present=_contains_any(all_text, options["expected_outcome_terms"]),
            score=5.0 if _contains_any(all_text, options["expected_outcome_terms"]) else 2.0,
            metrics={"terms": options["expected_outcome_terms"]},
            fail_reason="missing expected outcomes or performance-management evidence",
            repair_hint="Add a 기대 효과/성과 관리 section with measurable outcomes and review evidence.",
        ),
        "closing_material": _dimension(
            present=_contains_any(all_text, options["closing_terms"]),
            score=5.0 if _contains_any(all_text, options["closing_terms"]) else 2.0,
            metrics={"terms": options["closing_terms"]},
            fail_reason="missing closing, submission, review, or confirmation material",
            repair_hint="Add a closing/submission block that states review, confirmation, submission, or signature context.",
        ),
        "placeholder_residue": _placeholder_dimension(all_text, options),
    }
    average = round(
        sum(float(dimension["score"]) for dimension in dimensions.values()) / len(dimensions),
        2,
    )
    gaps = [
        f"{name}: {dimension['reason']}"
        for name, dimension in dimensions.items()
        if dimension["status"] == "fail"
    ]
    repair_hints = [
        {
            "dimension": name,
            "action": "revise",
            "message": str(dimension["repair_hint"]),
        }
        for name, dimension in dimensions.items()
            if dimension["status"] == "fail" and dimension.get("repair_hint")
    ]
    passed = average >= 4.0 and not gaps
    status = "ready" if passed else "needs_revision"
    return {
        "report_version": OPERATING_PLAN_QUALITY_VERSION,
        "profile_version": OPERATING_PLAN_QUALITY_VERSION,
        "profile_name": "operating_plan",
        "status": status,
        "pass": passed,
        "score": average,
        "dimensions": dimensions,
        "gaps": gaps,
        "repair_hints": repair_hints,
        "visual_review_required": True,
        "limitations": [
            "This profile checks deterministic text/table/package proxies only.",
            "Submission-quality form fit still requires rendered or human visual review.",
        ],
    }


def _document_text_lines(document: HwpxDocument) -> list[str]:
    full_text = document.text.plain()
    table_text = _table_text(document)
    lines: list[str] = []
    for chunk in (full_text, table_text):
        for line in str(chunk or "").splitlines():
            stripped = line.strip()
            if stripped:
                lines.append(stripped)
    return lines


def _front_matter_from_file_text(
    lines: list[str],
    options: Mapping[str, Any],
) -> dict[str, Any]:
    evidence_lines = lines[:20]
    required_labels = {
        "organization": [
            "기관", "신청 기관", "신청기관", "소속 기관", "소속기관",
            *_school_terms.OPERATING_PLAN_ORGANIZATION_LABELS,
        ],
        "date": ["작성일", "작성 일", "일자", "날짜"],
        "document_type": ["문서 유형", "문서유형", "문서 종류", "문서종류"],
    }
    required_metadata = set(_string_list(options.get("required_metadata") or []))
    metrics = {
        key: _has_front_matter_label_value(evidence_lines, labels)
        for key, labels in required_labels.items()
        if key in required_metadata
    }
    present = bool(metrics) and all(metrics.values())
    return _dimension(
        present=present,
        score=5.0 if present else 2.5,
        metrics={"required_metadata": metrics},
        fail_reason="missing front matter metadata evidence",
        repair_hint="Add visible document metadata near the beginning: 기관, 작성일, and 문서 유형.",
    )


def _has_front_matter_label_value(lines: list[str], labels: list[str]) -> bool:
    return any(_line_starts_with_label_value(line, labels) for line in lines)


def _line_starts_with_label_value(line: str, labels: list[str]) -> bool:
    for label in labels:
        if re.search(rf"^\s*{re.escape(label)}\s*[:：\t -]+\S", line):
            return True
    return False


def _operating_plan_profile(profile: Mapping[str, Any] | None) -> dict[str, Any]:
    options: dict[str, Any] = {
        "required_metadata": ["organization", "date", "document_type"],
        "required_sections": {
            "purpose": ["신청 목적", "운영 목적", "목적"],
            "operating_plan": ["운영 계획", "운영과제", "추진 전략"],
            "schedule_budget": ["추진 일정", "사업비 사용 계획", "예산"],
            # 학교 신청서의 섹션. 낱말은 office.school_terms 에 있다.
            _school_terms.OPERATING_PLAN_CURRICULUM_SECTION[0]: list(
                _school_terms.OPERATING_PLAN_CURRICULUM_SECTION[1]
            ),
            "expected_outcomes": ["기대 효과", "성과 관리", "성과"],
            "closing": ["제출", "확인", "검토", "서명", "마무리"],
        },
        "schedule_terms": ["추진 일정", "기간", "단계", "월"],
        "budget_terms": ["사업비", "예산", "금액", "산출근거", "자원"],
        "expected_outcome_terms": ["기대 효과", "성과 관리", "성과"],
        "closing_terms": ["제출", "확인", "검토", "서명", "마무리"],
        "placeholder_patterns": [
            r"TODO",
            r"TBD",
            r"작성\s*필요",
            r"입력하세요",
            r"□□□□",
            r"○○",
            r"\.\.\.",
            *_school_terms.OPERATING_PLAN_PLACEHOLDER_PATTERNS,
            r"\(운영\s*목표\)",
        ],
        "min_text_chars": 900,
        "min_non_empty_paragraphs": 12,
        "min_schedule_rows": 3,
        "min_budget_rows": 2,
        "min_amount_mentions": 2,
    }
    if profile:
        for key, value in profile.items():
            if key in {"name", "profile", "profileName"}:
                continue
            normalized_key = _camel_to_snake(str(key))
            if normalized_key in options:
                options[normalized_key] = value
            elif key in options:
                options[str(key)] = value
    return options


def _front_matter_dimension(
    normalized_plan: DocumentPlan | None,
    options: Mapping[str, Any],
) -> dict[str, Any]:
    metadata = normalized_plan.metadata if normalized_plan is not None else {}
    required = _string_list(options.get("required_metadata") or [])
    present = {key: bool(str(metadata.get(key, "")).strip()) for key in required}
    passed = all(present.values()) if present else True
    return _dimension(
        present=passed,
        score=5.0 if passed else max(2.0, 5.0 * sum(present.values()) / max(1, len(present))),
        metrics={"required_metadata": present},
        fail_reason="missing required front-matter metadata",
        repair_hint="Fill operating-plan metadata such as organization, date, and document_type before generation.",
    )


def _schedule_table_dimension(
    all_text: str,
    table_blocks: list[Mapping[str, Any]],
    options: Mapping[str, Any],
) -> dict[str, Any]:
    min_rows = int(options["min_schedule_rows"])
    matching_table = _find_plan_table(table_blocks, options["schedule_terms"])
    row_count = len(matching_table.get("rows", [])) if matching_table is not None else 0
    fallback_present = _contains_any(all_text, options["schedule_terms"])
    passed = matching_table is not None and row_count >= min_rows
    return _dimension(
        present=passed,
        score=5.0 if passed else (3.0 if fallback_present else 2.0),
        metrics={
            "has_schedule_terms": fallback_present,
            "table_row_count": row_count,
            "plan_table_row_count": row_count,
            "min_schedule_rows": min_rows,
        },
        fail_reason="missing schedule table with enough execution rows",
        repair_hint="Add a 추진 일정 table with preparation, operation, and evaluation rows including period/activity/owner.",
    )


def _budget_dimension(
    all_text: str,
    table_blocks: list[Mapping[str, Any]],
    *,
    amount_count: int,
    options: Mapping[str, Any],
) -> dict[str, Any]:
    min_rows = int(options["min_budget_rows"])
    min_amounts = int(options["min_amount_mentions"])
    matching_table = _find_plan_table(table_blocks, options["budget_terms"])
    row_count = len(matching_table.get("rows", [])) if matching_table is not None else 0
    has_terms = _contains_any(all_text, options["budget_terms"])
    passed = matching_table is not None and row_count >= min_rows and amount_count >= min_amounts
    return _dimension(
        present=passed,
        score=5.0 if passed else (3.0 if matching_table is not None or has_terms else 2.0),
        metrics={
            "has_budget_terms": has_terms,
            "table_row_count": row_count,
            "plan_table_row_count": row_count,
            "amount_mentions": amount_count,
            "min_budget_rows": min_rows,
            "min_amount_mentions": min_amounts,
        },
        fail_reason="missing budget/resource evidence with amounts and calculation basis",
        repair_hint="Add a 사업비/예산 table with item, amount, ratio or calculation-basis rows.",
    )


def _placeholder_dimension(
    all_text: str,
    options: Mapping[str, Any],
) -> dict[str, Any]:
    patterns = _string_list(options.get("placeholder_patterns") or [])
    hits = [
        pattern
        for pattern in patterns
        if re.search(pattern, all_text, flags=re.IGNORECASE)
    ]
    return _dimension(
        present=not hits,
        score=5.0 if not hits else 1.5,
        metrics={"matched_patterns": hits},
        fail_reason="template placeholders or drafting markers remain",
        repair_hint="Replace placeholder text with final school-specific content before handoff.",
    )


def _dimension(
    *,
    present: bool,
    score: float,
    metrics: Mapping[str, Any],
    fail_reason: str,
    repair_hint: str,
) -> dict[str, Any]:
    return {
        "status": "pass" if present else "fail",
        "score": round(score, 2),
        "metrics": dict(metrics),
        "reason": "" if present else fail_reason,
        "repair_hint": "" if present else repair_hint,
    }


def _plan_table_blocks(normalized_plan: DocumentPlan | None) -> list[Mapping[str, Any]]:
    if normalized_plan is None:
        return []
    return [
        block.data
        for block in normalized_plan.blocks
        if block.type == "table"
    ]


def _find_plan_table(
    table_blocks: list[Mapping[str, Any]],
    terms: Any,
) -> Mapping[str, Any] | None:
    for block in table_blocks:
        blob = _table_block_text(block)
        if _contains_any(blob, terms):
            return block
    return None


def _table_block_text(block: Mapping[str, Any]) -> str:
    parts = [str(block.get("caption") or "")]
    for column in block.get("columns", []):
        if isinstance(column, Mapping):
            parts.extend([str(column.get("key") or ""), str(column.get("label") or "")])
    for row in block.get("rows", []):
        if isinstance(row, Mapping):
            parts.extend(str(value) for value in row.values())
    parts.append(str(block.get("unit") or ""))
    return "\n".join(parts)


def _plan_text(normalized_plan: DocumentPlan | None) -> str:
    if normalized_plan is None:
        return ""
    parts = [normalized_plan.title, normalized_plan.subtitle]
    parts.extend(normalized_plan.metadata.values())
    for block in normalized_plan.blocks:
        if block.type in {"heading", "paragraph", "memo"}:
            parts.extend(str(value) for value in block.data.values())
        elif block.type == "bullets":
            parts.extend(str(item) for item in block.data.get("items", []))
        elif block.type == "table":
            parts.append(_table_block_text(block.data))
    return "\n".join(part for part in parts if part)


def _document_table_blocks(document: HwpxDocument) -> list[Mapping[str, Any]]:
    blocks: list[Mapping[str, Any]] = []
    previous_text = ""
    for paragraph in document.paragraphs:
        tables = list(getattr(paragraph, "tables", []))
        if tables:
            for table in tables:
                text_rows = [
                    [
                        _document_table_cell_text(cell)
                        for cell in getattr(row, "cells", [])
                    ]
                    for row in getattr(table, "rows", [])
                ]
                text_rows = [row for row in text_rows if any(cell.strip() for cell in row)]
                max_column_count = max((len(row) for row in text_rows), default=0)
                header_row = text_rows[0] if _looks_like_table_header_row(text_rows) else []
                data_rows = text_rows[1:] if header_row else text_rows
                columns = [
                    {
                        "key": f"col{index}",
                        "label": (
                            header_row[index]
                            if index < len(header_row)
                            else f"col{index}"
                        ),
                    }
                    for index in range(max_column_count)
                ]
                rows = [
                    {f"col{index}": text for index, text in enumerate(row)}
                    for row in data_rows
                ]
                blocks.append(
                    {
                        "caption": previous_text,
                        "columns": columns,
                        "rows": rows,
                    }
                )
            previous_text = ""
            continue

        text = str(getattr(paragraph, "text", "") or "").strip()
        if text:
            if _looks_like_unit_text(text):
                previous_text = ""
                continue
            previous_text = text
    return blocks


def _looks_like_unit_text(text: str) -> bool:
    return text.startswith(("단위:", "단위："))


def _looks_like_table_header_row(text_rows: list[list[str]]) -> bool:
    if not text_rows:
        return False
    header_terms = {
        "단계",
        "기간",
        "세부 추진 내용",
        "담당",
        "월",
        "추진 내용",
        "항목",
        "금액",
        "비율",
        "비율(%)",
        "산출근거",
        "내용",
        "구분",
    }
    cells = [cell.strip() for cell in text_rows[0] if cell.strip()]
    hits = sum(
        1
        for cell in cells
        if any(cell == term or (len(term) > 1 and term in cell) for term in header_terms)
    )
    return hits >= 2 or (len(cells) == 1 and hits == 1)


def _document_table_cell_text(cell: Any) -> str:
    parts = [str(getattr(cell, "text", "") or "").strip()]
    for paragraph in getattr(cell, "paragraphs", []):
        text = str(getattr(paragraph, "text", "") or "").strip()
        if text:
            parts.append(text)
    return " ".join(part for part in parts if part)


def _table_text(document: HwpxDocument) -> str:
    parts: list[str] = []
    for table in _iter_tables(document):
        for row in getattr(table, "rows", []):
            for cell in getattr(row, "cells", []):
                parts.append(str(getattr(cell, "text", "") or ""))
                for paragraph in getattr(cell, "paragraphs", []):
                    text = str(getattr(paragraph, "text", "") or "").strip()
                    if text:
                        parts.append(text)
    return "\n".join(parts)


def _contains_any(text: str, terms: Any) -> bool:
    return any(term in text for term in _string_list(terms))


def _camel_to_snake(value: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", value).lower()


def _iter_runs_deep(document: HwpxDocument) -> list[Any]:
    runs = list(document.text.iter_runs())
    for table in _iter_tables(document):
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    runs.extend(paragraph.runs)
    return runs


def _iter_tables(document: HwpxDocument) -> list[Any]:
    tables: list[Any] = []
    for paragraph in document.paragraphs:
        tables.extend(getattr(paragraph, "tables", []))
    return tables


def _non_empty_cell_paragraphs(document: HwpxDocument) -> int:
    count = 0
    for table in _iter_tables(document):
        for row in table.rows:
            for cell in row.cells:
                count += sum(1 for paragraph in cell.paragraphs if (paragraph.text or "").strip())
    return count


def _can_reopen(path: Path | None, package_payload: bytes) -> bool:
    try:
        doc = HwpxDocument.open(path if path is not None else package_payload)
        doc.close()
        return True
    except Exception:
        return False


def _report_errors(report: Any) -> list[str]:
    for attr in ("errors", "issues", "messages"):
        value = getattr(report, attr, None)
        if value is None:
            continue
        try:
            return [str(item) for item in value]
        except TypeError:
            return [str(value)]
    return []


def _report_issue_dicts(report: Any, *, kind: str) -> list[dict[str, Any]]:
    value = getattr(report, "issues", None)
    if value is None:
        value = getattr(report, "errors", None)
    if value is None:
        value = getattr(report, "messages", None)
    if value is None:
        return []

    try:
        items = list(value)
    except TypeError:
        items = [value]

    issue_dicts: list[dict[str, Any]] = []
    for item in items:
        message = str(getattr(item, "message", item))
        part = (
            getattr(item, "part_name", None)
            or getattr(item, "part", None)
            or "$"
        )
        entry: dict[str, Any] = {
            "part": str(part),
            "message": message,
            "level": str(getattr(item, "level", "error")),
            "suggestion": _validation_issue_suggestion(
                kind=kind,
                part=str(part),
                message=message,
            ),
        }
        line = getattr(item, "line", None)
        column = getattr(item, "column", None)
        if line is not None:
            entry["line"] = line
        if column is not None:
            entry["column"] = column
        issue_dicts.append(entry)
    return issue_dicts


def _validation_issue_suggestion(*, kind: str, part: str, message: str) -> str:
    haystack = f"{part} {message}".lower()
    if "mimetype" in haystack or "zip_stored" in haystack or "first zip entry" in haystack:
        return "Re-save with python-hwpx or repack so mimetype is first and stored."
    if "manifest" in haystack or "version" in haystack or "content.hpf" in haystack:
        return "Inspect Contents/content.hpf and version.xml references."
    if kind == "schema":
        return "Inspect the reported part and regenerate the affected block from the document plan."
    return "Reopen and save with python-hwpx, then rerun validation."


def _recovery_summary(
    *,
    plan_validation: dict[str, Any] | None,
    package_issues: list[dict[str, Any]],
    document_issues: list[dict[str, Any]],
    gate_results: Mapping[str, bool],
) -> dict[str, Any]:
    repair_hints: list[dict[str, str]] = []
    next_actions: list[str] = []

    if plan_validation is not None:
        repair_hints.extend(plan_validation.get("repairHints", []))
        if not plan_validation.get("ok", False):
            next_actions.append(
                "Repair document_plan using repairHints, then rerun validate_document_plan."
            )

    for issue in package_issues:
        suggestion = str(issue.get("suggestion") or "")
        if suggestion:
            level = str(issue.get("level") or "error")
            repair_hints.append(
                {
                    "path": str(issue.get("part") or "$"),
                    "code": "package_validation_issue",
                    "action": "fix" if level == "error" else "review",
                    "message": suggestion,
                }
            )
    package_error_issues = [
        issue for issue in package_issues if str(issue.get("level") or "error") == "error"
    ]
    package_warning_issues = [
        issue for issue in package_issues if str(issue.get("level") or "error") != "error"
    ]
    if package_error_issues:
        next_actions.append(
            "Resolve package validation issues and rerun inspect_document_authoring_quality."
        )
    elif package_warning_issues:
        next_actions.append("Review package validation warnings before handoff.")

    for issue in document_issues:
        suggestion = str(issue.get("suggestion") or "")
        if suggestion:
            repair_hints.append(
                {
                    "path": str(issue.get("part") or "$"),
                    "code": "schema_validation_issue",
                    "action": "fix",
                    "message": suggestion,
                }
            )
    if document_issues:
        next_actions.append(
            "Resolve schema validation issues by regenerating the affected plan block, then rerun inspection."
        )

    failed_gates = [
        name
        for name, passed in gate_results.items()
        if name != "visualReviewRequired" and not passed
    ]
    if failed_gates:
        next_actions.append(
            "Fix failed quality gates: " + ", ".join(failed_gates) + "."
        )
    if not next_actions:
        next_actions.append(
            "Structural checks passed; complete visual review before handoff if required."
        )

    return {
        "repair_hints": repair_hints,
        "next_actions": next_actions,
    }


def _required_text(raw: Mapping[str, Any], key: str, index: int) -> str:
    value = str(raw.get(key) or "").strip()
    if not value:
        raise ValueError(f"blocks[{index}].{key} is required")
    return value


def _string_mapping(value: Mapping[str, Any]) -> dict[str, str]:
    return {str(key): str(item) for key, item in value.items()}


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _int_value(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_value(value: Any, *, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _optional_number(value: Any) -> int | float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number.is_integer():
        return int(number)
    return number


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text else None


__all__ = [
    "AUTHORING_REPORT_VERSION",
    "DEFAULT_STYLE_PRESET",
    "DOCUMENT_PLAN_SCHEMA_VERSION",
    "DOCUMENT_PLAN_V2_SCHEMA_VERSION",
    "DocumentBlock",
    "DocumentPlan",
    "DocumentStylePreset",
    "PlanValidationIssue",
    "PlanValidationReport",
    "create_document_from_plan",
    "inspect_document_authoring_quality",
    "inspect_operating_plan_quality",
    "normalize_document_plan",
    "validate_document_plan",
]
