# SPDX-License-Identifier: Apache-2.0
"""Every document byte this package writes to disk goes through the publish module (#241).

The publish module is ``hwpx_automation/workspace.py``: ``publish_document_bytes`` /
``publish_document_file`` (``.hwp`` refusal, the existing-output rule, the atomic write, the
check after writing with the way back, the ``.bak`` and its undo record), the guarded
``WorkspaceResolver.atomic_publish_bytes`` underneath, ``keeping_replaced_output`` around a
writer that publishes on its own, and ``replace_file_bytes`` for backups and paths no guard
covers.

This test reads the source of ``src/hwpx_automation`` and lists every call that can put bytes in a file: ``write_bytes``, ``open``/``os.fdopen`` in a
binary write mode, ``os.replace``/``rename``/``link``/``write``, ``shutil.copy*``/``move``,
``ZipFile(..., "w"|"a"|"x")``, any ``.save(...)`` and ``.to_bytes(...)`` call, and the gate
savers ``save_gate_report``/``save_through_pipeline``. Each site outside the publish module
must be in ``document_write_sites.json`` with a class and a reason:

* ``staging`` - a temporary file a writer stages and checks before the publish module
  publishes its bytes (or throws it away);
* ``not-document`` - not a document (PDF, PNG, JSON, a blueprint archive, a cache of a
  remote document in a private folder, the mail-merge archive built in memory);
* ``core-writer-wrapped`` - python-hwpx writes the file itself and the call runs inside the
  publish module's ``keeping_replaced_output`` (core's edit-plan executor);
* ``in-memory`` - serialization that stays in memory;
* ``delegates`` - a method named ``save`` that writes nothing itself and calls the gated save.

There is no ``document`` class: a write of document bytes to its final path outside the
publish module fails this test. A new site fails it too, and so does a listed site that is
gone (the list only shrinks).
"""

from __future__ import annotations

import ast
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "hwpx_automation"
PUBLISH_MODULE = "src/hwpx_automation/workspace.py"
# The plugin's command-line scripts ship apart from this package and run on python-hwpx alone, so
# they cannot call the publish module; they must leave the package and its XML to python-hwpx
# (#243): no ZIP writes. plugins-src/scripts/check_product_boundary.py checks the same.
SHIPPED_SCRIPTS = (
    ROOT / "plugins-src" / "scripts" / "zip_replace_all.py",
    ROOT / "plugins-src" / "scripts" / "fix_namespaces.py",
)
ALLOWLIST = Path(__file__).with_name("document_write_sites.json")
CLASSES = {"staging", "not-document", "core-writer-wrapped", "in-memory", "delegates"}

_OS_CALLS = {"replace", "rename", "link", "write"}
_SHUTIL_CALLS = {"copy", "copy2", "copyfile", "copytree", "move"}
# Gate savers and python-hwpx functions that write the file they are given.
_NAMED_WRITERS = {
    "save_gate_report",
    "save_through_pipeline",
    "apply_edit_plan",
    "repair_repack",
    "repair_from_recovered",
}


def _mode_of(call: ast.Call, position: int) -> str | None:
    if len(call.args) > position and isinstance(call.args[position], ast.Constant):
        value = call.args[position].value
        return value if isinstance(value, str) else None
    for keyword in call.keywords:
        if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
            value = keyword.value.value
            return value if isinstance(value, str) else None
    return None


def _writes_binary(mode: str | None) -> bool:
    return mode is not None and "b" in mode and any(flag in mode for flag in "wax+")


def _site_name(call: ast.Call) -> str | None:
    func = call.func
    if isinstance(func, ast.Name):
        if func.id in _NAMED_WRITERS:
            return func.id
        if func.id == "open" and _writes_binary(_mode_of(call, 1)):
            return "open"
        if func.id == "ZipFile" and (_mode_of(call, 1) or "r")[0] in "wax":
            return "ZipFile"
        return None
    if not isinstance(func, ast.Attribute):
        return None
    owner = func.value
    owner_name = owner.id if isinstance(owner, ast.Name) else None
    attr = func.attr
    if attr in _NAMED_WRITERS:
        return attr
    if attr == "ZipFile" and (_mode_of(call, 1) or "r")[0] in "wax":
        return "zipfile.ZipFile"
    if attr == "fdopen" and owner_name == "os" and _writes_binary(_mode_of(call, 1)):
        return "os.fdopen"
    if attr == "open" and _writes_binary(_mode_of(call, 0)):
        return ".open"
    if owner_name == "os" and attr in _OS_CALLS:
        return f"os.{attr}"
    if owner_name == "shutil" and attr in _SHUTIL_CALLS:
        return f"shutil.{attr}"
    if attr == "run" and any(
        keyword.arg == "output_path"
        and not (isinstance(keyword.value, ast.Constant) and keyword.value.value is None)
        for keyword in call.keywords
    ):
        return ".run(output_path=)"  # python-hwpx SavePipeline.run writes output_path
    if attr in {"write_bytes", "save", "to_bytes", "rename"}:
        return f".{attr}"
    if attr == "replace" and len(call.args) == 1 and not call.keywords:
        return ".replace"  # Path.replace(target); str.replace takes two arguments
    return None


def _scan(path: Path) -> list[tuple[str, str, str]]:
    """(file, enclosing function, call) for every write site in *path*."""

    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    relative = path.relative_to(ROOT).as_posix()
    sites: list[tuple[str, str, str]] = []

    def visit(node: ast.AST, scope: list[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                visit(child, scope + [child.name])
                continue
            if isinstance(child, ast.Call):
                name = _site_name(child)
                if name is not None:
                    sites.append((relative, ".".join(scope) or "<module>", name))
            visit(child, scope)

    visit(tree, [])
    return sites


def _all_sites() -> Counter[tuple[str, str, str]]:
    sites: Counter[tuple[str, str, str]] = Counter()
    for path in sorted(PACKAGE.rglob("*.py")):
        sites.update(_scan(path))
    return sites


def _allowlist() -> dict[tuple[str, str, str], dict[str, object]]:
    payload = json.loads(ALLOWLIST.read_text(encoding="utf-8"))
    entries: dict[tuple[str, str, str], dict[str, object]] = {}
    for entry in payload["sites"]:
        key = (entry["file"], entry["function"], entry["call"])
        assert key not in entries, f"listed twice: {key}"
        entries[key] = entry
    return entries


def test_the_allowlist_has_only_known_classes_and_reasons() -> None:
    for key, entry in _allowlist().items():
        assert entry["class"] in CLASSES, (key, entry["class"])
        assert isinstance(entry.get("reason"), str) and entry["reason"].strip(), key
        assert isinstance(entry.get("count"), int) and entry["count"] >= 1, key
        assert key[0] != PUBLISH_MODULE, f"the publish module needs no entry: {key}"


def test_no_document_write_outside_the_publish_module() -> None:
    found = _all_sites()
    allowed = _allowlist()
    unlisted = {
        key: count
        for key, count in found.items()
        if key[0] != PUBLISH_MODULE and (key not in allowed or count > int(allowed[key]["count"]))
    }
    assert unlisted == {}, (
        "a call that writes a file outside the publish module (workspace.py). Write document "
        "bytes through workspace.publish_document_bytes/publish_document_file; anything else "
        f"needs an entry with its class and reason in {ALLOWLIST.name}: {unlisted}"
    )


def test_the_allowlist_only_shrinks() -> None:
    found = _all_sites()
    stale = {
        key: (entry["count"], found.get(key, 0))
        for key, entry in _allowlist().items()
        if found.get(key, 0) < int(entry["count"])
    }
    assert stale == {}, f"sites listed in {ALLOWLIST.name} that are gone or fewer: lower or drop them: {stale}"


def test_no_listed_site_writes_a_document_to_its_final_path() -> None:
    # The class list has no "document": the count of document writes outside the module is 0.
    assert all(entry["class"] in CLASSES for entry in _allowlist().values())
    assert "document" not in CLASSES


def test_shipped_scripts_write_no_zip_themselves() -> None:
    # #243: the plugin scripts are thin wrappers over python-hwpx (replace_package_text,
    # normalize_package_namespaces); they open no ZIP for writing.
    for path in SHIPPED_SCRIPTS:
        calls = {name for _file, _function, name in _scan(path)}
        assert not calls & {"ZipFile", "zipfile.ZipFile"}, (path.name, calls)
