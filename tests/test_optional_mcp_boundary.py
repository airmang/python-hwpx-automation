from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "src" / "hwpx_automation" / "public-modules.json"


def _digest(modules: list[str]) -> str:
    return hashlib.sha256(
        ("\n".join(sorted(modules)) + "\n").encode()
    ).hexdigest()


def _source_modules() -> list[str]:
    package = ROOT / "src" / "hwpx_automation"
    modules: list[str] = []
    for path in package.rglob("*.py"):
        relative = path.relative_to(ROOT / "src").with_suffix("")
        parts = relative.parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        modules.append(".".join(parts))
    return sorted(modules)


def test_public_module_manifest_freezes_the_complete_shipped_source_surface() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    base_modules = manifest["basePublicModules"]
    adapter_modules = [
        item["module"] for item in manifest["mcpAdapterModules"]
    ]
    # Framework adapters (8.0, moved from python-hwpx) subclass a framework's
    # base class, so they import only with that framework's extra installed.
    framework_rows = manifest["frameworkAdapterModules"]
    framework_modules = [item["module"] for item in framework_rows]
    all_modules = sorted((*base_modules, *adapter_modules, *framework_modules))

    assert base_modules == sorted(set(base_modules))
    assert adapter_modules == sorted(set(adapter_modules))
    assert framework_modules == sorted(set(framework_modules))
    assert set(base_modules).isdisjoint(adapter_modules)
    assert set(base_modules).isdisjoint(framework_modules)
    assert set(adapter_modules).isdisjoint(framework_modules)
    # 185 -> 208: python-hwpx 7.0 moved Markdown, ingest, forms, mail merge,
    # preview and format rules here (8.0). 209: save_dates (the save's dates, 24차).
    # 210: Chrome capture for preview pages whose approximate flow exceeds the paper.
    # 211: masking (whether a call is served masked; the one way a text is cut for output).
    # 212: tool_paths (which arguments name a path; the dispatch checks them first).
    # 214: explicit report design choices and the native report renderer.
    # 215: the preview's metrics font (Hancom's advances for spaces and form symbols).
    # 217: the tool bindings and the quality/render handlers import without the
    # MCP SDK (a browser runtime lists and runs the tools); render_preview still
    # needs it for the content blocks it returns.
    # 218: page_fit (the page-fit check over the layout estimate, #339).
    # 219: template (the form template engine, stage 1, #342).
    # 220: office.school_terms (school words the general defaults add, gathered in one place).
    # 221: number_check (read-only check of stated totals and ratios, #362).
    # 222: image_metadata (location tags left in embedded pictures, #363).
    # 223: wording_check (locked phrases and mixed terms, #369).
    # 224: print_check (print legibility and picture quality, #368).
    # 225: page_fit_candidates (page-fit candidates for a new document, #367).
    # 230: compact local document workflows without any optional SDK.
    # 231: style_check (wording worth another look in a finished document).
    # 232: citation_check (citations against the list of references).
    # 233: image_location_removal (a copy without the pictures' location tags).
    # 234: line_tidy (line ends of a newly made document).
    # 239: basic_documents (six ready kinds of document: entry, content with samples, three looks).
    assert manifest["basePublicModuleCount"] == len(base_modules) == 239
    assert manifest["mcpAdapterModuleCount"] == len(adapter_modules) == 4
    assert manifest["frameworkAdapterModuleCount"] == len(framework_modules) == 2
    assert manifest["moduleCount"] == len(all_modules) == 245
    assert manifest["basePublicModuleSha256"] == _digest(base_modules)
    assert manifest["mcpAdapterModuleSha256"] == _digest(adapter_modules)
    assert manifest["frameworkAdapterModuleSha256"] == _digest(framework_modules)
    assert manifest["moduleSha256"] == _digest(all_modules)
    assert all_modules == _source_modules()
    assert adapter_modules == [
        "hwpx_automation.fastmcp_adapter",
        "hwpx_automation.minimal_profile",
        "hwpx_automation.runtime",
        "hwpx_automation.server",
    ]
    assert [(item["module"], item["extra"]) for item in framework_rows] == [
        ("hwpx_automation.integrations.langchain", "langchain"),
        ("hwpx_automation.integrations.llama_index", "llamaindex"),
    ]


def test_base_automation_import_graph_does_not_load_mcp() -> None:
    script = r"""
import hashlib
import importlib
import importlib.abc
import json
import sys
from importlib.resources import files

class BlockMcp(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "mcp" or fullname.startswith("mcp."):
            raise ModuleNotFoundError("mcp intentionally blocked", name=fullname)
        return None

sys.meta_path.insert(0, BlockMcp())
manifest = json.loads(
    files("hwpx_automation").joinpath("public-modules.json").read_text(
        encoding="utf-8"
    )
)
modules = manifest["basePublicModules"]
digest = hashlib.sha256(
    ("\n".join(sorted(modules)) + "\n").encode()
).hexdigest()
assert len(modules) == manifest["basePublicModuleCount"] == 239
assert digest == manifest["basePublicModuleSha256"]
for module in modules:
    importlib.import_module(module)
loaded = sorted(
    name for name in sys.modules if name == "mcp" or name.startswith("mcp.")
)
assert not loaded, loaded
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "src"), env.get("PYTHONPATH", "")]
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_optional_mcp_console_fails_with_install_hint_when_sdk_is_blocked() -> None:
    script = r"""
import importlib.abc
import sys

class BlockMcp(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "mcp" or fullname.startswith("mcp."):
            raise ModuleNotFoundError("mcp intentionally blocked", name=fullname)
        return None

sys.meta_path.insert(0, BlockMcp())
from hwpx_automation.mcp_cli import main
main(["--help"])
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "src"), env.get("PYTHONPATH", "")]
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 2
    assert "python-hwpx-automation[mcp]" in completed.stderr
    assert "Traceback" not in completed.stderr
