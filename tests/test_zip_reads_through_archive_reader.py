"""ZIP archives from outside are read through core's ``hwpx.opc.security.ArchiveReader``.

The reader holds the limits in one place: the guard once on opening, then every member's inflated bytes
counted against one running total. A module that opened ``zipfile.ZipFile`` and counted for itself kept
its own copy of that loop, and a limit fixed in one copy stayed missing in the others. A new direct read
fails here until it goes through the reader, or is listed below with why it may stay.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

#: (module, function) -> why it may open a ZIP for reading without ArchiveReader.
ALLOWED_DIRECT_ZIP_READS: dict[tuple[str, str], str] = {
    ("hwpx_automation/office/agent/blueprint/bundle.py", "read_blueprint_bundle"): (
        "the bundle's own checks on the central directory first; every member is then read through "
        "an ArchiveReader that borrows the same archive"
    ),
    ("hwpx_automation/office/authoring/presets/proposal.py", "_asset_info"): "central directory only (sizes)",
    ("hwpx_automation/workflow/render_queue.py", "inspect_hwpx"): (
        "an inspection report for the render policy: it counts the inflated size and reports encrypted, "
        "symlink and traversal entries instead of refusing them, and keeps no member's content"
    ),
}

_READ_CALLS = ("ZipFile", "read_member", "read_zip_members", "testzip", "guard_zip_file")


def _direct_zip_reads() -> set[tuple[str, str, str]]:
    found: set[tuple[str, str, str]] = set()
    for path in sorted((SRC / "hwpx_automation").rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        stack: list[str] = []

        class Visitor(ast.NodeVisitor):
            def visit_FunctionDef(self, node: ast.AST) -> None:
                stack.append(node.name)  # type: ignore[attr-defined]
                self.generic_visit(node)
                stack.pop()

            visit_AsyncFunctionDef = visit_FunctionDef
            visit_ClassDef = visit_FunctionDef

            def visit_Call(self, node: ast.Call) -> None:
                func = node.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                if name in _READ_CALLS:
                    mode = None
                    if name == "ZipFile":
                        if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                            mode = node.args[1].value
                        for keyword in node.keywords:
                            if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
                                mode = keyword.value.value
                    if mode not in ("w", "a", "x"):
                        found.add((rel, stack[0] if stack else "<module>", name))
                self.generic_visit(node)

        Visitor().visit(tree)
    return found


def test_zip_reads_go_through_archive_reader() -> None:
    found = _direct_zip_reads()
    unlisted = sorted(
        f"{rel} {where}: {name}(...)"
        for rel, where, name in found
        if name != "ZipFile" or (rel, where) not in ALLOWED_DIRECT_ZIP_READS
    )
    assert not unlisted, (
        "read ZIP archives from outside through hwpx.opc.security.ArchiveReader; a site that reads only "
        "the central directory may be added to ALLOWED_DIRECT_ZIP_READS with its reason:\n" + "\n".join(unlisted)
    )
    stale = sorted(
        f"{rel} {where}" for rel, where in ALLOWED_DIRECT_ZIP_READS if (rel, where, "ZipFile") not in found
    )
    assert not stale, "remove from ALLOWED_DIRECT_ZIP_READS (no longer there):\n" + "\n".join(stale)
