#!/usr/bin/env python3
"""Install the bundled python-hwpx stack into this chat's Python environment.

Run once per conversation from the Python tool, with the kernel's own interpreter::

    subprocess.run([sys.executable, "<skill>/scripts/bootstrap.py"], ...)

Where ``wheels/`` ships with the skill, only those files are installed and the
package index is never contacted (``--no-index``).  The directory edition ships no
wheels: it takes the same two releases from PyPI, pinned by version and sha256.
python-hwpx needs only lxml; the automation layer also needs pydantic 2.11 or
later.  If the sandbox cannot satisfy the automation layer, the core is still
installed and the status says so.

Some interpreters refuse pip installs (PEP 668: Homebrew and Debian Python, which is
what ChatGPT runs on a user's own computer).  Then the engines go into a new private
folder, the interpreter stays untouched, and the status names the folder in ``path``:
put it first on ``sys.path``.  Only there, and only in the directory edition, are a
missing lxml or pydantic fetched from PyPI too.  The last line of output is always
one JSON status record.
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
MANIFEST = json.loads((SKILL / "skill-manifest.json").read_text(encoding="utf-8"))
PACKAGES = {
    "core": ("python-hwpx", "hwpx", MANIFEST["core"]),
    "automation": ("python-hwpx-automation", "hwpx_automation", MANIFEST["automation"]),
}
PREINSTALLED = ("lxml", "pydantic", "pydantic-core", "typing_extensions")
RUNTIME = {"core": ["lxml"], "automation": ["lxml", "pydantic>=2.11,<3"]}
PIP_TIMEOUT = 180


def importable_version(module: str, path: str | None = None) -> str | None:
    """Version importable from a fresh interpreter (user site and ``path`` included), or None."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [path, os.environ.get("PYTHONPATH")]))}
    code = f"import {module}; print({module}.__version__)"
    try:
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, env=env)
    except subprocess.TimeoutExpired:
        return None
    return proc.stdout.strip().splitlines()[-1] if proc.returncode == 0 and proc.stdout.strip() else None


def runtime_ok(spec: str, path: str) -> bool:
    name = spec.split(">")[0]
    if name != "pydantic":
        return importable_version(name, path) is not None
    found = importable_version(name, path)
    return found is not None and (2, 11) <= tuple(int(part) for part in found.split(".")[:2]) < (3,)


def verify_wheels() -> list[str]:
    bad = []
    if not WHEELS.is_dir():
        return bad  # pip checks the downloaded files against the same hashes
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
    if WHEELS.is_dir():
        origin, source = "offline", ["--no-index", "--find-links", str(WHEELS), f"{distribution}=={expected}"]
    else:
        prefix = distribution.replace("-", "_") + "-"
        digest = next(w["sha256"] for w in MANIFEST["wheels"] if w["filename"].startswith(f"{prefix}{expected}-"))
        pins = Path(tempfile.mkdtemp()) / "requirements.txt"
        pins.write_text(f"{distribution}=={expected} --hash=sha256:{digest}\n", encoding="utf-8")
        origin, source = "pypi", ["--no-deps", "--only-binary", ":all:", "--require-hashes", "-r", str(pins)]
    attempts = []
    for mode, extra in ((origin, []), (f"{origin}-user", ["--user"]), (f"{origin}-private", ["--target", str(private)])):
        path = str(private) if mode.endswith("-private") else None
        if path and origin == "pypi" and importable_version(module, path) != expected:
            missing = [spec for spec in RUNTIME[key] if not runtime_ok(spec, path)]
            if missing:
                returncode, log = pip_install([*extra, "--only-binary", ":all:", *missing])
                if returncode != 0:
                    attempts.append({"mode": f"{mode}-runtime", "returncode": returncode, "log": log})
                    continue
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
    status["core"] = core
    if not core["ok"]:
        status["error"] = (
            "python-hwpx could not be installed (lxml missing or incompatible?)"
            if WHEELS.is_dir()
            else "python-hwpx could not be installed (PyPI unreachable from this sandbox, or lxml missing?)"
        )
        print(json.dumps(status, ensure_ascii=False))
        return 1
    status["ok"] = True

    automation = install("automation", private)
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
