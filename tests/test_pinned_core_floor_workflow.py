from __future__ import annotations

from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


def test_floor_gate_bootstraps_its_dependencies_before_running() -> None:
    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "tests.yml").read_text(
            encoding="utf-8"
        )
    )
    steps = workflow["jobs"]["test"]["steps"]
    names = [step.get("name") for step in steps]
    bootstrap_index = names.index("Install pinned-floor gate dependencies")
    gate_index = names.index("Pinned core satisfies the declared floor")

    assert bootstrap_index < gate_index
    command = steps[bootstrap_index]["run"]
    assert "python -m pip install" in command
    assert "packaging>=23.0" in command
    assert "tomli>=2.0; python_version < '3.11'" in command


def test_edit_compatibility_runs_against_a_pinned_candidate_without_skips() -> None:
    import re

    workflow = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    steps = workflow["jobs"]["edit-compatibility"]["steps"]
    core = next(step["with"] for step in steps
                if step.get("with", {}).get("repository") == "airmang/python-hwpx")
    assert re.fullmatch(r"[0-9a-f]{40}", core["ref"])
    commands = "\n".join(step.get("run", "") for step in steps)
    for suite in ("agent_runtime_parity/test_agent_table_page_flow", "test_design_marked_profiles",
                  "test_tool_result_warnings"):
        assert f"tests/{suite}.py" in commands
    assert "--junitxml" in commands and "skipped" in commands
