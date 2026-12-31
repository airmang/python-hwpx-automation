# SPDX-License-Identifier: Apache-2.0
"""G1 gate for the ChatGPT skill (``hwpx``): lock, source and ZIP shape."""

import hashlib
import importlib.util
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "packaging" / "chatgpt"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


build = _load("build_chatgpt_skill")
sim = _load("chatgpt_sandbox_sim")
portal = _load("check_openai_plugin_zip")


def _frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"---\n(.*?)\n---\n", text, flags=re.DOTALL)
    assert match, "SKILL.md must start with YAML frontmatter"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip().strip('"')
    return fields


def test_lock_pins_published_engines() -> None:
    lock = build.load_json(build.LOCK)
    build.check_lock(lock)
    wheels = {w["distribution"] for w in lock["wheels"]}
    assert {"python-hwpx", "python-hwpx-automation"} <= wheels
    assert all(w["filename"].endswith("-py3-none-any.whl") for w in lock["wheels"])
    assert all(re.fullmatch(r"[0-9a-f]{64}", item["sha256"]) for item in lock["wheels"] + lock["coreDocs"])


def test_lock_may_lead_the_public_stack_but_not_trail_it_or_change_major(monkeypatch: pytest.MonkeyPatch) -> None:
    lock = build.load_json(build.LOCK)
    versions = lock["versions"]
    major = int(versions["core"].split(".")[0])

    def public(core: str) -> None:
        monkeypatch.setattr(build, "public_versions", lambda: {"core": core, "automation": versions["automation"]})

    public(f"{major}.0.0")
    build.check_lock(lock)
    for core in (f"{major}.999.0", f"{major - 1}.0.0"):
        public(core)
        with pytest.raises(SystemExit, match="outside the public stack's line"):
            build.check_lock(lock)


def test_refresh_pins_the_newest_published_engines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The lock follows PyPI, whatever state the release train's identity is in."""

    def fetch(url: str) -> bytes:
        if not url.startswith("https://pypi.org/"):
            assert "/v7.9.1/" in url
            return b"doc"
        name = url.split("/")[4]
        assert url == f"https://pypi.org/pypi/{name}/json"  # latest, not a version from the identity
        version = {"python-hwpx": "7.9.1", "python-hwpx-automation": "8.8.2"}[name]
        filename = f"{name.replace('-', '_')}-{version}-py3-none-any.whl"
        wheel = {"packagetype": "bdist_wheel", "filename": filename, "url": f"https://x/{filename}", "digests": {"sha256": "0" * 64}}
        return json.dumps({"info": {"version": version}, "urls": [wheel]}).encode()

    monkeypatch.setattr(build, "ROOT", tmp_path)
    monkeypatch.setattr(build, "LOCK", tmp_path / "lock.json")
    monkeypatch.setattr(build, "fetch", fetch)
    lock = build.refresh_lock()
    assert lock["versions"] == {"core": "7.9.1", "automation": "8.8.2"}
    build.check_lock(lock)


def test_skill_frontmatter_follows_agent_skills_limits() -> None:
    fields = _frontmatter((SOURCE / "skill" / "SKILL.md").read_text(encoding="utf-8"))
    assert fields["name"] == build.load_json(build.SOURCES)["skillName"] == "hwpx"
    assert re.fullmatch(r"[a-z0-9-]{1,64}", fields["name"])
    rendered = build.render_template(fields["description"], build.load_json(build.LOCK))
    assert 0 < len(rendered) <= 1024


def test_only_known_build_tokens_are_used() -> None:
    known = {"{{WEB_VERSION}}", "{{CORE_VERSION}}", "{{AUTOMATION_VERSION}}", "{{CORE_WHEEL}}", "{{AUTOMATION_WHEEL}}"}
    for path in SOURCE.rglob("*"):
        if path.is_file() and path.suffix in build.TEMPLATE_SUFFIXES:
            used = set(build.BUILD_TOKEN.findall(path.read_text(encoding="utf-8")))
            assert used <= known, f"{path}: {used - known}"


def test_code_blocks_use_only_the_public_engine_surface() -> None:
    skill_md = (SOURCE / "skill" / "SKILL.md").read_text(encoding="utf-8")
    workflows = sim.workflow_blocks((SOURCE / "skill" / "references" / "web-workflows.md").read_text(encoding="utf-8"))
    assert sorted(workflows) == ["W1", "W2", "W3", "W4", "W5"]
    problems = sim.check_imports("prelude", sim.python_blocks(skill_md)[0])
    for block, code in workflows.items():
        problems += sim.check_imports(block, code)
        sim.inject_overrides(code, {})  # every block exposes a P parameter mapping
    assert problems == []


def test_every_workflow_block_has_simulation_cases() -> None:
    workflows = sim.workflow_blocks((SOURCE / "skill" / "references" / "web-workflows.md").read_text(encoding="utf-8"))
    covered = {case[1] for case in sim.CASES}
    assert covered == set(workflows)
    refusals = {case[1] for case in sim.CASES if case[4] == "refuse"}
    assert {"W2", "W3", "W4", "W5"} <= refusals


def _fake_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """Swap network fetches for deterministic local bytes with matching digests."""
    lock = json.loads(json.dumps(build.load_json(build.LOCK)))
    payloads = {}
    for item in lock["wheels"] + lock["coreDocs"]:
        if item in lock["wheels"]:
            data = _real_wheel_bytes(item["distribution"], "MIT")
        else:
            data = f"stand-in for {item['url']}".encode()
        item["sha256"] = hashlib.sha256(data).hexdigest()
        payloads[item["url"]] = data
    monkeypatch.setattr(build, "fetch", lambda url: payloads[url])
    monkeypatch.setattr(build, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(build, "DIST", tmp_path / "dist")
    return lock


def test_zip_has_one_top_folder_and_is_deterministic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = _fake_lock(tmp_path, monkeypatch)
    first, first_plugin = build.build(lock)
    digests = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (first, first_plugin)]
    second, second_plugin = build.build(lock)
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in (second, second_plugin)] == digests
    assert first.name == f"python-hwpx-skill-{build.web_version()}.zip"

    with zipfile.ZipFile(first) as archive:
        names = archive.namelist()
        assert {name.split("/")[0] for name in names} == {"hwpx"}
        for required in (
            "hwpx/SKILL.md",
            "hwpx/skill-manifest.json",
            "hwpx/THIRD_PARTY_NOTICES.md",
            "hwpx/agents/openai.yaml",
            "hwpx/scripts/bootstrap.py",
            "hwpx/wheels/SHA256SUMS",
            "hwpx/references/web-workflows.md",
            "hwpx/references/automation-python-api.md",
            "hwpx/references/core/llms.txt",
        ):
            assert required in names
        skill_md = archive.read("hwpx/SKILL.md").decode("utf-8")
        assert not build.BUILD_TOKEN.search(skill_md)
        manifest = json.loads(archive.read("hwpx/skill-manifest.json"))
        assert manifest["version"] == build.web_version()
        assert manifest["core"] == lock["versions"]["core"]
        assert manifest["automation"] == lock["versions"]["automation"]
        sums = archive.read("hwpx/wheels/SHA256SUMS").decode()
        assert all(w["sha256"] in sums for w in lock["wheels"])
        skill_files = {n.split("/", 1)[1]: archive.read(n) for n in names if not n.endswith("/")}

    with zipfile.ZipFile(first_plugin) as archive:
        plugin_names = archive.namelist()
        assert "plugin.json" in plugin_names  # portal expects the manifest at the archive root
        plugin_skill = {n.split("/", 2)[2]: archive.read(n) for n in plugin_names if n.startswith("skills/hwpx/") and not n.endswith("/")}
        assert plugin_skill == skill_files
        assert json.loads(archive.read("plugin.json"))["version"] == build.web_version()


def _real_wheel_bytes(name: str, license_expr: str) -> bytes:
    import io

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(f"{name}.dist-info/METADATA", f"Name: {name}\nLicense-Expression: {license_expr}\nProject-URL: Source, https://example.org/{name}\n")
    return buffer.getvalue()


def test_plugin_zip_passes_portal_preflight(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = _fake_lock(tmp_path, monkeypatch)
    _, plugin_zip = build.build(lock)
    assert portal.check(str(plugin_zip)) == []


def test_portal_preflight_rejects_mcp_config_and_long_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = _fake_lock(tmp_path, monkeypatch)
    _, plugin_zip = build.build(lock)
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(plugin_zip) as src, zipfile.ZipFile(bad, "w") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "plugin.json":
                manifest = json.loads(data)
                manifest["extensions"]["com.openai"]["interface"]["displayName"] = "x" * 31
                data = json.dumps(manifest).encode()
            dst.writestr(info, data)
        dst.writestr(".mcp.json", "{}")
    problems = portal.check(str(bad))
    assert any(".mcp.json" in p for p in problems)
    assert any("displayName" in p for p in problems)


def test_build_refuses_a_tampered_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = _fake_lock(tmp_path, monkeypatch)
    lock["wheels"][0]["sha256"] = "0" * 64
    with pytest.raises(SystemExit, match="sha256 mismatch"):
        build.assemble(lock)


def test_build_skips_hidden_files_and_bytecode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "source"
    import shutil

    shutil.copytree(build.SOURCE, source)
    (source / "skill" / ".DS_Store").write_bytes(b"x")
    (source / "skill" / "scripts" / "__pycache__").mkdir()
    (source / "skill" / "scripts" / "__pycache__" / "bootstrap.cpython-312.pyc").write_bytes(b"x")
    monkeypatch.setattr(build, "SOURCE", source)
    lock = _fake_lock(tmp_path, monkeypatch)
    skill_zip, plugin_zip = build.build(lock)
    for archive_path in (skill_zip, plugin_zip):
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
        assert not [n for n in names if "/." in n or n.startswith(".") or "__pycache__" in n]
        assert any(n.endswith("LICENSE") for n in names)


def test_portal_preflight_requires_portal_product_spelling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = _fake_lock(tmp_path, monkeypatch)
    _, plugin_zip = build.build(lock)
    with zipfile.ZipFile(plugin_zip) as archive:
        yaml_text = archive.read("skills/hwpx/agents/openai.yaml").decode()
    assert "- CHAT\n" in yaml_text
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(plugin_zip) as src, zipfile.ZipFile(bad, "w") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "skills/hwpx/agents/openai.yaml":
                data = data.replace(b"- CHAT\n", b"- CHATGPT\n")
            dst.writestr(info, data)
    assert any("CHAT and/or CODEX" in p for p in portal.check(str(bad)))


def test_portal_preflight_wants_english_base_listing_and_no_skills_field(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = _fake_lock(tmp_path, monkeypatch)
    _, plugin_zip = build.build(lock)
    with zipfile.ZipFile(plugin_zip) as archive:
        manifest = json.loads(archive.read("plugin.json"))
    assert "skills" not in manifest  # portable packages discover skills/ automatically
    publication = manifest["extensions"]["com.openai"]["publication"]
    assert publication["translations"]["ko-KR"]["subtitle"]

    bad = tmp_path / "korean-base.zip"
    with zipfile.ZipFile(plugin_zip) as src, zipfile.ZipFile(bad, "w") as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == "plugin.json":
                broken = json.loads(data)
                broken["skills"] = "./skills/"
                broken["extensions"]["com.openai"]["interface"]["shortDescription"] = "한/글 문서 편집"
                data = json.dumps(broken, ensure_ascii=False).encode()
            dst.writestr(info, data)
    problems = portal.check(str(bad))
    assert any("must be English" in p for p in problems)
    assert any("must not declare skills" in p for p in problems)


def _directory_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    lock = _fake_lock(tmp_path, monkeypatch)
    build.build(lock)
    plugin = build.DIST / f"{build.load_json(build.SOURCES)['pluginName']}-plugin"
    return build.assemble_directory_plugin(plugin, lock, "https://example.org/mcp") / "skills" / "hwpx"


def _bootstrap(skill: Path):
    spec = importlib.util.spec_from_file_location("chatgpt_bootstrap", skill / "scripts" / "bootstrap.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_directory_edition_ships_engine_source_instead_of_wheels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The portal's skill scan ended in "Activity task failed" on the edition that carried wheels."""
    skill = _directory_skill(tmp_path, monkeypatch)
    names = {p.relative_to(skill).as_posix() for p in skill.rglob("*") if p.is_file()}
    assert not [n for n in names if n.startswith(("wheels/", "agents/")) or n.endswith(".whl")]
    assert "PyPI" not in (skill / "SKILL.md").read_text(encoding="utf-8")
    assert "`engine/`" in (skill / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")


def test_engine_keeps_only_files_the_public_api_can_reach(tmp_path: Path) -> None:
    files = {
        "hwpx/__init__.py": "_LAZY = {'Doc': 'hwpx.doc'}\n",
        "hwpx/doc.py": "def f():\n    from . import late\n",
        "hwpx/late.py": "",
        "hwpx/cli.py": "import hwpx\n",
        "hwpx/data/Skeleton.hwpx": "x",
        "hwpx/data/guide.md": "x",
        "hwpx/render.ps1": "x",
        "python_hwpx-1.dist-info/METADATA": "x",
        "python_hwpx-1.dist-info/RECORD": "x",
    }
    (tmp_path / "wheels").mkdir()
    with zipfile.ZipFile(tmp_path / "wheels" / "python_hwpx-1-py3-none-any.whl", "w") as wheel:
        for name, body in files.items():
            wheel.writestr(name, body)
    assert build.unpack_engine(tmp_path) == 4
    engine = tmp_path / "engine"
    assert {p.relative_to(engine).as_posix() for p in engine.rglob("*") if p.is_file()} == {
        "hwpx/__init__.py", "hwpx/doc.py", "hwpx/late.py", "hwpx/data/Skeleton.hwpx", "python_hwpx-1.dist-info/METADATA",
    }


@pytest.mark.parametrize("has_libraries", [True, False])
def test_bootstrap_runs_the_bundled_engine_or_names_the_app_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], has_libraries: bool
) -> None:
    """The desktop app has no network, and the user's own Python may lack lxml; the app's Python has it."""
    skill = _directory_skill(tmp_path, monkeypatch)
    (skill / "engine").mkdir(exist_ok=True)
    bootstrap = _bootstrap(skill)
    app = tmp_path / "runtimes" / "primary" / "dependencies" / "python" / "bin" / "python3"
    app.parent.mkdir(parents=True)
    app.touch()
    monkeypatch.setattr(bootstrap, "APP_RUNTIMES", tmp_path / "runtimes")
    monkeypatch.setattr(bootstrap, "pip_install", lambda arguments: pytest.fail("pip must not run"))
    expected = {module: version for _, module, version in bootstrap.PACKAGES.values()}

    def importable_version(module: str, path: str | None = None, python: str = sys.executable) -> str | None:
        return expected[module] if path and (has_libraries or python == str(app)) else None

    monkeypatch.setattr(bootstrap, "importable_version", importable_version)
    assert bootstrap.main() == (0 if has_libraries else 1)
    status = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert status["ok"] is has_libraries
    assert status.get("usePython") == (None if has_libraries else str(app))
    assert status.get("path") == (str(skill / "engine") if has_libraries else None)


def test_bootstrap_uses_a_private_folder_when_pip_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The skills-only edition still installs its wheels; Homebrew and Debian Python refuse that (PEP 668)."""
    lock = _fake_lock(tmp_path, monkeypatch)
    build.build(lock)
    bootstrap = _bootstrap(build.DIST / "hwpx")
    commands: list[list[str]] = []

    def pip_install(arguments: list[str]) -> tuple[int, str]:
        commands.append(arguments)
        return (0, "") if "--target" in arguments else (1, "error: externally-managed-environment")

    expected = {module: version for _, module, version in bootstrap.PACKAGES.values()}
    monkeypatch.setattr(bootstrap, "pip_install", pip_install)
    monkeypatch.setattr(bootstrap, "importable_version", lambda module, path=None: expected[module] if path else None)
    assert bootstrap.main() == 0
    status = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert status["core"]["mode"] == "offline-private" and status["path"]
    assert all("--no-index" in c and "--break-system-packages" not in c for c in commands)
