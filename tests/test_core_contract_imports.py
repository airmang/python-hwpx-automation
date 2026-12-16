"""Every name this package imports from python-hwpx is one the core promises to keep.

The core locks its public names in ``tests/data/public_surface.json``. Names imported from the top-level
``hwpx``, ``hwpx.model`` and ``hwpx.objects`` are in that lock by definition; names imported by module path
(``hwpx.table_patch.fill_cells``) are in it only when the core listed them. ``tests/data/core_module_imports.json``
is this package's side of that agreement: the module-path names ``src`` imports today. Importing a new one
fails here until it is added to the file -- and to the core's lock (``scripts/public_surface_lock.py``
``MODULE_NAMES``), which the second test checks when a core checkout with those names is installed.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "tests" / "data" / "core_module_imports.json"
PUBLIC_PACKAGES = ("hwpx", "hwpx.model", "hwpx.objects")


def _module_path_imports() -> dict[str, list[str]]:
    found: dict[str, set[str]] = {}
    for path in sorted((ROOT / "src").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                if node.module == "hwpx" or node.module.startswith("hwpx."):
                    if node.module not in PUBLIC_PACKAGES:
                        found.setdefault(node.module, set()).update(alias.name for alias in node.names)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("hwpx."):
                        found.setdefault(alias.name, set()).add("<module>")
    return {module: sorted(names) for module, names in sorted(found.items())}


def _ledger() -> dict:
    return json.loads(LEDGER.read_text(encoding="utf-8"))


def test_module_path_imports_from_the_core_are_the_listed_ones() -> None:
    assert _module_path_imports() == _ledger()["imports"], (
        "src imports a python-hwpx name by module path that tests/data/core_module_imports.json does not list "
        "(or no longer imports a listed one). Prefer hwpx / hwpx.model / hwpx.objects; otherwise add the name to "
        "the file and to the core's public surface lock."
    )


def test_no_underscore_module_of_the_core_is_imported() -> None:
    private = [module for module in _module_path_imports() if any(part.startswith("_") for part in module.split("."))]
    assert private == []


def test_listed_imports_are_in_the_core_lock_when_the_core_has_them() -> None:
    import hwpx

    lock_path = Path(hwpx.__file__).resolve().parents[2] / "tests" / "data" / "public_surface.json"
    if not lock_path.is_file():
        pytest.skip("python-hwpx is not installed from a checkout: no public surface lock to read")
    locked = json.loads(lock_path.read_text(encoding="utf-8"))["module"]
    if "hwpx.table_patch" not in locked:
        pytest.skip("this python-hwpx predates the lock of the names automation imports")
    ledger = _ledger()
    not_promised = ledger["not_in_core_lock"]
    missing = [
        f"{module}.{name}"
        for module, names in ledger["imports"].items()
        for name in names
        if name not in locked.get(module, {}) and name not in not_promised.get(module, [])
    ]
    assert missing == []
