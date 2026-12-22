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

_HSPEC = importlib.util.spec_from_file_location(
    "hermes_catalog_entry", ROOT / "scripts" / "hermes_catalog_entry.py"
)
assert _HSPEC is not None and _HSPEC.loader is not None
hermes = importlib.util.module_from_spec(_HSPEC)
sys.modules["hermes_catalog_entry"] = hermes
_HSPEC.loader.exec_module(hermes)

WORKFLOWS = ROOT / ".github" / "workflows"
OLD_SHA = "f701da91b5f9b1a2bbd380f56adb8724bb9ed1a4"
NEW_SHA = "0123456789abcdef0123456789abcdef01234567"
PUBLISHED_ENTRY = (
    "name: hwpx-plugin\n"
    "repo: https://github.com/airmang/python-hwpx-automation\n"
    f"sha: {OLD_SHA}\n"
    "subdir: hermes-plugin/hwpx-plugin\n"
    'description: "Runs `uv run --frozen` from the bundled uv.lock '
    "(python-hwpx-automation[mcp,preview]==8.1.0, python-hwpx[preview]==7.1.0, every package "
    'sha256-pinned); no self-updater."\n'
    'requires_hermes: ">=0.23.0"\n'
    'version: "8.1.0"\n'
    "readme: false\n"
)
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


def test_reexport_of_the_same_tag_keeps_the_source_of_the_current_bundle() -> None:
    record = f'{{"source": "{NEW_SHA}", "tag": "v8.3.2"}}\n'
    assert refresh.source_ref(record, "v8.3.2") == NEW_SHA
    # A new automation release is built from its own tag again.
    assert refresh.source_ref(record, "v8.4.0") == ""


@pytest.mark.parametrize("record", ["", "[]", '{"tag": "v8.3.2"}', '{"source": "main", "tag": "v8.3.2"}'])
def test_an_unreadable_export_record_falls_back_to_the_tag(record: str) -> None:
    assert refresh.source_ref(record, "v8.3.2") == ""


def test_a_bundle_without_both_pins_is_an_error_not_a_quiet_pass() -> None:
    with pytest.raises(refresh.PlanError):
        refresh.read_pins('"python-hwpx[preview]==7.1.0",\n')


def test_hermes_entry_moves_the_pin_version_and_described_engines_and_nothing_else() -> None:
    pins = {"python-hwpx": "7.3.2", "python-hwpx-automation": "8.4.0"}
    entry = hermes.updated_entry(PUBLISHED_ENTRY, sha=NEW_SHA, version="8.4.0", pins=pins)
    assert entry == (
        PUBLISHED_ENTRY.replace(OLD_SHA, NEW_SHA)
        .replace('version: "8.1.0"', 'version: "8.4.0"')
        .replace("python-hwpx-automation[mcp,preview]==8.1.0", "python-hwpx-automation[mcp,preview]==8.4.0")
        .replace("python-hwpx[preview]==7.1.0", "python-hwpx[preview]==7.3.2")
    )
    assert 'requires_hermes: ">=0.23.0"' in entry
    assert hermes.published_sha(entry) == NEW_SHA

    text = hermes.note(old_sha=OLD_SHA, new_sha=NEW_SHA, version="8.4.0", pins=pins, entry=entry)
    assert f"compare/{OLD_SHA}...{NEW_SHA}" in text
    assert f"sha: {NEW_SHA}" in text


def test_hermes_entry_refuses_a_short_sha_and_an_entry_it_cannot_read() -> None:
    pins = {"python-hwpx": "7.3.2", "python-hwpx-automation": "8.4.0"}
    with pytest.raises(hermes.EntryError):
        hermes.updated_entry(PUBLISHED_ENTRY, sha=NEW_SHA[:12], version="8.4.0", pins=pins)
    with pytest.raises(hermes.EntryError):
        hermes.updated_entry(PUBLISHED_ENTRY.replace(f"sha: {OLD_SHA}\n", ""), sha=NEW_SHA, version="8.4.0", pins=pins)
    with pytest.raises(hermes.EntryError):
        hermes.updated_entry(
            PUBLISHED_ENTRY.replace(", python-hwpx[preview]==7.1.0", ""), sha=NEW_SHA, version="8.4.0", pins=pins
        )


def test_hermes_catalogue_job_writes_only_an_issue_in_this_repository() -> None:
    text = (WORKFLOWS / "plugins-dist-refresh.yml").read_text(encoding="utf-8")
    job = text[text.index("  hermes-catalog:"):]
    assert "issues: write" in job
    assert "contents: read" in job
    assert "if: steps.entry.outputs.stale == 'true'" in job
    assert '--repo "${GITHUB_REPOSITORY}"' in job
    assert "gh pr" not in job
    assert "git push" not in job


def test_refresh_workflow_exports_only_a_stale_bundle_and_only_through_the_export_workflow() -> None:
    text = (WORKFLOWS / "plugins-dist-refresh.yml").read_text(encoding="utf-8")
    assert "workflows: [Release]" in text
    assert "schedule:" in text
    assert "\npermissions:\n  contents: read\n" in text
    assert "if: needs.plan.outputs.stale == 'true'" in text
    assert "uses: ./.github/workflows/plugins-dist.yml" in text
    assert "source_ref: ${{ steps.plan.outputs.source_ref }}" in text
    assert "source_ref: ${{ needs.plan.outputs.source_ref }}" in text
    assert "git push" not in text


def test_export_starts_the_bundle_before_it_pushes() -> None:
    text = (WORKFLOWS / "plugins-dist.yml").read_text(encoding="utf-8")
    assert "workflow_call:" in text
    smoke = text.index("python scripts/claude_locked_runtime_smoke.py")
    push = text.index("git push origin plugins-dist")
    assert smoke < push
    assert "if: inputs.publish" in text
