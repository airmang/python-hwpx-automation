# SPDX-License-Identifier: Apache-2.0
"""Which arguments of a tool name a file or a folder, checked by the dispatch before the tool runs.

Each tool used to resolve its own paths, so whether a path outside the workspace was refused, and how,
depended on the tool (one read the file's existence first and so told the caller whether something was
there). The dispatch of both profiles now calls :func:`check_path_arguments` with the call's arguments
before the handler: every path argument, and every path inside a plan argument that the tool reads, must
lie inside an authorized workspace root, and one outside is refused with ``WORKSPACE_OUTSIDE_ROOT``
whether or not it exists. Handlers still resolve their paths (to the same answer).

A parameter is a path by its name (:data:`PATH_PARAMETERS`). ``tests/test_tool_paths.py`` fails when a
tool has a parameter named like a path that is in neither that set nor :data:`NOT_PATHS`, so a new tool
cannot leave one unchecked.
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

__all__ = ["NESTED_PATHS", "NOT_PATHS", "PATH_PARAMETERS", "check_path_arguments", "path_values"]

#: Parameter names that name a file or a folder in the workspace, in every tool that has them.
PATH_PARAMETERS = frozenset(
    {
        "before_path",
        "blank_path",
        "candidate_filename",
        "data_filename",
        "destination_filename",
        "directory",
        "exam_md_filename",
        "filename",
        "form_filename",
        "gold_path",
        "image_filename",
        "input_json_path",
        "markdown_path",
        "new_filename",
        "old_filename",
        "output",
        "output_dir",
        "output_filename",
        "output_path",
        "path",
        "reference_filename",
        "registry_path",
        "score_gold_path",
        "source_filename",
        "source_path",
        "template_filename",
        "zip_filename",
    }
)

#: Parameters named like a path that are not one: (tool or ``"*"``, parameter) -> what it is.
NOT_PATHS: Mapping[tuple[str, str], str] = {
    ("*", "filename_pattern"): "a glob applied to names inside the batch",
    ("*", "image_base64"): "image bytes",
    ("*", "image_format"): "a format name",
    ("*", "image_width_mm"): "a length",
    ("*", "target"): "the page part a number goes in",
    ("*", "target_heading_text"): "a heading's text",
    ("*", "max_source_size"): "a size",
    ("*", "expected_output_revision"): "a digest of the output's bytes",
    ("get_document_node", "path"): "a node path inside the document",
    ("dump_document_blueprint", "path"): "a node path inside the document",
}

#: Paths inside a plan argument: tool -> (argument, key) pairs; checked when the key holds a string.
NESTED_PATHS: Mapping[str, tuple[tuple[str, str], ...]] = {
    "run_edit_plan": (("plan", "source"), ("plan", "output"), ("plan", "journalPath")),
    "analyze_form_fill": (("plan", "source"), ("plan", "output")),
    "apply_form_fill": (("plan", "source"), ("plan", "output")),
    "verify_form_fill": (("plan", "source"), ("plan", "output")),
}


def _is_path(tool: str, name: str) -> bool:
    return name in PATH_PARAMETERS and (tool, name) not in NOT_PATHS and ("*", name) not in NOT_PATHS


def path_values(tool: str, arguments: Mapping[str, Any] | None) -> Iterator[str]:
    """Each path the call names: its path arguments, and the paths inside its plan arguments."""

    if not arguments:
        return
    for name, value in arguments.items():
        if isinstance(value, str) and value and _is_path(tool, name):
            yield value
    for argument, key in NESTED_PATHS.get(tool, ()):
        holder = arguments.get(argument)
        value = holder.get(key) if isinstance(holder, Mapping) else None
        if isinstance(value, str) and value:
            yield value


def check_path_arguments(tool: str, arguments: Mapping[str, Any] | None, resolver: Any) -> None:
    """Refuse the call (``WorkspacePathError``) when a path it names lies outside the workspace roots.

    Only where the path points is judged, never whether something is there."""

    for value in path_values(tool, arguments):
        resolver.resolve(value, must_exist=False)
