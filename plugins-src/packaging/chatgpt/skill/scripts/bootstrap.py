#!/usr/bin/env python3
"""Install the bundled python-hwpx stack into this chat's Python environment.

Run once per conversation from the Python tool, with the kernel's own interpreter::

    subprocess.run([sys.executable, "<skill>/scripts/bootstrap.py"], ...)

The package index is never contacted.  Where ``wheels/`` ships with the skill, those
files are installed (``--no-index``); an interpreter that refuses pip (PEP 668: Homebrew
and Debian Python) gets them in a new private folder instead.  The directory edition
ships ``engine/``, the unpacked releases, and installs nothing: the status names that
folder in ``path``.  Put ``path`` first on ``sys.path``.

python-hwpx needs only lxml; the automation layer also needs pydantic 2.11 or later.
If this interpreter lacks them but the document Python that the ChatGPT desktop app
provides has them, the status names it in ``usePython``: run everything there.  If only
pydantic is missing, the core still works and the status says so.  The last line of
output is always one JSON status record.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
WHEELS = SKILL / "wheels"
ENGINE = SKILL / "engine"
MANIFEST = json.loads((SKILL / "skill-manifest.json").read_text(encoding="utf-8"))
PACKAGES = {
    "core": ("python-hwpx", "hwpx", MANIFEST["core"]),
    "automation": ("python-hwpx-automation", "hwpx_automation", MANIFEST["automation"]),
}
PREINSTALLED = ("lxml", "pydantic", "pydantic-core", "typing_extensions")
# The engines import their dependencies lazily, so a bare import does not prove they can run.
NEEDS = {
    "hwpx": "import lxml.etree",
    "hwpx_automation": "import lxml.etree, pydantic; assert (2, 11) <= tuple(map(int, pydantic.VERSION.split('.')[:2])) < (3,)",
}
# Where the ChatGPT desktop app keeps the Python it provides for document work.
APP_RUNTIMES = Path.home() / ".cache" / "codex-runtimes"
APP_PYTHONS = ("*/dependencies/python/bin/python3", "*/dependencies/python/python.exe")
PIP_TIMEOUT = 180


def importable_version(module: str, path: str | None = None, python: str = sys.executable) -> str | None:
    """Version importable from a fresh interpreter (user site and ``path`` included), or None."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [path, os.environ.get("PYTHONPATH")]))}
    code = f"{NEEDS[module]}; import {module}; print({module}.__version__)"
    try:
        proc = subprocess.run([python, "-c", code], capture_output=True, text=True, timeout=60, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout.strip().splitlines()[-1] if proc.returncode == 0 and proc.stdout.strip() else None


def app_python() -> str | None:
    """The desktop app's own Python, if it can run both shipped engines."""
    for pattern in APP_PYTHONS:
        for python in sorted(APP_RUNTIMES.glob(pattern)):
            if all(importable_version(m, str(ENGINE), str(python)) == v for _, m, v in PACKAGES.values()):
                return str(python)
    return None


def verify_wheels() -> list[str]:
    bad = []
    if not WHEELS.is_dir():
        return bad
    for wheel in MANIFEST["wheels"]:
        path = WHEELS / wheel["filename"]
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != wheel["sha256"]:
            bad.append(wheel["filename"])
    return bad


def pip_install(arguments: list[str]) -> tuple[int | None, str]:
    command = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *arguments]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=PIP_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, f"pip timed out after {PIP_TIMEOUT}s"
    return proc.returncode, (proc.stdout + proc.stderr)[-500:]


def install(key: str, private: Path) -> dict:
    """Try system, --user site, then a private folder; stop at the first that imports the expected version."""
    distribution, module, expected = PACKAGES[key]
    if importable_version(module) == expected:
        return {"ok": True, "mode": "already-installed"}
    if ENGINE.is_dir():
        if importable_version(module, str(ENGINE)) == expected:
            return {"ok": True, "mode": "bundled", "path": str(ENGINE)}
        return {"ok": False, "attempts": [{"mode": "bundled", "importable": None}]}
    source = ["--no-index", "--find-links", str(WHEELS), f"{distribution}=={expected}"]
    attempts = []
    for mode, extra in (("offline", []), ("offline-user", ["--user"]), ("offline-private", ["--target", str(private)])):
        path = str(private) if mode == "offline-private" else None
        returncode, log = pip_install([*extra, *source])
        found = importable_version(module, path)
        attempts.append({"mode": mode, "returncode": returncode, "importable": found})
        if found == expected:
            return {"ok": True, "mode": mode, **({"path": path} if path else {})}
        attempts[-1]["log"] = log
    return {"ok": False, "attempts": attempts}


def main() -> int:
    status: dict = {
        "ok": False,
        "skill": MANIFEST["skill"],
        "skillVersion": MANIFEST["version"],
        "python": sys.version.split()[0],
        "expected": {key: spec[2] for key, spec in PACKAGES.items()},
    }
    preinstalled = {}
    for name in PREINSTALLED:
        try:
            preinstalled[name] = version(name)
        except PackageNotFoundError:
            preinstalled[name] = None
    status["preinstalled"] = preinstalled

    bad = verify_wheels()
    if bad:
        status["error"] = f"bundled wheel checksum mismatch: {bad}"
        print(json.dumps(status, ensure_ascii=False))
        return 1

    private = Path(tempfile.mkdtemp(prefix="hwpx-engine-"))
    core = install("core", private)
    automation = install("automation", private) if core["ok"] else {"ok": False}
    status["core"] = core
    if ENGINE.is_dir() and not automation["ok"]:
        python = app_python()
        if python and Path(python) != Path(sys.executable):
            status["usePython"] = python
    if not core["ok"]:
        status["error"] = "python-hwpx could not be loaded (lxml missing or incompatible?)"
        print(json.dumps(status, ensure_ascii=False))
        return 1
    status["ok"] = True

    status["automation"] = automation
    path = core.get("path") or automation.get("path")
    if path:
        status["path"] = path
    if not automation["ok"]:
        status["note"] = (
            "python-hwpx-automation is unavailable in this sandbox "
            "(pydantic>=2.11 missing); reading and editing work, "
            "creating a new document from a plan (W5) does not"
        )
    print(json.dumps(status, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
