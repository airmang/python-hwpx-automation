#!/usr/bin/env python3
"""Build the skill ZIP for the Gemini app (chats and tasks).

Gemini takes a ZIP with ``SKILL.md`` at its root, at most 100 files and 100 MB, no nested
archives and only some file types. Its code environment has lxml and pydantic but scripts cannot
reach the internet (support.google.com/gemini/answer/17094296 and 18977944). The engine is about
400 files, so its sources are packed as readable text into a few JSON files that
``scripts/start.py`` writes out and checks before use.

The engine and the W1-W5 procedures are the ones of the built Claude bundle. Run first::

    python3 scripts/vendor_claude_engine.py
    python3 scripts/build_hwpx_plugins.py
    python3 scripts/build_gemini_skill.py      # dist/hwpx-gemini-skill-<version>.zip
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_chatgpt_skill import write_zip  # noqa: E402

SOURCE = ROOT / "packaging" / "gemini"
CLAUDE_SKILL = ROOT / "plugins" / "claude" / "hwpx-plugin" / "skills" / "hwpx"
DIST = ROOT / "dist"
MAX_FILES = 100
MAX_BYTES = 100_000_000
PACK_BYTES = 2_000_000
ALLOWED_SUFFIXES = {".md", ".txt", ".py", ".json"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".xsd", ".xml", ".css", ".js", ".html", ".svg", ".toml"}
WORKFLOWS_HEADING = "## 작업 절차 (W1~W5)"
DOCS = {
    "engine/docs/llms.txt": "llms.txt",
    "engine/docs/stable-api.md": "stable-api.md",
    "engine/hwpx/data/contract_docs/known-traps.md": "known-traps.md",
    "engine/hwpx/data/contract_docs/mutation-semantics.md": "mutation-semantics.md",
    "engine/hwpx/data/contract_docs/recipes-traversal.md": "recipes-traversal.md",
    "engine/hwpx/data/contract_docs/support-matrix.md": "support-matrix.md",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pack_engine(engine: Path, out: Path) -> dict:
    out.mkdir(parents=True)
    packs: list[dict] = [{"text": {}, "base64": {}}]
    size, digests = 0, {}
    for path in sorted(p for p in engine.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(engine).as_posix()
        if rel == "VENDOR.json" or rel.startswith("docs/"):
            continue
        data = path.read_bytes()
        digests[rel] = sha256(data)
        if size and size + len(data) > PACK_BYTES:
            packs.append({"text": {}, "base64": {}})
            size = 0
        size += len(data)
        if path.suffix in TEXT_SUFFIXES or ".dist-info" in rel:
            packs[-1]["text"][rel] = data.decode("utf-8")
        else:
            packs[-1]["base64"][rel] = base64.b64encode(data).decode("ascii")
    names = []
    for index, pack in enumerate(packs, 1):
        names.append(f"pack-{index}.json")
        (out / names[-1]).write_text(json.dumps(pack, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    wheels = json.loads((engine / "VENDOR.json").read_text(encoding="utf-8"))["wheels"]
    manifest = {
        "versions": {w["distribution"]: w["version"] for w in wheels},
        "wheels": [{key: w[key] for key in ("distribution", "version", "url", "sha256")} for w in wheels],
        "digest": sha256(json.dumps(digests, sort_keys=True).encode()),
        "packs": names,
        "sha256": digests,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
    return manifest


def render(chat_engine: str) -> tuple[str, str]:
    """``(SKILL.md tail, workflows.md)`` from the Claude bundle's no-MCP guide."""

    head, _, workflows = chat_engine.partition(WORKFLOWS_HEADING)
    routes = head[head.index("## 3. 요청 → 경로"):]
    if not workflows:
        raise SystemExit(f"chat-engine.md has no {WORKFLOWS_HEADING!r} section")
    anchors = ("w1-", "w2-", "w3-", "w4-", "w5-", "python-hwpx-automation", "이-웹판에서")
    for anchor in anchors:
        routes = routes.replace(f"](#{anchor}", f"](references/workflows.md#{anchor}")
    workflows = "# 작업 절차 (W1~W5)" + workflows.replace("](#1-시작--대화마다-한-번)", "](../SKILL.md)")
    workflows = workflows.replace("`IN_DIR`의 첨부 파일", "작업 폴더의 첨부 파일")
    for source, name in DOCS.items():
        routes = routes.replace(f"]({source})", f"](references/{name})")
        workflows = workflows.replace(f"]({source})", f"]({name})")
    routes = routes.replace("- **엔진 파일을 고치지 않는다.** `engine/` 아래 파일은 공개 배포본 그대로여야 한다.",
                            "- **엔진 파일을 고치지 않는다.** 공개 배포본 그대로여야 한다.")
    texts = []
    for text in (routes, workflows):
        text = text.replace("/mnt/user-data/uploads/", "").replace("/mnt/user-data/outputs/", "")
        leftover = re.search(r"/mnt/|IN_DIR|OUT_DIR|\]\(engine/|chat-engine", text)
        if leftover:
            raise SystemExit(f"Claude-only text is left in the Gemini skill: {text[leftover.start() - 40:leftover.end() + 40]!r}")
        texts.append(text)
    return texts[0].rstrip() + "\n", texts[1].rstrip() + "\n"


def check(tree: Path) -> list[str]:
    files = [p for p in tree.rglob("*") if p.is_file()]
    problems = []
    if len(files) > MAX_FILES:
        problems.append(f"{len(files)} files (> {MAX_FILES})")
    if sum(p.stat().st_size for p in files) >= MAX_BYTES:
        problems.append("100 MB or more")
    problems += [f"{p.relative_to(tree)}: file type" for p in files if p.suffix not in ALLOWED_SUFFIXES]
    if not (tree / "SKILL.md").is_file():
        problems.append("SKILL.md is not at the root")
    return problems


def assemble() -> tuple[Path, str]:
    engine = CLAUDE_SKILL / "engine"
    if not (engine / "VENDOR.json").is_file():
        raise SystemExit("build the Claude bundle first: vendor_claude_engine.py, then build_hwpx_plugins.py")
    out = DIST / "hwpx-gemini-skill"
    if out.exists():
        shutil.rmtree(out)
    (out / "scripts").mkdir(parents=True)
    (out / "references").mkdir()
    manifest = pack_engine(engine, out / "engine")
    routes, workflows = render((CLAUDE_SKILL / "chat-engine.md").read_text(encoding="utf-8"))
    skill = (SOURCE / "SKILL.md").read_text(encoding="utf-8") + routes
    (out / "SKILL.md").write_text(skill, encoding="utf-8", newline="\n")
    (out / "references" / "workflows.md").write_text(workflows, encoding="utf-8", newline="\n")
    for source, name in DOCS.items():
        shutil.copyfile(CLAUDE_SKILL / source, out / "references" / name)
    shutil.copyfile(SOURCE / "start.py", out / "scripts" / "start.py")
    shutil.copyfile(ROOT / "LICENSE", out / "LICENSE.txt")
    shutil.copyfile(ROOT / "NOTICE", out / "NOTICE.txt")
    problems = check(out)
    if problems:
        raise SystemExit("Gemini would refuse this skill: " + "; ".join(problems))
    return out, manifest["versions"]["python-hwpx-automation"]


def main() -> int:
    tree, version = assemble()
    target = write_zip(tree, DIST / f"hwpx-gemini-skill-{version}.zip", top_folder=False)
    count = sum(1 for p in tree.rglob("*") if p.is_file())
    print(f"[OK] {target.relative_to(ROOT)}: {count} files, {target.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
