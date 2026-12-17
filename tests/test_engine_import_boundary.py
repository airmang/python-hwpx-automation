# SPDX-License-Identifier: Apache-2.0
"""The source keeps the import boundary the Claude bundle's vendored engine needs.

``plugins-src/scripts/vendor_claude_engine.py`` leaves the MCP server layer out of the engine copy
and refuses to build when a kept module imports a left-out one. It reads the wheels named by the
bundle's lock, so a new import across the boundary in this source tree went unseen until the lock
moved to the release that carried it: 8.2.0 to 8.3.1 could not be exported as a bundle, and the
bundle stayed on 8.1.0. This test runs the same check on the source tree.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _vendor_module():
    name = "vendor_claude_engine"
    if name in sys.modules:
        return sys.modules[name]
    if sys.version_info < (3, 11):
        # The build script runs on 3.12 in CI and reads the lock with tomllib; the check used here
        # needs none of it, and tomli (a dependency on 3.10) is the same parser.
        import tomli

        sys.modules.setdefault("tomllib", tomli)
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "plugins-src" / "scripts" / "vendor_claude_engine.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_no_kept_module_imports_the_layer_the_engine_leaves_out() -> None:
    vendor = _vendor_module()
    problems = [
        problem
        for problem in vendor.excluded_imports(ROOT / "src")
        if problem.startswith("hwpx_automation")
    ]
    assert problems == []


def test_read_result_masking_is_importable_without_the_server_layer() -> None:
    from hwpx_automation import masking
    from hwpx_automation.handlers import _shared

    assert _shared.mask_read_result is masking.mask_read_result
    assert _shared._mask_pii_text is masking._mask_pii_text
    assert _shared._deep_mask_pii is masking._deep_mask_pii
    assert _shared._mask_texts_as_one is masking.mask_texts_as_one
