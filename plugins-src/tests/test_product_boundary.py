# SPDX-License-Identifier: Apache-2.0
"""Positive and negative fixtures for the skill responsibility gate."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_product_boundary.py"
SPEC = importlib.util.spec_from_file_location("check_skill_product_boundary", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
boundary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(boundary)


def test_real_bundles_contain_only_approved_python_roles() -> None:
    report = boundary.evaluate(ROOT)
    assert report["ok"], report["violations"]
    assert "detect_hwpx_viewer.py" in report["approvedSupportScripts"]
    assert "visual_review_batch.py" in report["approvedSupportScripts"]


def test_new_skill_runtime_implementation_fails_closed(tmp_path) -> None:
    module = (
        tmp_path
        / "plugins"
        / "codex"
        / "hwpx-plugin"
        / "skills"
        / "hwpx"
        / "house_style.py"
    )
    module.parent.mkdir(parents=True)
    module.write_text("def compose(): return None\n", encoding="utf-8")

    report = boundary.evaluate(tmp_path)

    assert not report["ok"]
    assert any("unapproved Python implementation" in item for item in report["violations"])


def test_host_adapter_is_exempt_only_at_its_own_path(tmp_path) -> None:
    dashboard = tmp_path / "plugins" / "hermes-plugin" / "hwpx-plugin" / "dashboard"
    dashboard.mkdir(parents=True)
    (dashboard / "plugin_api.py").write_text("router = None\n", encoding="utf-8")
    assert boundary.evaluate(tmp_path)["ok"]

    (dashboard / "helpers.py").write_text("", encoding="utf-8")
    elsewhere = tmp_path / "plugins" / "codex" / "hwpx-plugin" / "dashboard"
    elsewhere.mkdir(parents=True)
    (elsewhere / "plugin_api.py").write_text("", encoding="utf-8")
    report = boundary.evaluate(tmp_path)
    assert len(report["violations"]) == 2

    (dashboard / "helpers.py").unlink()
    (elsewhere / "plugin_api.py").unlink()
    (dashboard / "plugin_api.py").write_text(
        "import zipfile\nzipfile.ZipFile('x.hwpx', 'w')\n", encoding="utf-8"
    )
    report = boundary.evaluate(tmp_path)
    assert any("writes a ZIP archive itself" in item for item in report["violations"])


def test_only_unmodified_vendored_engine_source_is_exempt(tmp_path) -> None:
    import hashlib
    import json

    engine = tmp_path / "plugins" / "claude" / "hwpx-plugin" / "skills" / "hwpx" / "engine"
    (engine / "hwpx").mkdir(parents=True)
    published = engine / "hwpx" / "__init__.py"
    published.write_text("__version__ = '0'\n", encoding="utf-8")
    manifest = {"files": {"hwpx/__init__.py": hashlib.sha256(published.read_bytes()).hexdigest()}}
    (engine / "VENDOR.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert boundary.evaluate(tmp_path)["ok"]

    published.write_text("__version__ = '0'\ndef compose(): return None\n", encoding="utf-8")
    (engine / "hwpx" / "house_style.py").write_text("", encoding="utf-8")
    report = boundary.evaluate(tmp_path)
    assert not report["ok"]
    assert len(report["violations"]) == 2


def test_approved_support_scripts_write_no_zip_themselves() -> None:
    # #243 / hwpx-plugins#62: zip_replace_all.py and fix_namespaces.py are thin wrappers
    # over python-hwpx; no approved script opens a ZIP for writing.
    report = boundary.evaluate(ROOT)
    assert report["approvedScriptsCheckedForZipWrites"] >= len(report["approvedSupportScripts"])
    assert not [item for item in report["violations"] if "writes a ZIP" in item]


SCRIPT_THAT_WRITES_A_ZIP = """import zipfile
def rewrite(path):
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('mimetype', 'x')
def read(path):
    return zipfile.ZipFile(path).namelist()
"""


def test_a_zip_write_in_an_approved_script_fails_closed(tmp_path) -> None:
    for folder in (tmp_path / "scripts", tmp_path / "plugins" / "claude" / "hwpx-plugin" / "skills" / "hwpx" / "scripts"):
        folder.mkdir(parents=True)
        (folder / "zip_replace_all.py").write_text(
            SCRIPT_THAT_WRITES_A_ZIP,
            encoding="utf-8",
        )

    report = boundary.evaluate(tmp_path)

    assert not report["ok"]
    zip_writes = [item for item in report["violations"] if "writes a ZIP" in item]
    assert len(zip_writes) == 2  # the source copy and the bundle copy; the read is fine
    assert all(item.endswith(":3") for item in zip_writes)
