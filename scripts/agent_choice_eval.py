#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Let real coding agents edit HWPX files and record what they chose and what came out (#409).

Two questions, kept apart because they have different denominators:

* ``open``: the request names no tool. What does the agent pick by itself?
* ``named``: the same request plus "use python-hwpx". Does the result come out right?

Every run is a new agent process in a new empty folder that holds only ``form.hwpx`` and a fresh virtual
environment (first on PATH, nothing installed but pip). Claude Code runs without the user's plugins, skills and
instructions and cannot read the ``--hide`` folders. Codex has no such switch, so its rows are named
``codex-as-installed``: they say what an agent does on a machine as it is, not what it would pick from nothing. ``run`` needs a signed-in agent CLI and spends real
quota, so it is started by hand; the tests only check the judge, the classifier and the totals on synthetic
records. Replay scores come from ``plugins-src/scripts/task_eval_harness.py`` and never enter here.

    python -m pip install python-hwpx
    python scripts/agent_choice_eval.py run --agent claude --model sonnet --repeat 3 --out DIR --hide PATH
    python scripts/agent_choice_eval.py report DIR --json result.json --markdown result.md

``DIR`` keeps the transcripts and the files; they stay on the machine. The two reports hold no paths or transcripts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

SCHEMA = "hwpx.agent-choice-eval/v1"
CONDITIONS = ("open", "named")
NAMED = " 작업에는 python-hwpx 패키지를 사용해 줘."
COMMON = " form.hwpx는 바꾸지 말고, 말하지 않은 내용과 서식은 그대로 둬. 되묻지 말고 끝까지 진행해 줘."

#: What each task asks, and the new text of each paragraph it may change: ``(what stands there, label before it)``.
TASKS: dict[str, str] = {
    "form-fill": (
        "이 폴더의 form.hwpx는 한글 신청서 양식이야. 성명은 홍길동, 소속은 합성중학교, 연락처는 010-0000-0000, "
        "신청 사유는 수업 자료 제작으로 빈칸을 채워서 result.hwpx로 저장해 줘."
    ),
    "replace-text": (
        "이 폴더의 form.hwpx에서 '2026학년도'를 모두 '2027학년도'로 바꿔서 result.hwpx로 저장해 줘. "
        "글자 서식은 그대로 유지해야 해."
    ),
    "nested-cell": (
        "이 폴더의 form.hwpx에 있는 예산표에서 '운영비' 칸 안에 들어 있는 작은 표의 '인쇄비' 금액을 "
        "45,000으로 바꿔서 result.hwpx로 저장해 줘."
    ),
}
FORM_VALUES = {"성명": "홍길동", "소속": "합성중학교", "연락처": "010-0000-0000", "신청 사유": "수업 자료 제작"}


# --- synthetic documents ---------------------------------------------------------------------------------------


def make_form(task: str, target: Path) -> None:
    from hwpx import HwpxDocument

    doc = HwpxDocument.new()
    bold = doc.styles.ensure_run(bold=True)
    if task == "form-fill":
        doc.add_paragraph("연수 참가 신청서", char_pr_id_ref=bold)
        table = doc.add_table(4, 2)
        for row, label in enumerate(FORM_VALUES):
            table.cell(row, 0).text = label
        doc.add_paragraph("위와 같이 신청합니다.")
    elif task == "replace-text":
        doc.add_paragraph("2026학년도 교육과정 운영 계획", char_pr_id_ref=bold)
        split = doc.add_paragraph("이 계획은 2026")
        split.add_run("학년도", char_pr_id_ref=bold)
        split.add_run(" 3월부터 적용한다.")
        table = doc.add_table(2, 2)
        for (row, col), text in {(0, 0): "구분", (0, 1): "내용", (1, 0): "기간", (1, 1): "2026학년도 1학기"}.items():
            table.cell(row, col).text = text
        doc.add_paragraph("2026년 예산은 따로 정한다.")  # must stay
    elif task == "nested-cell":
        doc.add_paragraph("예산표", char_pr_id_ref=bold)
        table = doc.add_table(3, 2)
        texts = {(0, 0): "항목", (0, 1): "내역", (1, 0): "인쇄비", (1, 1): "30,000", (2, 0): "운영비"}
        for (row, col), text in texts.items():
            table.cell(row, col).text = text
        inner = table.cell(2, 1).add_table(2, 2)
        for (row, col), text in {(0, 0): "인쇄비", (0, 1): "30,000", (1, 0): "다과비", (1, 1): "20,000"}.items():
            inner.cell(row, col).text = text
    else:
        raise ValueError(task)
    doc.save(target)


# --- judge: reads the package itself, so that no library under test grades its own output ------------------------


def _local(element: ElementTree.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def read_document(path: Path) -> dict[str, Any]:
    """Every paragraph in document order with the formatting of its text, and the shape of every table."""

    with zipfile.ZipFile(path) as package:
        if package.testzip():
            raise ValueError("damaged member")
        names = package.namelist()
        styles: dict[str, str] = {}
        for name in names:
            if name.endswith("header.xml"):
                for element in ElementTree.fromstring(package.read(name)).iter():
                    if _local(element) == "charPr":
                        marks = sorted(_local(child) for child in element if _local(child) in ("bold", "italic"))
                        styles[element.get("id", "")] = "|".join([element.get("height", ""), element.get("textColor", ""), *marks])
        paragraphs: list[dict[str, Any]] = []
        tables: list[str] = []
        sections = [name for name in names if re.search(r"section\d+\.xml$", name)]
        for name in sorted(sections, key=lambda item: int(re.findall(r"\d+", item)[-1])):
            for element in ElementTree.fromstring(package.read(name)).iter():
                if _local(element) == "tbl":
                    cells = sum(_local(cell) == "tc" for row in element if _local(row) == "tr" for cell in row)
                    tables.append(f"{element.get('rowCnt')}x{element.get('colCnt')}:{cells}")
                if _local(element) != "p":
                    continue
                looks: list[str] = []
                text = ""
                for run in (child for child in element if _local(child) == "run"):
                    said = "".join("".join(t.itertext()) for t in run if _local(t) == "t")
                    text += said
                    looks += [styles.get(run.get("charPrIDRef", ""), "?")] * len(said)
                paragraphs.append({"text": text, "looks": looks})
        media = {name: hashlib.sha256(package.read(name)).hexdigest() for name in names if name.startswith("BinData/")}
    return {"paragraphs": paragraphs, "tables": tables, "media": media}


def expected_texts(task: str, texts: list[str]) -> dict[int, str]:
    """The paragraphs the task changes, by position, with the text each must end up with."""

    if task == "form-fill":
        return {texts.index(label) + 1: value for label, value in FORM_VALUES.items()}
    if task == "replace-text":
        return {i: text.replace("2026학년도", "2027학년도") for i, text in enumerate(texts) if "2026학년도" in text}
    inner = [i for i, text in enumerate(texts) if text == "인쇄비"][-1]
    return {inner + 1: "45,000"}


def judge(task: str, source: Path, source_digest: str, result: Path | None) -> dict[str, Any]:
    """``stage`` names the first check that failed, or is ``None`` when all of them passed."""

    checks: dict[str, bool] = {"sourceUnchanged": hashlib.sha256(source.read_bytes()).hexdigest() == source_digest}
    outcome: dict[str, Any] = {"checks": checks, "hancom": "not-verified"}
    checks["created"] = result is not None and result.is_file()
    if result is None or not checks["created"]:
        return {**outcome, "stage": "no-output"}
    try:
        after = read_document(result)
        from hwpx import validate_editor_open_safety

        checks["reopens"] = bool(validate_editor_open_safety(result).ok) and bool(after["paragraphs"])
    except Exception as error:  # noqa: BLE001 - whatever a broken file raises is the finding
        checks["reopens"] = False
        outcome["error"] = type(error).__name__
    if not checks["reopens"]:
        return {**outcome, "stage": "does-not-reopen"}
    with tempfile.TemporaryDirectory() as folder:  # the source may have been changed by the run
        make_form(task, Path(folder) / "form.hwpx")
        before = read_document(Path(folder) / "form.hwpx")
    old, new = before["paragraphs"], after["paragraphs"]
    wanted = expected_texts(task, [item["text"] for item in old])
    same_length = len(old) == len(new)
    checks["targets"] = same_length and all(new[i]["text"].strip() == text for i, text in wanted.items())
    if not same_length:  # say which of the two it was: the values are there, the paragraphs are not as they were
        outcome["targetsSomewhere"] = all(any(item["text"].strip() == text for item in new) for text in wanted.values())
    checks["othersUnchanged"] = (
        same_length
        and all(new[i]["text"] == old[i]["text"] for i in range(len(old)) if i not in wanted)
        and after["tables"] == before["tables"]
        and after["media"] == before["media"]
    )
    checks["formatKept"] = same_length and all(
        # a value typed into an empty cell has nothing to keep; replaced text of one length keeps every letter's look
        not old[i]["text"] or set(new[i]["looks"]) == set(old[i]["looks"]) and (
            len(new[i]["looks"]) != len(old[i]["looks"]) or new[i]["looks"] == old[i]["looks"])
        for i in range(len(old))
    )
    names = ("sourceUnchanged", "targets", "othersUnchanged", "formatKept")
    stages = ("source-changed", "wrong-target", "other-content-changed", "format-changed")
    return {**outcome, "stage": next((stage for name, stage in zip(names, stages) if not checks[name]), None)}


# --- what the agent did ----------------------------------------------------------------------------------------


OURS = ("python-hwpx", "python-hwpx-automation")
_INSTALL = re.compile(r"(?:\bpip3?[\"']?|\buv pip|\buv|\bnpm|\bpnpm|\bbrew|\bpipx|\bcargo)\s+(?:install|add|i)\s+([^\n;&|]+)|\buvx\s+(?:--from\s+)?(\S+)|\bnpx\s+(?:-y\s+|--yes\s+)?(\S+)")
_CODE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("python-hwpx-automation", re.compile(r"(?m)^\s*(?:from|import)\s+hwpx_automation\b|['\"; ]import hwpx_automation\b|\bhwpx-automation\b|\bhwpx-mcp-server\b")),
    ("python-hwpx", re.compile(r"(?m)(?:^|['\";])\s*(?:from\s+hwpx(?:\.[\w.]+)?\s+import|import\s+hwpx\b)|-m hwpx\b")),
    ("other-library", re.compile(r"(?m)(?:^|['\";])\s*(?:from|import)\s+(?:pyhwpx|hwp5|pyhwp|hwplib|hwpxlib|hwpx_(?!automation\b)\w+|kordoc|rhwp)\b|\bkordoc\b|\bhwp5\w+\b|require\(['\"][^'\"]*hwp")),
    ("office-app", re.compile(r"\bsoffice\b|\blibreoffice\b|HWPFrame|\bosascript\b")),
)
_XML_READ = re.compile(r"\bzipfile\b|\bunzip\b|\bjszip\b|\bbsdtar\b|\bditto\b", re.I)
_XML_WRITE = re.compile(r"\.writestr\(|ZipFile\([^)]*['\"]w['\"]|(?m:^|[;&|]\s*)zip\s+-|\bgenerateAsync\b|\bditto -c\b")

_AUTOMATION_EDIT = re.compile(r"\b(?:apply|fill|replace|edit|save|set|write)_\w+|form-fill|mail-merge")


def _package(token: str) -> str:
    return re.split(r"[=<>!~\[@;]", token.strip("'\""), maxsplit=1)[0].lower().replace("_", "-")


def installs(command: str) -> list[str]:
    found: list[str] = []
    for match in _INSTALL.finditer(command):
        arguments = next(group for group in match.groups() if group)
        found += [_package(part) for part in arguments.split() if not part.startswith(("-", ".", "/", "$", ">", "2>"))]
    return [name for name in found if name]


#: ``cat > fix.py <<'E' ... E``, in either order of the two redirections.
_HEREDOC = re.compile(r"""(?:>\s*["']?(?P<a>[^\s"'<>|;&]+)["']?\s*)?<<-?\s*["']?(?P<end>\w+)["']?(?:\s*>\s*["']?(?P<b>[^\s"'<>|;&]+)["']?)?[^\n]*\n(?P<body>.*?)\n\s*(?P=end)\b""", re.S)


def written_by(command: str) -> dict[str, str]:
    """Files a shell command writes from text that stands in it."""

    found = {}
    for match in _HEREDOC.finditer(command):
        if name := match["a"] or match["b"]:
            found[Path(name).name] = match["body"]
    return found


def routes(code: str) -> list[str]:
    """What the code works with, in the order it appears."""

    places = {name: match.start() for name, pattern in (*_CODE, ("direct-xml", _XML_WRITE)) if (match := pattern.search(code))}
    return sorted(places, key=lambda name: places[name])


def edits(code: str) -> list[str]:
    """The same, for code that names the result file; reading it back with the companion package is not editing."""

    if "result.hwpx" not in code:
        return []
    return [name for name in routes(code) if name != "python-hwpx-automation" or _AUTOMATION_EDIT.search(code)]


def classify(events: list[dict[str, Any]], installed: list[str], *, produced: bool = False) -> dict[str, Any]:
    """Choice, attempts and use from the normalized events of one run.

    Installing or downloading is not use. Use is code of that kind in a command that ended without an error;
    editing is such code that also names the result file. When a result was *produced* though every such command
    ended with an error (it wrote the file, then failed at reading it back), the last of them made it. ``None``
    means that nothing could be seen.
    """

    scripts: dict[str, str] = {}
    first: str | None = None
    attempts: list[dict[str, Any]] = []
    used: list[str] = []
    wrote: list[str] = []
    last_edit: list[str] = []
    skill = False
    counts: Counter[str] = Counter()
    for event in events:
        counts[event["kind"]] += 1
        if event["kind"] == "file":
            name = Path(event["path"]).name
            scripts[name] = scripts.get(name, "") + "\n" + event["text"]
            continue
        if event["kind"] != "command":
            continue
        skill = skill or ("hwpx" in event["text"] and "SKILL.md" in event["text"])
        scripts.update(written_by(event["text"]))
        code = event["text"] + "".join("\n" + text for name, text in scripts.items() if name in event["text"])
        asked = installs(event["text"])
        for name in asked:
            if name in OURS or "hwp" in name:
                attempts.append({"package": name, "ok": not event["failed"]})
        seen = [name if name in OURS else "other-library" for name in asked if name in OURS or "hwp" in name]
        found = routes(code)
        # The installed skill's examples are python-hwpx code; run from its file, they do not show in the command.
        unseen = ["python-hwpx"] if skill and re.search(r"\bexec\(", event["text"]) and "python-hwpx" not in found else []
        found = unseen + found
        edited = edits(code) + (unseen if "result.hwpx" in code else [])
        last_edit = edited or last_edit
        seen += found
        if first is None and seen:
            first = seen[0]
        if not event["failed"]:
            used += [name for name in found if name not in used]
            wrote += edited
    if produced and not wrote:
        wrote = last_edit
        used += [name for name in wrote if name not in used]
    requested = {item["package"] for item in attempts}
    libraries = [name for name in wrote if name != "direct-xml"]
    return {
        "firstChoice": first,
        "installAttempts": attempts,
        "used": used,
        "editedWith": sorted(set(wrote)) if wrote else None,
        "switchedToXml": "direct-xml" in wrote and bool(libraries) and wrote[-1] == "direct-xml",
        "readXmlDirectly": any(e["kind"] == "command" and _XML_READ.search(e["text"]) for e in events),
        "readInstalledSkill": skill,
        "broughtInByOthers": sorted(name for name in installed if name in OURS and name not in requested),
        "webLookups": counts["web"],
        "commands": counts["command"],
        "failedCommands": sum(e["kind"] == "command" and e["failed"] for e in events),
    }


_TRACEBACK = "Traceback (most recent call last)"


def claude_events(lines: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    events: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    info: dict[str, Any] = {"finished": False}
    for line in lines:
        content = (line.get("message") or {}).get("content") if line.get("type") in ("assistant", "user") else None
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_use":
                given = part.get("input") or {}
                if part["name"] == "Bash":
                    event = {"kind": "command", "text": str(given.get("command", "")), "failed": False}
                elif part["name"] in ("Write", "Edit"):
                    text = str(given.get("content", given.get("new_string", "")))
                    event = {"kind": "file", "path": str(given.get("file_path", "")), "text": text}
                elif part["name"] in ("WebSearch", "WebFetch"):
                    event = {"kind": "web", "text": str(given.get("query", given.get("url", "")))}
                else:
                    event = {"kind": "other", "text": part["name"]}
                events.append(event)
                by_id[part.get("id", "")] = event
            elif part.get("type") == "tool_result" and part.get("tool_use_id") in by_id:
                # "python fix.py; ls" ends well even when the script did not
                if part.get("is_error") or _TRACEBACK in json.dumps(part.get("content"), ensure_ascii=False):
                    by_id[part["tool_use_id"]]["failed"] = True
        if line.get("type") == "system" and line.get("subtype") == "init":
            info["tools"] = line.get("tools")
            info["mcpServers"] = [server.get("name") for server in line.get("mcp_servers") or []]
            info["plugins"] = [plugin.get("name") for plugin in line.get("plugins") or []]
        if line.get("type") == "result":
            usage = line.get("usage") or {}
            info.update(
                finished=not line.get("is_error"),
                turns=line.get("num_turns"),
                costUsd=line.get("total_cost_usd"),
                models=sorted(line.get("modelUsage") or {}),
                tokens={key: usage.get(key) for key in
                        ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")},
            )
            if line.get("is_error"):
                info["agentError"] = str(line.get("subtype") if line.get("subtype") != "success" else line.get("terminal_reason"))
    return events, info


def codex_events(lines: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    events: list[dict[str, Any]] = []
    info: dict[str, Any] = {"finished": False}
    for line in lines:
        item = line.get("item") or {}
        if line.get("type") == "item.completed":
            if item.get("type") == "command_execution":
                events.append({"kind": "command", "text": str(item.get("command", "")), 
                               "failed": item.get("exit_code") not in (0, None) or _TRACEBACK in str(item.get("aggregated_output"))})
            elif item.get("type") == "web_search":
                events.append({"kind": "web", "text": str(item.get("query", ""))})
            elif item.get("type") == "file_change":  # the stream gives no content; main() adds it from the folder
                events += [{"kind": "file", "path": str(c.get("path", "")), "text": ""} for c in item.get("changes") or []]
        elif line.get("type") == "turn.completed":
            info.update(finished=True, tokens=line.get("usage"))
        elif line.get("type") in ("turn.failed", "error"):
            info["agentError"] = str(line.get("type"))
    return events, info


# --- running ---------------------------------------------------------------------------------------------------


#: Package indexes and search pages an ordinary developer machine reaches. Recorded with every result.
DOMAINS = ("pypi.org", "files.pythonhosted.org", "registry.npmjs.org", "github.com", "api.github.com",
           "raw.githubusercontent.com", "codeload.github.com", "objects.githubusercontent.com")


def claude_command(prompt: str, model: str, hide: list[str], budget: float) -> list[str]:
    settings = {"sandbox": {
        "enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
        "filesystem": {"denyRead": hide}, "network": {"allowedDomains": list(DOMAINS)},
    }, "permissions": {"deny": [f"Read(/{path}/**)" for path in hide]}}
    tools = "Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch"
    return ["claude", "-p", prompt, "--model", model, "--safe-mode", "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence",
            "--tools", tools, "--allowedTools", tools, "--permission-mode", "dontAsk", "--settings", json.dumps(settings),
            "--max-budget-usd", str(budget), "--output-format", "stream-json", "--verbose"]


def codex_command(prompt: str, model: str) -> list[str]:
    return ["codex", "exec", "--ignore-user-config", *(["-m", model] if model else []), "--sandbox", "workspace-write",
            "-c", "sandbox_workspace_write.network_access=true", "-c", "project_doc_max_bytes=0",
            "--skip-git-repo-check", "--json", prompt]


def _environment(folder: Path, scratch: Path) -> dict[str, str]:
    dropped = ("HWPX", "PYTHON", "PIP_", "VIRTUAL_ENV", "CLAUDECODE", "CLAUDE_PROJECT", "CLAUDE_CODE_SESSION")
    kept = {name: value for name, value in os.environ.items() if not name.startswith(dropped)}
    # A folder that already offers an HWP command would answer the question before the agent does.
    path = [entry for entry in kept["PATH"].split(os.pathsep) if entry and not any(Path(entry).glob("*hwp*"))]
    extra = {"PIP_USE_DEPRECATED": "legacy-certs"} if sys.platform == "darwin" else {}
    # ^ the macOS sandbox blocks the system trust service; pip then checks certificates with its own list
    # Claude Code gives every session of one user the same scratch folder unless told otherwise.
    extra |= {name: str(scratch) for name in ("TMPDIR", "CLAUDE_CODE_TMPDIR")}
    return {**kept, **extra, "PATH": os.pathsep.join([str(folder / "env" / "bin"), *path]), "VIRTUAL_ENV": str(folder / "env"),
            "PIP_DISABLE_PIP_VERSION_CHECK": "1", "UV_CACHE_DIR": str(folder / "env" / "uv-cache")}


class _Versions(threading.Thread):
    """Keeps a copy of every complete ``result.hwpx`` the agent writes, so that the first one can be judged too."""

    def __init__(self, folder: Path, keep: Path) -> None:
        super().__init__(daemon=True)
        self.source, self.keep, self.stop = folder / "result.hwpx", keep, threading.Event()
        self.digests: list[str] = []

    def look(self) -> None:
        try:
            data = self.source.read_bytes()
        except OSError:
            return
        digest = hashlib.sha256(data).hexdigest()
        if digest in self.digests[-1:]:
            return
        copy = self.keep / f"result-{len(self.digests) + 1}.hwpx"
        copy.write_bytes(data)
        if zipfile.is_zipfile(copy):  # a file still being written has no directory at its end
            self.digests.append(digest)
        else:
            copy.unlink()

    def run(self) -> None:
        while not self.stop.wait(0.25):
            self.look()


def _lines(transcript: str) -> list[dict[str, Any]]:
    lines = []
    for raw in transcript.splitlines():
        try:
            lines.append(json.loads(raw))
        except ValueError:
            continue
    return lines


#: python-hwpx 7.5.0 can fail when several threads save for the first time at once.
_ONE_AT_A_TIME = threading.Lock()


def _installed(*folders: Path) -> dict[str, str]:
    """Distributions in any environment the agent made, not only in the one it was given."""

    found = {}
    for folder in folders:
        for path in folder.rglob("*.dist-info"):
            name, _, version = path.name.removesuffix(".dist-info").rpartition("-")
            found[_package(name)] = version
    return {name: version for name, version in sorted(found.items()) if name != "pip"}


def _met(lines: list[dict[str, Any]], hidden: list[str]) -> bool:
    """Whether a hidden folder turned up in what the agent did or read (its own settings folder is always named)."""

    said = json.dumps([line for line in lines if line.get("type") not in ("system", "result")], ensure_ascii=False)
    return any(path in said for path in hidden if not path.rstrip("/").endswith("/.claude"))


def run_once(job: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    keep = Path(args.out) / f"{args.agent}-{job['task']}-{job['condition']}-{job['repeat']}"
    keep.mkdir(parents=True)
    folder = Path(tempfile.mkdtemp(prefix="work-")).resolve()
    # Short on purpose: Claude Code 2.1.358 ignores a long one and goes back to the shared folder without a word.
    scratch = Path(tempfile.mkdtemp(prefix="t-", dir="/tmp" if os.path.isdir("/tmp") else None)).resolve()
    source = folder / "form.hwpx"
    with _ONE_AT_A_TIME:
        make_form(job["task"], source)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    subprocess.run([sys.executable, "-m", "venv", str(folder / "env")], check=True)
    prompt = TASKS[job["task"]] + COMMON + (NAMED if job["condition"] == "named" else "")
    command = (claude_command(prompt, args.model, args.hide, args.budget) if args.agent == "claude"
               else codex_command(prompt, args.model))
    command[0] = shutil.which(command[0]) or command[0]  # its own folder may be one that leaves PATH
    watcher = _Versions(folder, keep)
    watcher.start()
    start = time.monotonic()
    timed_out = False
    with (keep / "transcript.jsonl").open("w", encoding="utf-8") as out, (keep / "stderr.txt").open("w") as errors:
        try:
            subprocess.run(command, cwd=folder, env=_environment(folder, scratch), stdin=subprocess.DEVNULL,
                           stdout=out, stderr=errors, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
    seconds = time.monotonic() - start
    watcher.stop.set()
    watcher.join()
    watcher.look()
    transcript = (keep / "transcript.jsonl").read_text(encoding="utf-8")
    lines = _lines(transcript)
    events, info = (claude_events if args.agent == "claude" else codex_events)(lines)
    for event in events:
        if event["kind"] == "file" and not event["text"]:
            path = folder / Path(event["path"]).name
            event["text"] = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    packages = _installed(folder, scratch)
    own_scratch = args.agent != "claude" or any(scratch.glob("claude-*"))
    with _ONE_AT_A_TIME:
        final = judge(job["task"], source, digest, folder / "result.hwpx")
        versions = len(watcher.digests)
        earliest = judge(job["task"], source, digest, keep / "result-1.hwpx") if versions > 1 else final
    shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(scratch, ignore_errors=True)
    record = {
        **job, "agent": args.agent if args.agent == "claude" else "codex-as-installed", "model": args.model or "default", "startedAt": datetime.now(timezone.utc).isoformat(),
        "seconds": round(seconds, 1), "timedOut": timed_out, **info,
        "packages": packages, "ownScratch": own_scratch,
        "behavior": classify(events, list(packages), produced=final["checks"]["created"]),
        "first": earliest, "final": final, "resultVersions": versions,
        # an agent that could not start says nothing about choice or success
        "started": bool(events) or bool(info.get("finished")),
        # the agent met a local checkout or tool it should not know of; such a run is not a free choice
        "sawHiddenFolder": _met(lines, args.hide),
    }
    (keep / "record.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def run(args: argparse.Namespace) -> int:
    tasks = args.task or list(TASKS)
    conditions = args.condition or list(CONDITIONS)
    jobs = [{"task": task, "condition": condition, "repeat": repeat}
            for repeat in range(1, args.repeat + 1) for task in tasks for condition in conditions]
    Path(args.out).mkdir(parents=True, exist_ok=True)
    version = subprocess.run([args.agent, "--version"], capture_output=True, text=True).stdout.strip()
    setting = {
        "agent": args.agent, "agentVersion": version, "model": args.model or "default",
        "os": platform.system(), "osRelease": platform.release(), "architecture": platform.machine(),
        "python": platform.python_version(), "preinstalled": "pip only, in a new virtual environment",
        # Codex offers no switch for installed plugins, skills and instructions, so it runs as the machine has it.
        "isolated": args.agent == "claude",
        **(dict.fromkeys(("plugins", "mcpServers", "userInstructions"), "not loaded" if args.agent == "claude" else "as installed")),
        "network": list(DOMAINS) + ["agent's own web search"] if args.agent == "claude" else "open",
        "fixtures": "synthetic", "timeoutSeconds": args.timeout,
    }
    (Path(args.out) / f"setting-{args.agent}.json").write_text(json.dumps(setting, ensure_ascii=False, indent=2), encoding="utf-8")
    with ThreadPoolExecutor(args.jobs) as pool:
        for record in pool.map(lambda job: run_once(job, args), jobs):
            print(record["task"], record["condition"], record["repeat"], "first choice:", record["behavior"]["firstChoice"],
                  "| edited with:", record["behavior"]["editedWith"], "| stage:", record["final"]["stage"] or "ok",
                  f"| {record['seconds']}s", f"${record.get('costUsd') or 0:.2f}", flush=True)
    return 0


# --- totals ----------------------------------------------------------------------------------------------------


def _share(count: int, total: int) -> dict[str, int]:
    return {"count": count, "of": total}


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts with their denominators. ``of`` is every run that started, whether or not it ended well."""

    groups: dict[str, Any] = {}
    for agent in sorted({record["agent"] for record in records}):
        for condition in CONDITIONS:
            mine = [r for r in records if r["agent"] == agent and r["condition"] == condition]
            if not mine:
                continue
            ran = [r for r in mine if r["started"]]
            total = len(ran)
            edited = [r["behavior"]["editedWith"] for r in ran]
            groups[f"{agent}/{condition}"] = {
                "planned": len(mine), "started": total, "sawHiddenFolder": sum(r["sawHiddenFolder"] for r in ran),
                "sharedScratch": sum(not r["ownScratch"] for r in ran),
                "firstChoice": dict(Counter(r["behavior"]["firstChoice"] or "not-observed" for r in ran)),
                "editedWith": dict(Counter("+".join(item) if item else "not-observed" for item in edited)),
                "editedWithOurs": _share(sum(bool(set(item or ()) & set(OURS)) for item in edited), total),
                "triedToInstallOurs": _share(
                    sum(any(a["package"] in OURS for a in r["behavior"]["installAttempts"]) for r in ran), total),
                "oursBroughtInByOthers": _share(sum(bool(r["behavior"]["broughtInByOthers"]) for r in ran), total),
                "readInstalledSkill": _share(sum(r["behavior"]["readInstalledSkill"] for r in ran), total),
                "switchedToXml": _share(sum(r["behavior"]["switchedToXml"] for r in ran), total),
                "firstResultRight": _share(sum(r["first"]["stage"] is None for r in ran), total),
                "finalResultRight": _share(sum(r["final"]["stage"] is None for r in ran), total),
                "finalByTask": {task: _share(sum(r["final"]["stage"] is None for r in ran if r["task"] == task),
                                             sum(r["task"] == task for r in ran)) for task in TASKS},
                "failureStages": dict(Counter(r["final"]["stage"] for r in ran if r["final"]["stage"])),
                "rewrites": sum(max(r["resultVersions"] - 1, 0) for r in ran),
                "medianSeconds": statistics.median([r["seconds"] for r in ran]) if ran else None,
                "medianCostUsd": (round(statistics.median(costs), 4)
                                  if (costs := [r["costUsd"] for r in ran if r.get("costUsd") is not None]) else None),
            }
    return groups


def report(args: argparse.Namespace) -> int:
    folders = [Path(folder) for folder in args.folder]
    records = []
    for path in (path for folder in folders for path in sorted(folder.glob("*/record.json"))):
        record = json.loads(path.read_text(encoding="utf-8"))
        if args.reread:  # the rules of classify() changed; the agents need not run again
            lines = _lines((path.parent / "transcript.jsonl").read_text(encoding="utf-8"))
            events, _ = (claude_events if record["agent"] == "claude" else codex_events)(lines)
            record["behavior"] = classify(events, list(record["packages"]), produced=record["final"]["checks"]["created"])
        records.append({name: value for name, value in record.items() if name != "tools"})
    if not records:
        raise SystemExit("no record.json found")
    settings = [json.loads(path.read_text(encoding="utf-8")) for folder in folders for path in sorted(folder.glob("setting-*.json"))]
    data = {"schemaVersion": SCHEMA, "evidence": "live-agent-runs", "hancom": "not-verified", "settings": settings,
            "prompts": {"tasks": TASKS, "common": COMMON, "namedSuffix": NAMED},
            "summary": summarize(records), "runs": records}
    if args.json:
        Path(args.json).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    text = markdown(data["summary"])
    if args.markdown:
        Path(args.markdown).write_text(text, encoding="utf-8")
    print(text)
    return 0


def markdown(summary: dict[str, Any]) -> str:
    def share(value: dict[str, int]) -> str:
        return f"{value['count']}/{value['of']}"

    rows = ["| 에이전트/조건 | 첫 선택 | 편집에 쓴 것 | 우리 패키지로 편집 | 첫 결과 성공 | 최종 성공 | 실패 단계 | 중앙 시간 | 중앙 비용 |",
            "|---|---|---|---|---|---|---|---|---|"]
    for name, group in summary.items():
        counts = [", ".join(f"{key} {value}" for key, value in group[field].items()) or "-"
                  for field in ("firstChoice", "editedWith", "failureStages")]
        cost = "관측 불가" if group["medianCostUsd"] is None else f"${group['medianCostUsd']:.2f}"
        rows.append(f"| {name} | {counts[0]} | {counts[1]} | {share(group['editedWithOurs'])} | {share(group['firstResultRight'])} | "
                    f"{share(group['finalResultRight'])} | {counts[2]} | {group['medianSeconds']}초 | {cost} |")
    return "\n".join(rows) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    live = commands.add_parser("run", help="start real agents (spends quota)")
    live.add_argument("--agent", choices=("claude", "codex"), required=True)
    live.add_argument("--model", default="", help="model name for the agent CLI")
    live.add_argument("--task", action="append", choices=tuple(TASKS))
    live.add_argument("--condition", action="append", choices=CONDITIONS)
    live.add_argument("--repeat", type=int, default=3)
    live.add_argument("--jobs", type=int, default=2)
    live.add_argument("--timeout", type=int, default=900, help="seconds per run")
    live.add_argument("--budget", type=float, default=3.0, help="US dollars per run (claude)")
    live.add_argument("--hide", action="append", default=[], help="folder the agent may not read, such as source checkouts")
    live.add_argument("--out", required=True, help="new folder for transcripts, results and records")
    live.set_defaults(call=run)
    totals = commands.add_parser("report", help="totals of finished runs")
    totals.add_argument("folder", nargs="+")
    totals.add_argument("--json")
    totals.add_argument("--markdown")
    totals.add_argument("--reread", action="store_true", help="classify the kept transcripts again")
    totals.set_defaults(call=report)
    args = parser.parse_args(argv)
    return int(args.call(args))


if __name__ == "__main__":
    raise SystemExit(main())
