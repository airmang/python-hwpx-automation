"""The tag gate dry run tolerates an undated changelog only before approval.

An `unreleased-candidate` source names the next automation version (pyproject,
identity) while its notes still sit under [Unreleased]; the dated section comes
with the release commit. The dry run reports that, and a tag run still refuses.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def _gate():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("check_tag_release_gate", SCRIPTS / "check_tag_release_gate.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _undated_candidate(gate, monkeypatch) -> str:
    coords = gate.coordinates(gate.load_identity())
    version = coords.candidate.automation
    monkeypatch.setattr(gate, "_project_version", lambda relative: version)
    monkeypatch.setattr(gate, "_changelog_version", lambda: "0.0.1")
    monkeypatch.setattr(gate, "_changelog_heading_is_dated", lambda version: False)
    monkeypatch.setattr(gate, "check_promotion_not_premature", lambda coords: [])
    return version


def test_dry_run_reports_the_changelog_rules_for_an_unapproved_candidate(monkeypatch, capsys) -> None:
    gate = _gate()
    coords = gate.coordinates(gate.load_identity())
    if coords.status == gate.PUBLISHABLE_STATUS:
        monkeypatch.setattr(gate, "PUBLISHABLE_STATUS", "not-" + coords.status)
    version = _undated_candidate(gate, monkeypatch)

    errors = gate.run_gate(f"v{version}", dry_run=True)

    assert errors == []
    out = capsys.readouterr().out
    assert "dry-run note: tag" in out and "does not match changelog 0.0.1" in out
    assert "must be dated" in out


def test_tag_run_still_refuses_an_undated_changelog(monkeypatch) -> None:
    gate = _gate()
    version = _undated_candidate(gate, monkeypatch)

    errors = gate.run_gate(f"v{version}", dry_run=False)

    assert any("does not match changelog 0.0.1" in error for error in errors)
    assert any("must be dated" in error for error in errors)


def test_dry_run_of_an_approved_source_enforces_the_changelog(monkeypatch) -> None:
    gate = _gate()
    coords = gate.coordinates(gate.load_identity())
    monkeypatch.setattr(gate, "PUBLISHABLE_STATUS", coords.status)
    monkeypatch.setattr(gate, "_readme_declares_release_approved", lambda: True)
    version = _undated_candidate(gate, monkeypatch)

    errors = gate.run_gate(f"v{version}", dry_run=True)

    assert any("must be dated" in error for error in errors)
