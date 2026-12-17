# SPDX-License-Identifier: Apache-2.0
"""Decisions of the bundle refresh (scripts/bundle_refresh_plan.py) and the shape of its workflows.

The refresh itself needs PyPI and the ``plugins-dist`` branch, so it runs in
.github/workflows/plugins-dist-refresh.yml; these tests pin what it decides and
that an unattended export cannot push a bundle that did not start.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "bundle_refresh_plan", ROOT / "scripts" / "bundle_refresh_plan.py"
)
assert _SPEC is not None and _SPEC.loader is not None
refresh = importlib.util.module_from_spec(_SPEC)
sys.modules["bundle_refresh_plan"] = refresh
_SPEC.loader.exec_module(refresh)

WORKFLOWS = ROOT / ".github" / "workflows"
PINS = (
    '"python-hwpx-automation[mcp,preview]==8.1.0",\n'
    '"python-hwpx[preview]==7.1.0",\n'
    'render = ["python-hwpx-automation[oracle]==8.1.0"]\n'
)


def test_bundle_behind_pypi_is_stale_and_exports_the_newest_automation_tag() -> None:
    result = refresh.plan(
        refresh.read_pins(PINS),
        {
            "python-hwpx": ["7.0.3", "7.1.0", "7.3.2", "7.4.0rc1", "8.0.0"],
            "python-hwpx-automation": ["8.1.0", "8.3.1", "9.0.0", "7.5.0"],
        },
    )
    assert result == {
        "stale": "true",
        "tag": "v8.3.1",
        "pinnedCore": "7.1.0",
        "pinnedAutomation": "8.1.0",
        "newestCore": "7.3.2",
        "newestAutomation": "8.3.1",
    }


def test_core_only_release_exports_the_same_automation_tag_again() -> None:
    result = refresh.plan(
        refresh.read_pins(PINS),
        {"python-hwpx": ["7.1.0", "7.1.1"], "python-hwpx-automation": ["8.1.0"]},
    )
    assert (result["stale"], result["tag"]) == ("true", "v8.1.0")


def test_current_bundle_is_left_alone_and_never_moves_back_or_across_a_major() -> None:
    result = refresh.plan(
        refresh.read_pins(PINS),
        {"python-hwpx": ["7.0.3", "8.0.0"], "python-hwpx-automation": ["8.0.2", "9.0.0"]},
    )
    assert (result["stale"], result["tag"]) == ("false", "v8.1.0")


def test_a_bundle_without_both_pins_is_an_error_not_a_quiet_pass() -> None:
    with pytest.raises(refresh.PlanError):
        refresh.read_pins('"python-hwpx[preview]==7.1.0",\n')


def test_refresh_workflow_exports_only_a_stale_bundle_and_only_through_the_export_workflow() -> None:
    text = (WORKFLOWS / "plugins-dist-refresh.yml").read_text(encoding="utf-8")
    assert "workflows: [Release]" in text
    assert "schedule:" in text
    assert "\npermissions:\n  contents: read\n" in text
    assert "if: needs.plan.outputs.stale == 'true'" in text
    assert "uses: ./.github/workflows/plugins-dist.yml" in text
    assert "git push" not in text


def test_export_starts_the_bundle_before_it_pushes() -> None:
    text = (WORKFLOWS / "plugins-dist.yml").read_text(encoding="utf-8")
    assert "workflow_call:" in text
    smoke = text.index("python scripts/claude_locked_runtime_smoke.py")
    push = text.index("git push origin plugins-dist")
    assert smoke < push
    assert "if: inputs.publish" in text
