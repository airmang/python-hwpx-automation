# SPDX-License-Identifier: Apache-2.0
"""Pure parts of the post-release check (python-hwpx-automation#247).

The check itself needs PyPI, uv and the release tag, so it runs in
.github/workflows/post-release.yml; these tests pin the decisions it makes.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location(
    "post_release_check", ROOT / "scripts" / "post_release_check.py"
)
assert _SPEC is not None and _SPEC.loader is not None
check = importlib.util.module_from_spec(_SPEC)
sys.modules["post_release_check"] = check
_SPEC.loader.exec_module(check)

WORKFLOW = ROOT / ".github" / "workflows" / "post-release.yml"


def test_newest_patch_stays_on_the_pinned_minor_line() -> None:
    versions = ["7.0.0", "7.0.3", "7.0.10", "7.1.0", "7.0.11rc1", "6.9.9"]
    assert check.newest_patch(versions, "7.0.3") == "7.0.10"
    assert check.newest_patch(versions, "7.1.0") == "7.1.0"
    assert check.newest_patch(versions, "8.0.0") is None
    assert check.newest_patch(versions, "7.0.3rc1") is None


def test_newest_in_major_crosses_minor_lines_but_not_majors() -> None:
    versions = ["7.0.3", "7.1.0", "7.3.2", "7.4.0rc1", "8.0.0", "6.12.0"]
    assert check.newest_in_major(versions, "7.1.0") == "7.3.2"
    assert check.newest_in_major(versions, "7.3.2") == "7.3.2"
    assert check.newest_in_major(versions, "8.0.0") == "8.0.0"
    assert check.newest_in_major(versions, "9.0.0") is None
    assert check.newest_in_major(versions, "7.1.0rc1") is None


def test_bundle_left_behind_fails_unless_the_run_follows_a_release(monkeypatch) -> None:
    checker = check.Checker.__new__(check.Checker)
    checker.bundle_pins = lambda: {"python-hwpx": "7.1.0", "python-hwpx-automation": "8.1.0"}
    served = {"python-hwpx": ["7.1.0", "7.3.2"], "python-hwpx-automation": ["8.1.0"]}
    monkeypatch.setattr(check, "pypi_releases", lambda name: served[name])
    checks = checker.bundle_current()
    assert checks["bundleCoreIsNewestInMajor"] == {"ok": False, "actual": "7.1.0", "expected": "7.3.2"}
    assert checks["bundleAutomationIsNewestInMajor"]["ok"] is True

    text = WORKFLOW.read_text(encoding="utf-8")
    assert 'if [ "${EVENT}" = "workflow_run" ]; then args+=(--allow-stale-bundle); fi' in text


def test_default_coordinates_are_the_observed_public_ones() -> None:
    identity = json.loads(
        (ROOT / "src" / "hwpx_automation" / "identity.json").read_text(encoding="utf-8")
    )
    public = identity["releaseState"]["currentPublic"]
    assert check.public_coordinates(identity) == (
        public["primaryApplication"],
        public["pythonHwpx"],
    )


def test_bundle_pin_pattern_reads_extras() -> None:
    text = (
        '"python-hwpx-automation[mcp,preview]==8.0.2",\n'
        '"python-hwpx[preview]==7.0.3",\n'
        'render = ["python-hwpx-automation[oracle]==8.0.2"]\n'
    )
    assert check._PIN.findall(text) == [
        ("python-hwpx-automation", "8.0.2"),
        ("python-hwpx", "7.0.3"),
        ("python-hwpx-automation", "8.0.2"),
    ]


def test_workflow_runs_after_release_weekly_and_reads_only() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "workflows: [Release]" in text
    assert "github.event.workflow_run.conclusion == 'success'" in text
    assert "schedule:" in text and "cron:" in text
    assert "permissions:\n  contents: read\n" in text
    assert "scripts/post_release_check.py" in text
    assert "${{ secrets." not in text
    for line in text.splitlines():
        if "uses:" in line:
            # Every action is pinned to a full commit SHA.
            reference = line.split("@", 1)[1].split()[0]
            assert len(reference) == 40, line
