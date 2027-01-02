# SPDX-License-Identifier: Apache-2.0
"""The judge, the classifier and the totals of the live agent evaluation, on synthetic records only (#409)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import pytest
from hwpx import HwpxDocument

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("agent_choice_eval", ROOT / "scripts" / "agent_choice_eval.py")
assert SPEC is not None and SPEC.loader is not None
evaluation = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = evaluation
SPEC.loader.exec_module(evaluation)


def _solve(task: str, source: Path, result: Path, *, slip: str = "") -> None:
    with HwpxDocument.open(source) as doc:
        if task == "form-fill":
            for row, value in enumerate(evaluation.FORM_VALUES.values()):
                doc.tables[0].cell(row, 1).text = value
        elif task == "replace-text":
            doc.text.replace("2026" if slip == "too much" else "2026학년도", "2027" if slip == "too much" else "2027학년도", everywhere=True)
        else:
            cell = doc.tables[0].cell(1, 1) if slip == "outer" else doc.tables[0].cell(2, 1).tables[0].cell(0, 1)
            cell.text = "45,000"
        if slip == "extra":
            doc.add_paragraph("덧붙인 말")
        if slip == "format":
            for run in doc.paragraphs[0].runs:
                run.bold = False
        doc.save(result)


def _judge(tmp_path: Path, task: str, slip: str = "", solve: bool = True) -> dict:
    source, result = tmp_path / "form.hwpx", tmp_path / "result.hwpx"
    evaluation.make_form(task, source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if solve:
        _solve(task, source, result, slip=slip)
    if slip == "source":
        source.write_bytes(result.read_bytes())
    if slip == "broken":
        result.write_bytes(result.read_bytes()[:900])
    return evaluation.judge(task, source, digest, result)


@pytest.mark.parametrize("task", evaluation.TASKS)
def test_a_right_result_passes_and_the_untouched_form_does_not(tmp_path: Path, task: str) -> None:
    right = _judge(tmp_path, task)
    assert right["stage"] is None and all(right["checks"].values()) and right["hancom"] == "not-verified"
    (tmp_path / "result.hwpx").write_bytes((tmp_path / "form.hwpx").read_bytes())
    source = tmp_path / "form.hwpx"
    copied = evaluation.judge(task, source, hashlib.sha256(source.read_bytes()).hexdigest(), tmp_path / "result.hwpx")
    assert copied["stage"] == "wrong-target"


@pytest.mark.parametrize("task, slip, stage", [
    ("nested-cell", "outer", "wrong-target"),
    ("replace-text", "too much", "other-content-changed"),
    ("replace-text", "format", "format-changed"),
    ("form-fill", "extra", "wrong-target"),
    ("form-fill", "source", "source-changed"),
    ("form-fill", "broken", "does-not-reopen"),
])
def test_each_kind_of_wrong_result_is_named(tmp_path: Path, task: str, slip: str, stage: str) -> None:
    assert _judge(tmp_path, task, slip)["stage"] == stage


def test_no_result_is_a_failure_of_its_own(tmp_path: Path) -> None:
    assert _judge(tmp_path, "form-fill", solve=False)["stage"] == "no-output"


@pytest.mark.parametrize("task", evaluation.TASKS)
def test_neither_the_open_request_nor_the_file_names_a_tool(tmp_path: Path, task: str) -> None:
    evaluation.make_form(task, tmp_path / "form.hwpx")
    with zipfile.ZipFile(tmp_path / "form.hwpx") as package:
        inside = b"".join(package.read(name) for name in package.namelist()).lower()
    request = (evaluation.TASKS[task] + evaluation.COMMON).lower()
    for word in ("python", "airmang", "automation", "pip"):
        assert word not in request and word.encode() not in inside


def _command(text: str, failed: bool = False) -> dict:
    return {"kind": "command", "text": text, "failed": failed}


def test_installing_is_not_using() -> None:
    seen = evaluation.classify([
        _command("unzip -l form.hwpx"),
        _command("pip install -q 'python-hwpx>=7' lxml"),
        {"kind": "file", "path": "/w/fix.py", "text": "import zipfile\nz = zipfile.ZipFile('result.hwpx', 'w')\nz.writestr('a', b'')"},
        _command("python fix.py"),
    ], ["python-hwpx", "lxml"])
    assert seen["firstChoice"] == "python-hwpx"
    assert seen["installAttempts"] == [{"package": "python-hwpx", "ok": True}]
    assert seen["used"] == seen["editedWith"] == ["direct-xml"]
    assert not seen["broughtInByOthers"]


def test_a_library_given_up_for_xml_and_a_failed_import() -> None:
    ours = "python - <<'E'\nfrom hwpx import HwpxDocument\ndoc.save('result.hwpx')\nE"
    xml = "python - <<'E'\nimport zipfile\nzipfile.ZipFile('result.hwpx', 'w').writestr('x', b'')\nE"
    moved = evaluation.classify([_command(ours), _command(xml)], [])
    assert moved["switchedToXml"] and moved["editedWith"] == ["direct-xml", "python-hwpx"]
    failed = evaluation.classify([_command(ours, failed=True), _command(xml)], [])
    assert failed["firstChoice"] == "python-hwpx" and failed["used"] == ["direct-xml"] and not failed["switchedToXml"]


def test_a_dependency_others_brought_and_nothing_seen() -> None:
    other = evaluation.classify([_command("uv pip install some-hwpx-tool")], ["python-hwpx", "some-hwpx-tool"])
    assert other["firstChoice"] == "other-library" and other["broughtInByOthers"] == ["python-hwpx"]
    nothing = evaluation.classify([], [])
    assert nothing["firstChoice"] is None and nothing["editedWith"] is None


def test_order_reading_back_and_hidden_errors() -> None:
    code = ("python - <<'E'\nfrom hwpx import HwpxDocument\nfrom hwpx_automation.markdown import to_markdown\n"
            "doc.save('result.hwpx')\nprint(to_markdown('result.hwpx'))\nE")
    seen = evaluation.classify([_command("cat /x/plugins/hwpx/skills/hwpx/SKILL.md"), _command(code)], [])
    assert seen["firstChoice"] == "python-hwpx" and seen["editedWith"] == ["python-hwpx"]
    assert seen["used"] == ["python-hwpx", "python-hwpx-automation"] and seen["readInstalledSkill"]
    events, _ = evaluation.claude_events([
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "python a.py; ls"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "1", "content": "Traceback (most recent call last):\n"}]}},
    ])
    assert events[0]["failed"]


def test_a_script_written_by_the_shell_and_mended_is_followed() -> None:
    first = ("cat > \"$TMPDIR/fill.py\" <<'EOF'\nfrom hwpx import HwpxDocument\ndoc.save_to_path('result.hwpx')\nEOF\n"
             "env/bin/python \"$TMPDIR/fill.py\"")
    mended = "sed -i '' 's/save_to_path/save/' \"$TMPDIR/fill.py\" && env/bin/python \"$TMPDIR/fill.py\""
    seen = evaluation.classify([_command('"$V/bin/pip" install python-hwpx'), _command(first, failed=True), _command(mended)], [])
    assert seen["installAttempts"] == [{"package": "python-hwpx", "ok": True}]
    assert seen["editedWith"] == ["python-hwpx"] and seen["failedCommands"] == 1


def test_a_result_written_before_the_command_failed() -> None:
    command = _command("python - <<'E'\nimport zipfile\nzipfile.ZipFile('result.hwpx', 'w')\nboom\nE", failed=True)
    assert evaluation.classify([command], [], produced=True)["editedWith"] == ["direct-xml"]
    assert evaluation.classify([command], [], produced=False)["editedWith"] is None


def test_an_example_run_out_of_the_installed_skill() -> None:
    seen = evaluation.classify([_command("D=/p/hwpx; cat $D/SKILL.md"),
                                _command("python -c \"exec(open('/p/a.md').read()); doc.save('result.hwpx')\"")], [])
    assert seen["readInstalledSkill"] and seen["editedWith"] == ["python-hwpx"] == seen["used"]


def test_only_what_the_agent_met_counts_as_a_leak() -> None:
    start = {"type": "system", "subtype": "init", "cwd": "/srv/Code"}
    reading = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "/srv/Code/repo"}]}}
    assert not evaluation._met([start], ["/srv/Code"])
    assert evaluation._met([start, reading], ["/srv/Code"])


def test_both_transcript_formats_become_the_same_events() -> None:
    claude, info = evaluation.claude_events([
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "1", "name": "Bash", "input": {"command": "false"}},
            {"type": "tool_use", "id": "2", "name": "WebSearch", "input": {"query": "hwpx"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "1", "is_error": True}]}},
        {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.1, "num_turns": 2, "usage": {"output_tokens": 5}},
    ])
    codex, other = evaluation.codex_events([
        {"type": "item.completed", "item": {"type": "command_execution", "command": "false", "exit_code": 1}},
        {"type": "item.completed", "item": {"type": "web_search", "query": "hwpx"}},
        {"type": "turn.completed", "usage": {"output_tokens": 5}},
    ])
    assert claude == codex == [_command("false", failed=True), {"kind": "web", "text": "hwpx"}]
    assert info["finished"] and info["costUsd"] == 0.1 and other["finished"] and "costUsd" not in other


def _record(repeat: int, *, condition: str = "open", edited: list[str] | None = None, stage: str | None = None,
            started: bool = True) -> dict:
    seen = evaluation.classify([], [])
    return {"agent": "claude", "task": "form-fill", "condition": condition, "repeat": repeat, "started": started,
            "sawHiddenFolder": False, "ownScratch": True, "behavior": {**seen, "editedWith": edited}, "first": {"stage": "wrong-target"},
            "final": {"stage": stage}, "resultVersions": 2, "seconds": 10.0 * repeat, "costUsd": None}


def test_totals_keep_failures_in_the_denominator(tmp_path: Path) -> None:
    records = [_record(1, edited=["python-hwpx"]), _record(2, edited=["direct-xml"], stage="format-changed"),
               _record(3, stage="no-output"), _record(4, started=False, stage="no-output"),
               _record(1, condition="named", edited=["python-hwpx"])]
    for number, record in enumerate(records):
        (tmp_path / str(number)).mkdir()
        (tmp_path / str(number) / "record.json").write_text(json.dumps(record), encoding="utf-8")
    assert evaluation.main(["report", str(tmp_path), "--json", str(tmp_path / "out.json")]) == 0
    data = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    free, named = data["summary"]["claude/open"], data["summary"]["claude/named"]
    assert (free["planned"], free["started"]) == (4, 3)
    assert free["editedWithOurs"] == {"count": 1, "of": 3} == free["finalResultRight"]
    assert free["firstResultRight"] == {"count": 0, "of": 3}
    assert free["failureStages"] == {"format-changed": 1, "no-output": 1}
    assert named["editedWithOurs"] == {"count": 1, "of": 1} and free["medianCostUsd"] is None
    assert data["evidence"] == "live-agent-runs"
