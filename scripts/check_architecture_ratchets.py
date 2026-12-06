#!/usr/bin/env python3
"""Fail when the P3 architecture baseline changes without an explicit review."""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from pprint import pformat
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = REPOSITORY_ROOT / "src" / "hwpx_automation"
SERVICES_ROOT = PACKAGE_ROOT / "ops_services"

# S-081 removed the last cycle (render contracts extracted to a leaf module);
# the baseline is now exactly zero and must stay there.
EXPECTED_PACKAGE_CYCLES: tuple[tuple[str, ...], ...] = ()

# Modules allowed to import the mcp SDK at all. Everything else must reach the
# SDK through these seams (the audited adapter owns every private access), so a
# novel private-internal dependency cannot appear outside this list unnoticed.
EXPECTED_SDK_IMPORTERS = (
    "hwpx_automation.fastmcp_adapter",
    "hwpx_automation.handlers.quality_render",
    # The minimal profile (#198) builds its own FastMCP server and call handler.
    "hwpx_automation.minimal_profile",
    "hwpx_automation.runtime",
    "hwpx_automation.runtime_services",
)

EXPECTED_SERVICE_LINES = {
    # 8.0: python-hwpx 7.0 has no public border-fill id allocator, so the next
    # free id is computed here with core's own rule (core's private helper is
    # no longer called).
    # 8.0: "no lines" is the document's no-line border fill (Hancom's id 1), not an undefined
    # id "0" (300 -> 313).
    # 8.0: the border fill is found or added by python-hwpx doc.styles.ensure_border_fill; only the
    # two shortcuts stay here (313 -> 51).
    "_border_fill.py": 51,
    # WP-F: add_equation/add_chart/set_header_footer/set_page_number now
    # dispatch to the page/shapes namespaces and .to_dict() the returned
    # living views before this op's dict-mutation contract (result.update()).
    # 8.0: the paragraph index uses paragraph objects being equal (#762) (547 -> 544).
    # 8.0 sync-core 8: header/footer page numbers counted from run.content (544 -> 542).
    # 8.0.2: the count moved to core.content.page_number_count, which also counts Hancom's
    # autoNum-only page number (542 -> 537).
    "content_layout.py": 537,
    # .hwp documents: python-hwpx opens and writes HWP 5.0 itself, so services
    # route .hwp through it and refuse it where they patch HWPX package bytes.
    # Writers that never reach the save gate (core's edit-plan executor and repair) refuse an
    # .hwp already at their output and keep another document already there as .bak:
    # _refuse_existing_hwp_output, _external_output (259 -> 288).
    # _open_text_source closes temporary .hwp ZipFile (288 -> 299).
    "context.py": 299,
    # Receipt-truthfulness repair: the publish decision now compares the
    # produced bytes against the source instead of trusting a field on the
    # domain payload. A payload describing only the structural step suppressed
    # the write entirely while the tool reported ok with twenty-six fills.
    # WP-F (core 6.0 namespace adaptation): add_form_field/fill_form_field now
    # rebuild the 5.x form-field dict shape from FormField/FieldFillResult
    # living views via a local _form_field_to_legacy_dict helper (design §2.3).
    # run_edit_plan runs core's executor inside context._external_output (745 -> 746).
    "form_fields.py": 746,
    # WP-F: insert_picture/replace_picture rebuild the picture-reference and
    # replacement payload shapes from PictureRef/PictureReplacement, whose own
    # to_dict() keys do not match this op's established contract.
    # 8.0: python-hwpx 7.0 dropped doc.media.picture_references(); the 6.x
    # payload is rebuilt once in upstream.picture_reference_payloads, so the
    # local rebuilding went away (208 -> 199).
    # 8.0: add_shape/add_control went away (python-hwpx 7.0 refuses to save the
    # bare elements they appended) (199 -> 169).
    "media.py": 165,  # inline images decode in the builder core, bounded like workspace images
    # WP-F: add_memo/fill now create the host paragraph explicitly before
    # calling notes.add_memo(anchor=...), which has no auto-create fallback
    # (unlike 5.x's add_memo_with_anchor(paragraph=None)).
    # 8.0: python-hwpx 7.0 refuses to save a memo on no paragraph and keeps the
    # memo shape per section: add_memo/attach_memo_field and the memo_shape_id_ref=
    # argument went away, set_memo_shape came in (367 -> 330).
    # 8.0: paragraph objects are dict keys and list.index targets (#762) (330 -> 327).
    "memo_style.py": 327,
    # repair_hwpx refuses an .hwp already at its output, with overwrite too (164 -> 166).
    # #241: core's repair writes into a private temporary folder and the publish module puts
    # the result at the output (a document already there stays as .bak) (166 -> 178).
    "package_validation.py": 206,  # repair_hwpx publishes through the workspace resolver with an if_exists policy; caller limits are clamped; _open_text_source closes temporary .hwp ZipFile
    "planning.py": 202,  # _open_text_source closes temporary .hwp ZipFile
    # S-108: canonical Chrome-path guidance names the 6.x fallback explicitly.
    # 8.0: the layout preview moved into this package (hwpx_automation.preview),
    # so the branches for a core without it went away (585 -> 549).
    "preview_export.py": 560,  # 087: page count is an estimate; preview artifacts publish through the workspace guard; screenshots are staged then published
    "read_query.py": 614,  # _open_text_source closes temporary .hwp ZipFile across read/find callers
    # Receipt-truthfulness repair: the written verification report copied the
    # domain payload's preservation claim verbatim, so an incoherent payload
    # printed a byteIdentical receipt onto a rewritten document. The seam now
    # refuses the impossible combination rather than forwarding it.
    # 8.0: a save python-hwpx 7.0 refuses carries its code as details.coreCode
    # (619 -> 624).
    # An .hwp already on disk is not overwritten: the transaction save refuses
    # (HWP_OVERWRITE_EXISTING) before it makes the .bak (621 -> 626).
    # #241/#242: the transaction save is core.transactions.save_document_with_backup, the one
    # the edit handlers use too (the second copy went); the backup comes after the gate, in the
    # publish module; the non-local write is workspace.replace_file_bytes (626 -> 615).
    "save_policy.py": 615,
    # core 6.1.0 removed HwpxOxmlHeader._update_border_fills_item_count; the
    # hasattr fallback (equivalent direct itemCnt computation) is now the only
    # branch, so the dead private call went away.
    # 8.0: section_index= became section=, and the private border-fill id
    # allocator call moved into _border_fill.py (539 -> 534).
    # 8.0: the new table's index comes from table objects being equal per element
    # (python-hwpx 7.0 #762) instead of an id() loop (534 -> 531).
    # 8.0: column widths go through table.set_column_width and the border fills through
    # the table/cell setters (531 -> 512).
    # 8.0: the border fill comes from doc.styles.ensure_border_fill (512 -> 483).
    "tables.py": 483,
    # 8.0: fill_by_path is hwpx_automation.forms.fill_by_path(doc, ...) now that
    # python-hwpx 7.0 moved it here (617 -> 618).
    # #242: undo_last_edit refuses a .bak that is not the one from just before the current file
    # (UNDO_BACKUP_STALE), rewrites the undo record and says which revisions it swapped;
    # byte_preserving_patch writes the undo record beside its .bak (618 -> 646).
    "transactions.py": 646,
}

EXPECTED_FACADE_LINES = {
    # 8.0: add_memo, attach_memo_field, add_shape, add_control went away (a
    # __getattr__ names their replacements); set_memo_shape came in (1526 -> 1512).
    "hwpx_ops.py": 1512,
    # S-108: shared identity/config helpers replaced duplicated MCP-era parsing.
    # +3: --profile minimal (#198); the option and the server choice live in
    # minimal_profile.py, the facade only wires them.
    # +9: start-up guard wiring (unknown profile/transport, unauthenticated
    # non-loopback HTTP); the guards themselves live in minimal_profile.py.
    "server.py": 280,
}

PRIVATE_ATTRIBUTES = ("_mcp_server", "_tool_manager", "_tools")

EXPECTED_PRIVATE_ACCESSES = (
    (
        "src/hwpx_automation/fastmcp_adapter.py",
        "_mcp_server",
        'runtime = getattr(mcp, "_mcp_server", None)',
    ),
    (
        "src/hwpx_automation/fastmcp_adapter.py",
        "_tool_manager",
        'manager = getattr(mcp, "_tool_manager", None)',
    ),
    (
        "src/hwpx_automation/fastmcp_adapter.py",
        "_tools",
        'tools = getattr(manager, "_tools", None)',
    ),
    (
        "src/hwpx_automation/fastmcp_adapter.py",
        "request_handlers",
        "previous_handler = request_handlers[mcp_types.CallToolRequest]",
    ),
    (
        "src/hwpx_automation/fastmcp_adapter.py",
        "request_handlers",
        "request_handlers[mcp_types.CallToolRequest] = previous_handler",
    ),
    (
        "src/hwpx_automation/fastmcp_adapter.py",
        "request_handlers",
        "request_handlers[mcp_types.CallToolRequest] = strict_call_handler",
    ),
)

C901_PATHS = (
    "src/hwpx_automation/handlers",
    "src/hwpx_automation/ops_services",
    "src/hwpx_automation/runtime.py",
    "src/hwpx_automation/runtime_services.py",
    "src/hwpx_automation/fastmcp_adapter.py",
    "src/hwpx_automation/tool_bindings.py",
    "src/hwpx_automation/server.py",
    "src/hwpx_automation/hwpx_ops.py",
    "src/hwpx_automation/form_fill.py",
    "src/hwpx_automation/office/agent",
    "src/hwpx_automation/office/authoring",
    "src/hwpx_automation/office/compliance",
    "src/hwpx_automation/office/evalplan",
    "src/hwpx_automation/office/form_fill",
    "src/hwpx_automation/office/quality",
    "src/hwpx_automation/office/utilities",
    "src/hwpx_automation/tool_contract.py",
    "src/hwpx_automation/workflow/service.py",
)

# report_parser arrived from python-hwpx unchanged in the 5.0 train — the S-099
# authoring migration had left it behind. Its complexity is relocated, not new:
# core's own ratchet lost the same function on the other side.
EXPECTED_C901 = (
    ("src/hwpx_automation/fastmcp_adapter.py", "_normalize_implicit_none_parameters", 13),
    ("src/hwpx_automation/fastmcp_adapter.py", "_register", 19),
    ("src/hwpx_automation/fastmcp_adapter.py", "normalize_schema", 12),
    ("src/hwpx_automation/form_fill.py", "_build_mapping_analysis", 12),
    ("src/hwpx_automation/form_fill.py", "_canonical_input_from_docx", 13),
    ("src/hwpx_automation/handlers/content_edit.py", "_apply_edit_operation", 20),
    ("src/hwpx_automation/handlers/content_edit.py", "replace_in_paragraph", 14),
    ("src/hwpx_automation/handlers/read_export.py", "_build_read_model", 15),
    ("src/hwpx_automation/handlers/tracked_changes.py", "_validate_tracked_edits", 19),
    ("src/hwpx_automation/handlers/tracked_changes.py", "add_tracked_edit", 12),
    ("src/hwpx_automation/office/agent/blueprint/dump.py", "_make_manifest", 13),
    ("src/hwpx_automation/office/agent/blueprint/mapping.py", "_preflight_graph", 12),
    ("src/hwpx_automation/office/agent/blueprint/model.py", "_validate_public_json", 11),
    ("src/hwpx_automation/office/agent/blueprint/model.py", "validate_replay_request", 14),
    ("src/hwpx_automation/office/agent/blueprint/native.py", "create_root", 13),
    # render-pdf is dispatched ahead of the frozen parser (one branch) so the
    # parser's help and choice errors stay byte-identical to core's golden.
    ("src/hwpx_automation/office/agent/cli.py", "main", 15),
    ("src/hwpx_automation/office/agent/commands.py", "_add", 14),  # 8.0: rows and paragraphs go in through python-hwpx; text through insert_text
    ("src/hwpx_automation/office/agent/commands.py", "_remove", 12),
    ("src/hwpx_automation/office/agent/document.py", "_project_paragraph", 13),
    ("src/hwpx_automation/office/agent/form_plan.py", "_validate_plan_target", 11),
    ("src/hwpx_automation/office/agent/form_plan.py", "_validate_public_plan_request", 11),
    ("src/hwpx_automation/office/agent/form_plan.py", "validate_mixed_form_request", 13),
    ("src/hwpx_automation/office/agent/model.py", "__post_init__", 15),
    ("src/hwpx_automation/office/agent/model.py", "_validate_agent_batch", 16),
    ("src/hwpx_automation/office/agent/path.py", "parse_path", 15),
    ("src/hwpx_automation/office/agent/query.py", "_split_steps", 15),
    ("src/hwpx_automation/office/authoring/__init__.py", "_bridge_to_design_plan", 14),
    ("src/hwpx_automation/office/authoring/__init__.py", "_normalize_block", 12),
    ("src/hwpx_automation/office/authoring/__init__.py", "_normalize_v2_block", 15),
    ("src/hwpx_automation/office/authoring/__init__.py", "_recovery_summary", 12),
    ("src/hwpx_automation/office/authoring/__init__.py", "_validate_block", 19),
    ("src/hwpx_automation/office/authoring/__init__.py", "inspect_document_authoring_quality", 12),
    ("src/hwpx_automation/office/authoring/__init__.py", "validate_document_plan", 11),
    ("src/hwpx_automation/office/authoring/builder/core.py", "_section_feature_flags", 14),
    ("src/hwpx_automation/office/authoring/builder/core.py", "lower", 18),
    ("src/hwpx_automation/office/authoring/presets/proposal.py", "create_proposal_document", 11),
    # 13 -> 11: the title block moved into _with_title_block (#137).
    ("src/hwpx_automation/office/authoring/report_parser.py", "parse_government_report_text", 11),
    # Schema emission shared by both CLI paths: main no longer exceeds C901=10 (#176).
    ("src/hwpx_automation/office/compliance/official_lint.py", "_paragraphs_from_document_plan", 14),
    ("src/hwpx_automation/office/compliance/pii.py", "detect_pii", 13),
    ("src/hwpx_automation/office/compliance/pii.py", "mask_value", 14),
    ("src/hwpx_automation/office/evalplan/runtime.py", "_build_3hak_ladder", 20),
    ("src/hwpx_automation/office/evalplan/runtime.py", "_fill_2022_ladder_detailed", 14),
    ("src/hwpx_automation/office/evalplan/runtime.py", "_fill_rubric_2022_ladder", 14),
    ("src/hwpx_automation/office/evalplan/runtime.py", "_fill_rubric_ae_levels", 15),
    ("src/hwpx_automation/office/evalplan/runtime.py", "_parse_subarea", 11),
    ("src/hwpx_automation/office/evalplan/runtime.py", "_prune_header_empty_bullets", 11),
    ("src/hwpx_automation/office/evalplan/runtime.py", "_ratio_row_source", 14),
    ("src/hwpx_automation/office/evalplan/runtime.py", "fill_achievement", 13),
    ("src/hwpx_automation/office/evalplan/runtime.py", "fill_ratio", 14),
    ("src/hwpx_automation/office/evalplan/runtime.py", "fill_sections", 11),
    ("src/hwpx_automation/office/evalplan/runtime.py", "finalize_evalplan", 19),
    ("src/hwpx_automation/office/evalplan/runtime.py", "plan_structural_ops", 12),
    ("src/hwpx_automation/office/form_fill/classification.py", "_classify", 14),
    ("src/hwpx_automation/office/form_fill/fit/seal.py", "find_seal_anchor", 11),
    ("src/hwpx_automation/office/form_fill/fit/wordbox.py", "extract_glyph_boxes", 17),
    ("src/hwpx_automation/office/form_fill/fit/wordbox.py", "verify_form_fill", 11),
    ("src/hwpx_automation/office/form_fill/guidance.py", "to_markdown", 14),
    ("src/hwpx_automation/office/form_fill/quality.py", "detect_overflow_crossings", 11),
    ("src/hwpx_automation/office/form_fill/quality.py", "score_content", 18),
    ("src/hwpx_automation/office/form_fill/quality.py", "score_render", 12),
    ("src/hwpx_automation/office/form_fill/template_formfit.py", "_analyze_targets", 11),
    # page_guard's collect_metrics (13) and compare_metrics (16) left with the
    # copy: the module re-exports core's hwpx.tools.page_guard (#177).
    ("src/hwpx_automation/ops_services/form_fields.py", "apply_evalplan_fill", 12),
    # 16 -> 15: the missing-core-preview branch left with the 8.0 preview move.
    ("src/hwpx_automation/ops_services/preview_export.py", "render_preview", 15),
    ("src/hwpx_automation/ops_services/read_query.py", "analyze_template_structure", 13),
    ("src/hwpx_automation/ops_services/read_query.py", "find", 20),
    ("src/hwpx_automation/ops_services/read_query.py", "get_paragraphs", 11),
    ("src/hwpx_automation/ops_services/read_query.py", "read_text", 12),
    ("src/hwpx_automation/ops_services/save_policy.py", "_rotate_and_backup_exact", 12),
    ("src/hwpx_automation/ops_services/transactions.py", "_apply_transaction_operation", 20),
    ("src/hwpx_automation/ops_services/transactions.py", "byte_preserving_patch", 23),
    ("src/hwpx_automation/ops_services/transactions.py", "undo_last_edit", 20),
    # 8.1 (#244): the call gate records python-hwpx's warnings around the strict dispatch, which
    # kept its body under its own name.
    ("src/hwpx_automation/runtime.py", "_call_tool_in_scope", 11),
    ("src/hwpx_automation/runtime.py", "_classified_error_payload", 11),
    ("src/hwpx_automation/workflow/service.py", "continue_workflow", 22),
)



def _package_modules() -> dict[str, Path]:
    modules: dict[str, Path] = {}
    for path in PACKAGE_ROOT.rglob("*.py"):
        relative = path.relative_to(PACKAGE_ROOT)
        if path.name == "__init__.py":
            suffix = ".".join(relative.parent.parts)
        else:
            suffix = ".".join(relative.with_suffix("").parts)
        module = "hwpx_automation" + (f".{suffix}" if suffix else "")
        modules[module] = path
    return modules


def _package_import_graph() -> dict[str, set[str]]:
    modules = _package_modules()
    graph = {module: set() for module in modules}
    for module, path in modules.items():
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            targets: list[str] = []
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = importlib.util.resolve_name(
                        "." * node.level + (node.module or ""), package
                    )
                else:
                    base = node.module or ""
                targets = [base]
                if node.module is None:
                    targets.extend(f"{base}.{alias.name}" for alias in node.names)
            graph[module].update(target for target in targets if target in modules)
    return graph


def _cyclic_components(graph: dict[str, set[str]]) -> tuple[tuple[str, ...], ...]:
    index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    cycles: list[tuple[str, ...]] = []

    def visit(module: str) -> None:
        nonlocal index
        indices[module] = lowlinks[module] = index
        index += 1
        stack.append(module)
        on_stack.add(module)
        for dependency in graph[module]:
            if dependency not in indices:
                visit(dependency)
                lowlinks[module] = min(lowlinks[module], lowlinks[dependency])
            elif dependency in on_stack:
                lowlinks[module] = min(lowlinks[module], indices[dependency])
        if lowlinks[module] != indices[module]:
            return
        component: set[str] = set()
        while True:
            item = stack.pop()
            on_stack.remove(item)
            component.add(item)
            if item == module:
                break
        if len(component) > 1 or module in graph[module]:
            cycles.append(tuple(sorted(component)))

    for module in graph:
        if module not in indices:
            visit(module)
    return tuple(sorted(cycles))


def _line_counts(root: Path, names: tuple[str, ...]) -> dict[str, int]:
    return {
        name: len((root / name).read_text(encoding="utf-8").splitlines())
        for name in names
    }


def _private_accesses() -> tuple[tuple[str, str, str], ...]:
    accesses: list[tuple[str, str, str]] = []
    for root in (PACKAGE_ROOT, REPOSITORY_ROOT / "tests"):
        for path in root.rglob("*.py"):
            source_lines = path.read_text(encoding="utf-8").splitlines()
            tree = ast.parse("\n".join(source_lines), filename=str(path))
            for node in ast.walk(tree):
                marker: str | None = None
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value in PRIVATE_ATTRIBUTES
                ):
                    marker = str(node.args[1].value)
                elif isinstance(node, ast.Attribute) and node.attr in PRIVATE_ATTRIBUTES:
                    marker = node.attr
                elif (
                    isinstance(node, ast.Subscript)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "request_handlers"
                ):
                    marker = "request_handlers"
                if marker is not None:
                    accesses.append(
                        (
                            path.relative_to(REPOSITORY_ROOT).as_posix(),
                            marker,
                            source_lines[node.lineno - 1].strip(),
                        )
                    )
    return tuple(sorted(accesses))


def _sdk_importers() -> tuple[str, ...]:
    """Package modules that import the ``mcp`` SDK (any form, any depth)."""

    importers: set[str] = set()
    for module, path in _package_modules().items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                if any(
                    alias.name == "mcp" or alias.name.startswith("mcp.")
                    for alias in node.names
                ):
                    importers.add(module)
            elif isinstance(node, ast.ImportFrom) and not node.level:
                base = node.module or ""
                if base == "mcp" or base.startswith("mcp."):
                    importers.add(module)
    return tuple(sorted(importers))


def _c901_diagnostics() -> tuple[tuple[str, str, int], ...]:
    completed = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", "C901", "--output-format", "json", *C901_PATHS],
        cwd=REPOSITORY_ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode not in {0, 1}:
        raise RuntimeError(f"ruff C901 collection failed:\n{completed.stderr}")
    diagnostics = json.loads(completed.stdout or "[]")
    result: list[tuple[str, str, int]] = []
    for diagnostic in diagnostics:
        match = re.fullmatch(r"`([^`]+)` is too complex \((\d+) > \d+\)", diagnostic["message"])
        if match is None:
            raise RuntimeError(f"unexpected Ruff C901 message: {diagnostic['message']!r}")
        relative = Path(diagnostic["filename"]).resolve().relative_to(REPOSITORY_ROOT)
        result.append((relative.as_posix(), match.group(1), int(match.group(2))))
    return tuple(sorted(result))


EXPECTED_RATCHETS: dict[str, Any] = {
    "package_cycles": EXPECTED_PACKAGE_CYCLES,
    "sdk_importers": EXPECTED_SDK_IMPORTERS,
    "service_lines": EXPECTED_SERVICE_LINES,
    "facade_lines": EXPECTED_FACADE_LINES,
    "private_accesses": EXPECTED_PRIVATE_ACCESSES,
    "c901": EXPECTED_C901,
}


def capture_ratchets() -> dict[str, Any]:
    return {
        "package_cycles": _cyclic_components(_package_import_graph()),
        "sdk_importers": _sdk_importers(),
        "service_lines": _line_counts(
            SERVICES_ROOT, tuple(sorted(EXPECTED_SERVICE_LINES))
        ),
        "facade_lines": _line_counts(
            PACKAGE_ROOT, tuple(sorted(EXPECTED_FACADE_LINES))
        ),
        "private_accesses": _private_accesses(),
        "c901": _c901_diagnostics(),
    }


def assert_ratchets() -> None:
    actual = capture_ratchets()
    mismatches = {
        name: {"expected": EXPECTED_RATCHETS[name], "actual": actual[name]}
        for name in EXPECTED_RATCHETS
        if actual[name] != EXPECTED_RATCHETS[name]
    }
    if mismatches:
        raise RuntimeError("architecture ratchet drift:\n" + pformat(mismatches))


def main() -> int:
    try:
        assert_ratchets()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Architecture ratchets match the exact P3 baseline.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
