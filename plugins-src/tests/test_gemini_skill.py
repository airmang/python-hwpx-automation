"""The Gemini app skill: inside Gemini's upload limits, engine intact, no other host's paths."""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_SKILL = ROOT / "plugins" / "claude" / "hwpx-plugin" / "skills" / "hwpx"


@pytest.fixture(scope="module")
def builder():
    spec = importlib.util.spec_from_file_location("build_gemini_skill", ROOT / "scripts" / "build_gemini_skill.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tree(builder, tmp_path_factory):
    if not (CLAUDE_SKILL / "engine" / "VENDOR.json").is_file():
        pytest.skip("the engine is not vendored; run scripts/vendor_claude_engine.py")
    builder.DIST = tmp_path_factory.mktemp("dist")
    return builder.assemble()[0]


def test_skill_fits_the_upload_limits(builder, tree) -> None:
    assert builder.check(tree) == []
    frontmatter = (tree / "SKILL.md").read_text(encoding="utf-8").split("---\n")[1]
    name = re.search(r"^name: (.+)$", frontmatter, re.M)[1]
    description = re.search(r'^description: "(.+)"$', frontmatter, re.M)[1]
    assert re.fullmatch(r"[a-z0-9-]{1,64}", name) and len(description) <= 1024
    (tree / "engine.zip").write_bytes(b"")
    try:
        assert builder.check(tree) == ["engine.zip: file type"]
    finally:
        (tree / "engine.zip").unlink()


def test_packed_engine_is_the_vendored_engine_byte_for_byte(tree) -> None:
    manifest = json.loads((tree / "engine" / "manifest.json").read_text(encoding="utf-8"))
    seen = {}
    for name in manifest["packs"]:
        pack = json.loads((tree / "engine" / name).read_text(encoding="utf-8"))
        assert not [path for path in pack["base64"] if path.endswith(".py")]  # code stays readable
        seen.update({path: text.encode("utf-8") for path, text in pack["text"].items()})
        seen.update({path: base64.b64decode(data) for path, data in pack["base64"].items()})
    assert set(seen) == set(manifest["sha256"])
    for path, data in seen.items():
        assert data == (CLAUDE_SKILL / "engine" / path).read_bytes(), path
        assert hashlib.sha256(data).hexdigest() == manifest["sha256"][path]


def test_every_link_resolves(tree) -> None:
    for page in (tree / "SKILL.md", tree / "references" / "workflows.md"):
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", page.read_text(encoding="utf-8")):
            if not target.startswith("https://"):
                assert (page.parent / target).is_file(), f"{page.name}: {target}"


def test_start_refuses_a_changed_engine_file(tree, tmp_path) -> None:
    import shutil

    copy = tmp_path / "skill"
    shutil.copytree(tree, copy)
    pack = copy / "engine" / "pack-1.json"
    data = json.loads(pack.read_text(encoding="utf-8"))
    path = next(iter(data["text"]))
    data["text"][path] += "\n# changed\n"
    pack.write_text(json.dumps(data), encoding="utf-8")
    temp = tmp_path / "tmp"
    temp.mkdir()
    proc = subprocess.run(
        [sys.executable, str(copy / "scripts" / "start.py")],
        capture_output=True, text=True, encoding="utf-8",
        env={"TMPDIR": str(temp), "PATH": "", "PYTHONUTF8": "1"},
    )
    assert proc.returncode != 0 and path in proc.stderr and "Traceback" not in proc.stderr
    assert list(temp.iterdir()) == []
