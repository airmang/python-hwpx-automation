# SPDX-License-Identifier: Apache-2.0
"""Automation quality contract (VisualComplete Phase F).

Every write funnels through the one ``python-hwpx`` SavePipeline gate and reports a
uniform ``VisualCompleteReport``. This module owns:

* :func:`resolve_policy` — turn a model-facing ``quality`` block into a
  :class:`~hwpx.quality.QualityPolicy` (default = transparent, i.e. today's
  open-safety-only behaviour, so the contract is invisible until a caller opts in).
* :func:`save_through_pipeline` / :func:`visual_complete_block` — run the gate and
  map the report to an MCP payload (``ok`` / ``visualComplete`` / structured
  ``errors`` carrying retry-able codes + ``suggestedRetry``).
* :class:`QualityGateError` — raised when an elevated policy's gate fails so the
  write is **withheld** (fail-closed) and the model sees the structured error.
* the **capability handshake** (:func:`capability_state` / :func:`assert_write_capability`)
  — core/automation/plugin versions + a hash that **fails closed on skew** (e.g. a
  ``python-hwpx`` too old to expose the SavePipeline gate).
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import threading
import warnings
from contextlib import contextmanager
from contextvars import ContextVar
from importlib.metadata import PackageNotFoundError, version as _pkg_version
from pathlib import Path
from typing import Any, Iterator, Mapping

from .configuration import canonical_env_name, env_value
from .errors import public_text
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 runtime compatibility
    import tomli as tomllib

from .tool_contract import (
    MIN_AUTOMATION_VERSION,
    MIN_MCP_VERSION,
    MIN_PYTHON_HWPX,
    MIN_SKILL_VERSION,
    contract_hash,
)

# FastMCP's call_tool catches a tool's exception and returns an isError result in
# a copied context, so a bare immutable ContextVar set inside the tool would not
# survive back to the caller while a module global would race under concurrency.
# Binding a per-call mutable one-element slot inside a ContextVar preserves
# reference visibility across copy_context() / executor boundaries while
# isolating concurrent tool invocations from each other.
_GATE_ERROR_SLOT: ContextVar[list[Any] | None] = ContextVar(
    "hwpx_gate_error_slot", default=None
)
#: Outside a scope (a tool called directly, not through the MCP dispatch) the
#: error goes where it always went: one module global, read back across the
#: copied context FastMCP runs the tool in.
_LAST_GATE_ERROR: Any = None


@contextmanager
def gate_error_scope() -> Iterator[None]:
    """Bind a fresh per-call error slot across copied async/worker contexts."""

    slot: list[Any] = [None]
    token = _GATE_ERROR_SLOT.set(slot)
    try:
        yield
    finally:
        _GATE_ERROR_SLOT.reset(token)


def take_last_gate_error() -> Any:
    """Pop the most recent gate/skew error recorded since the last clear."""

    global _LAST_GATE_ERROR
    slot = _GATE_ERROR_SLOT.get()
    if slot is not None:
        err = slot[0]
        slot[0] = None
        return err
    err = _LAST_GATE_ERROR
    _LAST_GATE_ERROR = None
    return err


def clear_last_gate_error() -> None:
    global _LAST_GATE_ERROR
    slot = _GATE_ERROR_SLOT.get()
    if slot is not None:
        slot[0] = None
    else:
        _LAST_GATE_ERROR = None


def _record_gate_error(err: Any) -> None:
    global _LAST_GATE_ERROR
    slot = _GATE_ERROR_SLOT.get()
    if slot is not None:
        slot[0] = err
    else:
        _LAST_GATE_ERROR = err

_QUALITY_ENV = canonical_env_name("QUALITY")
_REQUIRE_CAPABILITY_ENV = canonical_env_name("REQUIRE_CAPABILITY")


# --------------------------------------------------------------------------- #
# python-hwpx quality stack (imported lazily so this module loads even on a skew).
# --------------------------------------------------------------------------- #
def _quality_available() -> bool:
    return importlib.util.find_spec("hwpx.quality") is not None


def package_version(package: str) -> str:
    module_name = {"python-hwpx": "hwpx", "python-hwpx-automation": "hwpx_automation",
                   "hwpx-mcp-server": "hwpx_automation"}.get(package)
    if module_name:
        spec = importlib.util.find_spec(module_name)
        origin = Path(spec.origin).resolve() if spec and spec.origin else None
        if origin is not None:
            for parent in origin.parents:
                pyproject = parent / "pyproject.toml"
                if not pyproject.is_file():
                    continue
                try:
                    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
                    project = data.get("project", {})
                    if project.get("name") == package and isinstance(project.get("version"), str):
                        return project["version"]
                except (OSError, tomllib.TOMLDecodeError):
                    break
    try:
        return _pkg_version(package)
    except PackageNotFoundError:
        return "unknown"


def _version_lt(value: str, minimum: str) -> bool:
    """True if *value* is an older version than *minimum* (PEP 440 aware).

    Uses ``packaging.version`` so that ``"2.12"`` == ``"2.12.0"`` and a
    pre-release (``"2.12.0rc1"`` / ``".dev1"``) sorts BEFORE the final release —
    otherwise a healthy install (or an rc of the boundary) would falsely skew and
    fail closed.
    """

    try:
        from packaging.version import InvalidVersion, Version

        try:
            return Version(value) < Version(minimum)
        except InvalidVersion:
            pass
    except Exception:  # pragma: no cover - packaging always present via pip
        pass
    # Stdlib fallback: zero-pad to equal length so "2.12" is not < "2.12.0".
    a = [int("".join(c for c in p if c.isdigit()) or 0) for p in value.split(".")]
    b = [int("".join(c for c in p if c.isdigit()) or 0) for p in minimum.split(".")]
    width = max(len(a), len(b))
    a += [0] * (width - len(a))
    b += [0] * (width - len(b))
    return a < b


# --------------------------------------------------------------------------- #
# Quality policy resolution.
# --------------------------------------------------------------------------- #
_POLICY_KEY_MAP = {
    "requireOpenSafety": "require_open_safety",
    "requireVisualComplete": "require_visual_complete",
    "requireReferenceIntegrity": "require_reference_integrity",
    "renderCheck": "render_check",
    "xsdMode": "xsd_mode",
    "overflowPolicy": "overflow_policy",
    "layoutLint": "layout_lint",
    "allowExpertUnsafe": "allow_expert_unsafe",
}


def resolve_policy(quality: Mapping[str, Any] | str | None) -> Any:
    """Map a model-facing ``quality`` block to a ``QualityPolicy``.

    ``None`` → the ``HWPX_AUTOMATION_QUALITY`` env default (with the supported
    6.x ``HWPX_MCP_QUALITY`` fallback) → transparent. A string picks a
    named policy (``transparent`` / ``strict``). A dict elevates from transparent
    with camelCase overrides (``renderCheck`` / ``overflowPolicy`` / ``layoutLint`` …).
    """

    from hwpx import QualityPolicy

    if quality is None:
        quality = env_value("QUALITY", "transparent") or "transparent"

    if isinstance(quality, str):
        mode = quality.strip().lower()
        if mode in ("strict", "docx", "full"):
            return QualityPolicy.strict()
        return QualityPolicy.transparent()

    if isinstance(quality, Mapping):
        mode = str(quality.get("mode", "transparent")).lower()
        base = QualityPolicy.strict() if mode in ("strict", "docx", "full") else QualityPolicy.transparent()
        changes: dict[str, Any] = {}
        for key, attr in _POLICY_KEY_MAP.items():
            if key in quality:
                changes[attr] = quality[key]
        return base.with_(**changes) if changes else base

    return QualityPolicy.transparent()


# --------------------------------------------------------------------------- #
# Report → MCP payload.
# --------------------------------------------------------------------------- #
def visual_complete_block(report: Any) -> dict[str, Any]:
    """The model-facing VisualComplete block (codes + suggestedRetry)."""

    errors = [
        {
            "code": err.code,
            "message": err.message,
            "suggestedRetry": err.suggested_retry,
        }
        for err in report.errors
    ]
    return {
        "ok": bool(report.ok),
        "visualComplete": bool(report.visual_complete),
        "status": report.visual_complete_status,
        "renderChecked": bool(report.render_checked),
        "errors": errors,
        "errorCodes": [err.code for err in report.errors],
        "warnings": list(report.warnings),
        "suggestedRetry": _aggregate_retry(report),
        "form": report.form.to_dict(),
        "layout": report.layout.to_dict(),
    }


def _aggregate_retry(report: Any) -> dict[str, Any] | None:
    for err in report.errors:
        if err.suggested_retry:
            return {"code": err.code, **err.suggested_retry}
    if report.errors:
        return {"code": report.errors[0].code}
    return None


class QualityGateError(RuntimeError):
    """An elevated-policy gate failed; the write was withheld (fail-closed)."""

    def __init__(self, report: Any) -> None:
        block = visual_complete_block(report)
        self.report = report
        self.block = block
        self.code = (block["errorCodes"] or ["VISUAL_COMPLETE_FAILED"])[0]
        message = "; ".join(e["message"] for e in block["errors"]) or "visual_complete gate failed"
        _record_gate_error(self)
        super().__init__(message)


def save_through_pipeline(
    document: Any, output_path: Any, *, quality: Any = None
) -> Any:
    """Save *document* through the SavePipeline; return the ``VisualCompleteReport``.
    The save's receipt (``MutationReport``) goes to an open :func:`collect_save_receipts`.

    Raises :class:`QualityGateError` when the gate fails (so the caller withholds
    the output — fail-closed). Open-safety serialize failures still raise the
    library's ``ValueError`` as before.
    """

    # Accept a ready QualityPolicy, or resolve None/str/dict into one.
    if quality is None or isinstance(quality, (str, Mapping)):
        policy = resolve_policy(quality)
    else:
        policy = quality
    from .office.rendering import hancom_save_pipeline, save_gate_report
    from .upstream import (
        reversible_table_flow,
        numbered_fill_targets,
        numbered_fill_warning,
        sections_with_settings_not_first,
    )

    settings_not_first = sections_with_settings_not_first(document)
    numbered = numbered_fill_targets(document)
    with reversible_table_flow(document) as flowed:
        report = save_gate_report(
            document, output_path, quality=policy, pipeline=hancom_save_pipeline()
        )
        if not report.ok:
            raise QualityGateError(report)
    if flowed is None and getattr(getattr(document, "tables", None), "all", ()):
        report.warnings.append("Scoped table correction unavailable, tables preserved (table-page-overflow-unchecked)")
    if settings_not_first:
        # python-hwpx 7.0.2 through 7.1.x move them while saving and say so in a UserWarning
        # only; after python-hwpx#912 the save keeps them. The result of the save says which
        # (reliability audit M13).
        still_there = sections_with_settings_not_first(document)
        report.warnings.extend(
            f"section {index}: its settings (hp:secPr) were in a later paragraph; this save "
            "moved them to the section's first paragraph and dropped the section's line layout "
            "caches (section-properties-not-first)"
            if index not in still_there
            else f"section {index}: its settings (hp:secPr) are in a later paragraph, where Hancom "
            "starts a new section (the paragraphs before it get default paper and margins); this "
            "save left them there (section-properties-not-first)"
            for index in settings_not_first
        )
    report.warnings.extend(
        f"table {entry['tableId']!r}: Hancom would have cut it at the page end (it was treatAsChar "
        f"{'true' if entry['treatAsChar'] else 'false'}, pageSplit {entry['pageSplit']}); this save set it to "
        "run across pages (treatAsChar false, pageSplit CELL) (table-page-overflow-fixed)"
        for entry in flowed or ()
    )
    report.warnings.extend(numbered_fill_warning(entry) for entry in numbered)
    return report


# --------------------------------------------------------------------------- #
# Capability handshake (fail-closed on skew).
# --------------------------------------------------------------------------- #
def capability_state() -> dict[str, Any]:
    """Core/automation/plugin versions + a fingerprint hash + any version skew."""

    core = package_version("python-hwpx")
    automation = package_version("python-hwpx-automation")
    plugin = os.environ.get("HWPX_SKILL_VERSION", "unknown")
    has_pipeline = _quality_available()

    skew: list[str] = []
    if not has_pipeline:
        skew.append("python-hwpx is missing the hwpx.quality SavePipeline gate")
    elif _version_lt(core, MIN_PYTHON_HWPX):
        skew.append(f"python-hwpx {core} < required {MIN_PYTHON_HWPX}")
    if automation == "unknown":
        skew.append("python-hwpx-automation version is unresolved")
    elif _version_lt(automation, MIN_AUTOMATION_VERSION):
        skew.append(
            f"python-hwpx-automation {automation} < required {MIN_AUTOMATION_VERSION}"
        )
    if plugin != "unknown" and _version_lt(plugin, MIN_SKILL_VERSION):
        skew.append(f"hwpx skill {plugin} < required {MIN_SKILL_VERSION}")

    fingerprint = hashlib.sha256(
        "|".join(
            [
                "core", core,
                "automation", automation,
                "plugin", plugin,
                "pipeline", str(has_pipeline),
                "toolContract", contract_hash(),
            ]
        ).encode()
    ).hexdigest()[:16]

    return {
        "versions": {
            "core": core,
            "automation": automation,
            # 6.x compatibility alias.
            "mcp": automation,
            "plugin": plugin,
        },
        "minPythonHwpx": MIN_PYTHON_HWPX,
        "minAutomationVersion": MIN_AUTOMATION_VERSION,
        # 6.x compatibility alias.
        "minMcpVersion": MIN_MCP_VERSION,
        "minSkillVersion": MIN_SKILL_VERSION,
        "savePipelineAvailable": has_pipeline,
        "toolContractHash": contract_hash(),
        "hash": fingerprint,
        "skew": skew,
        "ok": not skew,
    }


def fail_closed_enabled() -> bool:
    return env_value("REQUIRE_CAPABILITY", "1") != "0"


def assert_write_capability() -> None:
    """Raise :class:`QualityGateError`-style failure if capability is skewed.

    Fail-closed: a write must not proceed when the installed quality stack can't
    honour the gate (e.g. a stale python-hwpx). Disable with
    ``HWPX_AUTOMATION_REQUIRE_CAPABILITY=0`` for an expert/debug bypass. The
    old ``HWPX_MCP_REQUIRE_CAPABILITY`` spelling remains a 6.x fallback.
    """

    if not fail_closed_enabled():
        return
    state = capability_state()
    if not state["ok"]:
        raise CapabilitySkewError(state)


class CapabilitySkewError(RuntimeError):
    """The core/automation/plugin handshake detected skew; writes fail closed."""

    code = "CAPABILITY_SKEW"

    def __init__(self, state: Mapping[str, Any]) -> None:
        self.state = dict(state)
        _record_gate_error(self)
        super().__init__("; ".join(state.get("skew", [])) or "capability skew detected")


# --------------------------------------------------------------------------- #
# What a tool result means (#244, docs/tool-result-semantics.md).
#
# ``ok`` on a result has one meaning for every tool: the call did what it was
# asked to do. A call that could not is never a result -- ``ok: false`` becomes an
# MCP error carrying the code, step and reason (runtime._result_failure_error).
# A check's answer is ``status``: ``verified`` (it ran and passed), ``failed`` (it
# ran and found a problem), ``unverified`` (it could not run, e.g. no Hancom
# render). A field only that check could have measured is null when unverified.
# --------------------------------------------------------------------------- #
VERDICT_STATUSES = ("verified", "failed", "unverified")


def verdict_status(*, measured: bool, passed: bool | None) -> str:
    """``verified`` / ``failed`` / ``unverified`` for one check: what it could not measure never passes."""

    if not measured or passed is None:
        return "unverified"
    return "verified" if passed else "failed"


def with_verdict(
    payload: Mapping[str, Any],
    *,
    measured: bool,
    passed: bool | None,
    unmeasured_fields: tuple[str, ...] = (),
) -> dict[str, Any]:
    """*payload* as a check tool's result: ``ok`` true (the check was attempted and answered),
    ``status`` its verdict, and *unmeasured_fields* null when the check could not run."""

    result = dict(payload)
    status = verdict_status(measured=measured, passed=passed)
    result["ok"] = True
    result["status"] = status
    if status == "unverified" and not measured:
        for name in unmeasured_fields:
            if name in result:
                result[name] = None
    return result


def collect_save_receipts() -> Any:
    """A block collecting the receipts of the saves python-hwpx makes in it (``upstream``; loaded
    here only when used, so this module still imports on a core skew)."""

    from .upstream import collect_save_receipts as collect

    return collect()


def mutation_receipt_payload(receipt: Any) -> dict[str, Any] | None:
    """python-hwpx's save receipt (``MutationReport``) for a tool result: how the save kept the
    package (``actualMode``, ``changedParts``, ``preservation``), the checks that did not run
    (``unverified``) and what the save did on its own (``notices``). The staging path and the
    quality block (given as ``visualComplete``) are left out."""

    to_dict = getattr(receipt, "to_dict", None)
    if not callable(to_dict):
        return None
    data = dict(to_dict())
    data.pop("path", None)
    data.pop("quality", None)
    # Read from the receipt itself: python-hwpx keeps them off its frozen v1 dictionary.
    data["unverified"] = [str(name) for name in getattr(receipt, "unverified", ()) or ()]
    data["notices"] = [public_text(str(line)) for line in getattr(receipt, "notices", ()) or ()]
    return data


# --------------------------------------------------------------------------- #
# Python warnings raised while a tool runs (#244): the MCP call gate records them
# and puts them in the result's ``warnings``. python-hwpx says some things only in
# a warning (a page setup that changed the last of two sections, a header that
# replaced a page number, an .hwp it could not convert in full).
# --------------------------------------------------------------------------- #
_TOOL_WARNING_SINK: ContextVar[list[warnings.WarningMessage] | None] = ContextVar(
    "hwpx_tool_warning_sink", default=None
)
_CAPTURE_LOCK = threading.Lock()
_CAPTURE_DEPTH = 0
_CAPTURE_STATE: Any = None
#: Categories a result carries. Deprecations and resource/import notices are for developers.
_FORWARDED_WARNINGS: tuple[type[Warning], ...] = (UserWarning, RuntimeWarning)
_MAX_TOOL_WARNINGS = 20


def _warning_origin_dirs() -> tuple[str, ...]:
    roots = [Path(__file__).resolve().parent]
    try:
        import hwpx

        roots.append(Path(hwpx.__file__).resolve().parent)
    except Exception:  # pragma: no cover - core always importable at runtime
        pass
    return tuple(os.path.normcase(str(root)) for root in roots)


def _route_tool_warning(previous: Any) -> Any:
    def route(message: Any, category: Any, filename: str, lineno: int, file: Any = None, line: Any = None) -> None:
        sink = _TOOL_WARNING_SINK.get()
        if sink is not None:
            sink.append(warnings.WarningMessage(message, category, filename, lineno, file, line))
            return
        previous(message, category, filename, lineno, file, line)

    return route


@contextmanager
def capture_tool_warnings() -> Iterator[list[warnings.WarningMessage]]:
    """Record the warnings raised while one tool call runs.

    One ``warnings.catch_warnings`` is open while any call is in flight (calls may overlap on
    the event loop); each call's warnings go to that call's own list through a context variable.
    """

    global _CAPTURE_DEPTH, _CAPTURE_STATE
    sink: list[warnings.WarningMessage] = []
    token = _TOOL_WARNING_SINK.set(sink)
    with _CAPTURE_LOCK:
        if _CAPTURE_DEPTH == 0:
            state = warnings.catch_warnings()
            state.__enter__()
            warnings.simplefilter("always")
            warnings.showwarning = _route_tool_warning(warnings.showwarning)
            _CAPTURE_STATE = state
        _CAPTURE_DEPTH += 1
    try:
        yield sink
    finally:
        with _CAPTURE_LOCK:
            _CAPTURE_DEPTH -= 1
            if _CAPTURE_DEPTH == 0 and _CAPTURE_STATE is not None:
                _CAPTURE_STATE.__exit__(None, None, None)
                _CAPTURE_STATE = None
        _TOOL_WARNING_SINK.reset(token)


def tool_warning_lines(records: list[warnings.WarningMessage]) -> list[str]:
    """``"<Category>: <message>"`` for each python-hwpx/automation warning, once each, no paths."""

    origins = _warning_origin_dirs()
    lines: list[str] = []
    for record in records:
        category = record.category
        if not (isinstance(category, type) and issubclass(category, _FORWARDED_WARNINGS)):
            continue
        filename = os.path.normcase(str(record.filename or ""))
        from_ours = category.__module__.split(".")[0] in {"hwpx", "hwpx_automation"} or any(
            filename.startswith(origin) for origin in origins
        )
        if not from_ours:
            continue
        line = f"{category.__name__}: {public_text(str(record.message))}"
        if line not in lines:
            lines.append(line)
        if len(lines) >= _MAX_TOOL_WARNINGS:
            break
    return lines


def attach_tool_warnings(payload: dict[str, Any], lines: list[str]) -> dict[str, Any]:
    """*payload* with *lines* added to its ``warnings`` (a list of strings), or to ``coreWarnings``
    when the tool's own ``warnings`` is something else."""

    if not lines and not ("warnings" in payload and payload["warnings"] is None):
        return payload
    result = dict(payload)
    existing = result.get("warnings")
    if existing is None and not lines:
        del result["warnings"]  # a typed output's unset ``warnings``: the result has none
    elif existing is None:
        result["warnings"] = list(lines)
    elif isinstance(existing, list) and all(isinstance(item, str) for item in existing):
        result["warnings"] = existing + [line for line in lines if line not in existing]
    else:
        result["coreWarnings"] = list(lines)
    return result


__all__ = [
    "MIN_PYTHON_HWPX",
    "resolve_policy",
    "save_through_pipeline",
    "visual_complete_block",
    "QualityGateError",
    "CapabilitySkewError",
    "capability_state",
    "assert_write_capability",
    "fail_closed_enabled",
    "package_version",
    "VERDICT_STATUSES",
    "verdict_status",
    "with_verdict",
    "mutation_receipt_payload",
    "collect_save_receipts",
    "capture_tool_warnings",
    "tool_warning_lines",
    "attach_tool_warnings",
]
