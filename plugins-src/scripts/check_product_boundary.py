#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prevent Python document/workflow implementation from drifting into skills."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
from typing import Any

APPROVED_SUPPORT_SCRIPTS = frozenset(
    {
        "detect_hwpx_viewer.py",
        "fix_namespaces.py",
        "quickcheck.py",
        "task_eval_harness.py",
        "text_extract.py",
        "visual_review.py",
        "visual_review_batch.py",
        "zip_replace_all.py",
    }
)

# A host's own backend entry point, where the host only loads a Python file at a
# fixed path. It may hand a document to the installed engine; it may not edit one.
APPROVED_HOST_ADAPTERS = frozenset({("hermes-plugin", "dashboard", "plugin_api.py")})


def _is_host_adapter(parts: tuple[str, ...]) -> bool:
    """``plugins/<host>/<plugin>/<dir>/<file>`` for an approved (host, dir, file)."""

    return len(parts) == 5 and (parts[1], parts[3], parts[4]) in APPROVED_HOST_ADAPTERS


# The Claude bundle's MCP launcher: it starts the published engines and edits no document.
# Only a byte-identical copy of the template is exempt.
BUNDLE_LAUNCHER = Path("packaging") / "templates" / "hwpx_launch.py"


def _is_bundle_launcher(root: Path, path: Path) -> bool:
    template = root / BUNDLE_LAUNCHER
    return template.is_file() and path.read_bytes() == template.read_bytes()


def _vendored_engine_files(root: Path) -> set[Path]:
    """Published engine source unpacked by scripts/vendor_claude_engine.py, byte-identical to VENDOR.json.

    It is the released python-hwpx / python-hwpx-automation itself, not Python
    written for the skill, so only files whose sha256 matches the manifest are
    exempt. An edited or added file under engine/ is still a violation.
    """
    exempt: set[Path] = set()
    for manifest_path in (root / "plugins").glob("*/*/skills/*/engine/VENDOR.json"):
        engine = manifest_path.parent
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for rel, digest in manifest.get("files", {}).items():
            path = engine / rel
            if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
                exempt.add(path.resolve())
    return exempt


def _zip_writes(path: Path) -> list[int]:
    """Lines where *path* opens a ZIP archive for writing (``ZipFile(..., "w"|"a"|"x")``).

    An approved support script is a thin wrapper over python-hwpx: the package and its
    XML are python-hwpx's to write (#243, hwpx-plugins#62). A ZIP the script writes
    itself means document editing moved back into the skill.
    """

    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    lines: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name != "ZipFile":
            continue
        mode: object = "r"
        if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
            mode = node.args[1].value
        for keyword in node.keywords:
            if keyword.arg == "mode":
                mode = keyword.value.value if isinstance(keyword.value, ast.Constant) else "?"
        if not isinstance(mode, str) or mode[:1] in {"w", "a", "x", "?"}:
            lines.append(node.lineno)
    return lines


def _approved_script_paths(root: Path) -> list[Path]:
    """The approved support scripts: the source copies and every bundle's copy."""

    paths = [root / "scripts" / name for name in sorted(APPROVED_SUPPORT_SCRIPTS)]
    paths += [
        path
        for path in sorted((root / "plugins").rglob("*.py"))
        if ("scripts" in path.relative_to(root).parts and path.name in APPROVED_SUPPORT_SCRIPTS)
        or _is_host_adapter(path.relative_to(root).parts)
    ]
    return [path for path in paths if path.is_file()]


def evaluate(root: Path) -> dict[str, Any]:
    violations: list[str] = []
    files = sorted((root / "plugins").rglob("*.py"))
    vendored = _vendored_engine_files(root)
    for path in files:
        relative = path.relative_to(root).as_posix()
        parts = path.relative_to(root).parts
        if "examples" in parts or path.resolve() in vendored:
            continue
        if "scripts" in parts and path.name in APPROVED_SUPPORT_SCRIPTS:
            continue
        if _is_host_adapter(parts):
            continue
        if "scripts" in parts and path.name == BUNDLE_LAUNCHER.name and _is_bundle_launcher(root, path):
            continue
        violations.append(f"unapproved Python implementation in skill bundle: {relative}")
    approved = _approved_script_paths(root)
    for path in approved:
        for line in _zip_writes(path):
            violations.append(
                "approved support script writes a ZIP archive itself (call python-hwpx instead): "
                f"{path.relative_to(root).as_posix()}:{line}"
            )
    return {
        "ok": not violations,
        "pluginPythonFiles": len(files),
        "vendoredEngineFiles": len(vendored),
        "approvedSupportScripts": sorted(APPROVED_SUPPORT_SCRIPTS),
        "approvedScriptsCheckedForZipWrites": len(approved),
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args(argv)
    report = evaluate(args.root.resolve())
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
