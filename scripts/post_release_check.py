#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a published release the way a user meets it (python-hwpx-automation#247).

Everything here comes from the outside: PyPI, the release tag and the exported
``plugins-dist`` branch.  Nothing is built from the working tree.

1. ``install``   — a new virtual environment gets the published
   ``python-hwpx-automation[mcp]`` and ``python-hwpx`` from PyPI, and both
   report the expected versions.
2. ``readme``    — the README Python example of the release tag runs in that
   environment and its output reopens.
3. ``mcp``       — the installed ``hwpx-automation-mcp`` answers initialize and
   tools/list; server version, default tool count and contract hash match the
   tool contract published with the tag.
4. ``deepPath``  — a document saved under a folder path longer than 260
   characters validates against the bundled schemas (regression of #266).
5. ``bundle``    — the Claude bundle on ``plugins-dist`` starts exactly as its
   ``.mcp.json`` says and answers the same handshake with its pinned versions.
6. ``corePin``   — the core version the bundle pins is the newest PyPI patch of
   its minor line; a core patch the bundle does not carry is reported.
7. ``bundleCurrent`` — the core and automation versions the bundle pins are the
   newest PyPI releases of their major lines.  A bundle left behind is what a
   new plugin user installs, so it fails the run and names the versions.
   ``--allow-stale-bundle`` skips it for the run that follows a release, where
   the bundle can only be exported after the upload.

Needs ``git`` (tags and the dist branch fetched), ``uv`` and network access.
Coordinates default to ``releaseState.currentPublic`` in ``src/hwpx_automation/identity.json``.

Usage::

    python scripts/post_release_check.py [--automation 8.0.2 --core 7.0.3] [--report out.json]
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_PATH = "claude/hwpx-plugin"
PYPI_JSON = "https://pypi.org/pypi/{name}/json"
_PIN = re.compile(r'"(python-hwpx(?:-automation)?)(?:\[[^\]]*\])?==([^"]+)"')
_FINAL = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_PYTHON_FENCE = re.compile(r"^```(?:python|py)(?:[ \t]+[^\n]*)?\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL)

_INSTALLED_PROBE = """
import json
from importlib.metadata import version
print(json.dumps({name: version(name) for name in ("python-hwpx", "python-hwpx-automation")}))
"""

_DEEP_PATH_PROBE = r"""
import json, sys
from pathlib import Path
from hwpx import HwpxDocument
from hwpx.tools.validator import validate_document

base = Path(sys.argv[1])
folder = base
while len(str(folder)) < 280:
    folder = folder / ("d" * 40)
folder_text = str(folder)
if sys.platform == "win32" and not folder_text.startswith("\\\\?\\"):
    folder_text = "\\\\?\\" + folder_text
Path(folder_text).mkdir(parents=True, exist_ok=True)
target = Path(folder_text) / "deep.hwpx"
doc = HwpxDocument.new()
doc.add_paragraph("deep path")
doc.save(target)
report = validate_document(target)
print(json.dumps({"pathLength": len(str(folder)), "ok": bool(report.ok),
                  "issues": [str(issue) for issue in list(report.issues)[:5]]}))
"""


class CheckFailed(RuntimeError):
    pass


def _run(command: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None,
         timeout: int = 900) -> str:
    completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True,
                               encoding="utf-8", timeout=timeout)
    if completed.returncode != 0:
        raise CheckFailed(f"{command[0]} exited {completed.returncode}: "
                          f"{(completed.stderr or completed.stdout)[-1500:]}")
    return completed.stdout


def _clean_env() -> dict[str, str]:
    env = dict(os.environ)
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "UV_PYTHON",
                "PYTHON_HWPX_REPO", "HWPX_AUTOMATION_REPO"):
        env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    return env


def _git_show(ref: str, path: str) -> str:
    return _run(["git", "-C", str(ROOT), "show", f"{ref}:{path}"])


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _venv_script(venv: Path, name: str) -> Path:
    return venv / ("Scripts" if os.name == "nt" else "bin") / (name + (".exe" if os.name == "nt" else ""))


def public_coordinates(identity: dict[str, Any]) -> tuple[str, str]:
    public = identity["releaseState"]["currentPublic"]
    return public["primaryApplication"], public["pythonHwpx"]


def newest_patch(versions: list[str], pinned: str) -> str | None:
    """The newest final release of *pinned*'s major.minor line among *versions*."""

    match = _FINAL.match(pinned)
    if match is None:
        return None
    line = match.group(1), match.group(2)
    candidates = [
        tuple(int(part) for part in m.groups())
        for m in (_FINAL.match(v) for v in versions)
        if m is not None and (m.group(1), m.group(2)) == line
    ]
    if not candidates:
        return None
    return ".".join(str(part) for part in max(candidates))


def newest_in_major(versions: list[str], pinned: str) -> str | None:
    """The newest final release of *pinned*'s major line among *versions*."""

    match = _FINAL.match(pinned)
    if match is None:
        return None
    candidates = [
        tuple(int(part) for part in m.groups())
        for m in (_FINAL.match(v) for v in versions)
        if m is not None and m.group(1) == match.group(1)
    ]
    if not candidates:
        return None
    return ".".join(str(part) for part in max(candidates))


def pypi_releases(name: str) -> list[str]:
    with urllib.request.urlopen(PYPI_JSON.format(name=name), timeout=60) as response:
        data = json.load(response)
    return [
        version
        for version, files in data["releases"].items()
        if files and not all(file.get("yanked") for file in files)
    ]


def handshake(command: list[str], *, env: dict[str, str], cwd: Path, timeout: int) -> dict[str, Any]:
    """initialize → tools/list → describe_capabilities → mcp_server_health over stdio."""

    started = time.time()
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env, cwd=cwd)
    try:
        def send(message: dict[str, Any]) -> None:
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()

        def receive(request_id: int) -> dict[str, Any]:
            assert proc.stdout is not None
            while True:
                if time.time() - started > timeout:
                    raise CheckFailed(f"no MCP response within {timeout}s")
                line = proc.stdout.readline()
                if not line:
                    tail = proc.stderr.read()[-1500:] if proc.stderr else ""
                    raise CheckFailed("MCP server exited: " + tail)
                message = json.loads(line)
                if message.get("id") == request_id:
                    if "error" in message:
                        raise CheckFailed(f"MCP request {request_id} failed: {message['error']}")
                    return message["result"]

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "post-release-check", "version": "1"}}})
        info = receive(1)["serverInfo"]
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = receive(2)["tools"]
        send({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
              "params": {"name": "describe_capabilities", "arguments": {}}})
        capabilities = json.dumps(receive(3), ensure_ascii=False)
        send({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
              "params": {"name": "mcp_server_health", "arguments": {}}})
        health = json.dumps(receive(4), ensure_ascii=False)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    hashes = re.findall(r'contractHash\\*"\s*:\s*\\*"([0-9a-f]+)', capabilities)
    cores = re.findall(r'pythonHwpxVersion\\*"\s*:\s*\\*"([^"\\]+)', health)
    return {
        "serverVersion": info.get("version"),
        "toolCount": len(tools),
        "contractHash": hashes[0] if hashes else None,
        "coreVersion": cores[0] if cores else None,
        "seconds": round(time.time() - started, 1),
    }


def _expect(checks: dict[str, Any], name: str, actual: Any, expected: Any) -> None:
    checks[name] = {"ok": actual == expected, "actual": actual, "expected": expected}


class Checker:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.work = Path(tempfile.mkdtemp(prefix="hwpx-post-release-"))
        self.venv = self.work / "venv"
        self.env = _clean_env()
        self.steps: dict[str, dict[str, Any]] = {}
        tag = f"v{args.automation}"
        self.tag = tag
        self.contract = json.loads(_git_show(tag, "docs/tool-contract.generated.json"))

    def step(self, name: str, body: Callable[[], dict[str, Any]]) -> None:
        try:
            checks = body()
            ok = all(value["ok"] if isinstance(value, dict) else bool(value) for value in checks.values())
            self.steps[name] = {"ok": ok, "checks": checks}
        except Exception as exc:  # every step is recorded; the run fails at the end
            self.steps[name] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def install(self) -> dict[str, Any]:
        _run(["uv", "venv", "--python", self.args.python, str(self.venv)], env=self.env)
        _run(["uv", "pip", "install", "--python", str(_venv_python(self.venv)), "--no-cache",
              "--index-url", "https://pypi.org/simple",
              f"python-hwpx-automation[mcp]=={self.args.automation}",
              f"python-hwpx=={self.args.core}"], env=self.env)
        versions = json.loads(_run([str(_venv_python(self.venv)), "-I", "-c", _INSTALLED_PROBE],
                                   cwd=self.work, env=self.env))
        checks: dict[str, Any] = {}
        _expect(checks, "automationVersion", versions["python-hwpx-automation"], self.args.automation)
        _expect(checks, "coreVersion", versions["python-hwpx"], self.args.core)
        return checks

    def readme(self) -> dict[str, Any]:
        blocks = _PYTHON_FENCE.findall(_git_show(self.tag, "README.md"))
        if not blocks:
            raise CheckFailed(f"README.md at {self.tag} has no Python example")
        folder = self.work / "readme"
        folder.mkdir()
        (folder / "example.py").write_text(blocks[0], encoding="utf-8")
        before = set()
        _run([str(_venv_python(self.venv)), "-I", "example.py"], cwd=folder, env=self.env)
        outputs = sorted(path.name for path in folder.glob("*.hwpx") if path.name not in before)
        reopened = []
        for name in outputs:
            _run([str(_venv_python(self.venv)), "-I", "-c",
                  "import sys; from hwpx import HwpxDocument; HwpxDocument.open(sys.argv[1])", name],
                 cwd=folder, env=self.env)
            reopened.append(name)
        return {"ran": True, "outputsReopened": {"ok": bool(reopened), "files": reopened}}

    def mcp(self) -> dict[str, Any]:
        project = self.work / "mcp-project"
        project.mkdir()
        result = handshake([str(_venv_script(self.venv, "hwpx-automation-mcp"))],
                           env=self.env, cwd=project, timeout=self.args.timeout)
        checks: dict[str, Any] = {}
        _expect(checks, "serverVersion", result["serverVersion"], self.args.automation)
        _expect(checks, "defaultToolCount", result["toolCount"], self.contract["defaultToolCount"])
        _expect(checks, "contractHash", result["contractHash"], self.contract["contractHash"])
        _expect(checks, "coreVersion", result["coreVersion"], self.args.core)
        checks["projectUntouched"] = not any(project.iterdir())
        return checks

    def deep_path(self) -> dict[str, Any]:
        out = json.loads(_run([str(_venv_python(self.venv)), "-I", "-c", _DEEP_PATH_PROBE,
                               str(self.work / "deep")], cwd=self.work, env=self.env))
        return {"validates": {"ok": out["ok"], "pathLength": out["pathLength"], "issues": out["issues"]}}

    def _bundle_root(self) -> Path:
        target = self.work / "plugin-cache"
        target.mkdir()
        archive = subprocess.run(
            ["git", "-C", str(ROOT), "archive", "--format=tar", self.args.dist_ref, BUNDLE_PATH],
            capture_output=True, check=True,
        ).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
            for member in bundle.getmembers():
                resolved = (target / member.name).resolve()
                if not resolved.is_relative_to(target.resolve()):
                    raise CheckFailed(f"unsafe path in dist archive: {member.name}")
            bundle.extractall(target, filter="data")
        return target / BUNDLE_PATH

    def bundle_pins(self) -> dict[str, str]:
        text = _git_show(self.args.dist_ref, f"{BUNDLE_PATH}/server/pyproject.toml")
        pins: dict[str, str] = {}
        for name, version in _PIN.findall(text):
            pins.setdefault(name, version)
        return pins

    def bundle(self) -> dict[str, Any]:
        pins = self.bundle_pins()
        plugin_root = self._bundle_root()
        data = self.work / "plugin-data"
        data.mkdir()
        project = self.work / "bundle-project"
        project.mkdir()
        server = json.loads((plugin_root / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["hwpx"]

        def sub(value: str) -> str:
            return (value.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin_root))
                    .replace("${CLAUDE_PLUGIN_DATA}", str(data)))

        env = {**self.env, **{key: sub(value) for key, value in server.get("env", {}).items()},
               "CLAUDE_PLUGIN_ROOT": str(plugin_root), "CLAUDE_PLUGIN_DATA": str(data)}
        command = [sub(server["command"]), *(sub(arg) for arg in server.get("args", []))]
        result = handshake(command, env=env, cwd=project, timeout=self.args.timeout)
        # The bundle ships only the Markdown contract; its JSON twin is the
        # one published with the automation tag the bundle pins.
        contract = json.loads(_git_show(f"v{pins['python-hwpx-automation']}",
                                        "docs/tool-contract.generated.json"))
        checks: dict[str, Any] = {}
        _expect(checks, "serverVersion", result["serverVersion"], pins.get("python-hwpx-automation"))
        _expect(checks, "coreVersion", result["coreVersion"], pins.get("python-hwpx"))
        _expect(checks, "defaultToolCount", result["toolCount"], contract["defaultToolCount"])
        _expect(checks, "contractHash", result["contractHash"], contract["contractHash"])
        checks["projectUntouched"] = not any(project.iterdir())
        return checks

    def core_pin(self) -> dict[str, Any]:
        pinned = self.bundle_pins().get("python-hwpx")
        if pinned is None:
            raise CheckFailed("the Claude bundle pins no python-hwpx version")
        newest = newest_patch(pypi_releases("python-hwpx"), pinned)
        checks: dict[str, Any] = {}
        _expect(checks, "bundleCoreIsNewestPatch", pinned, newest)
        return checks

    def bundle_current(self) -> dict[str, Any]:
        pins = self.bundle_pins()
        checks: dict[str, Any] = {}
        for name, key in (("python-hwpx", "bundleCoreIsNewestInMajor"),
                          ("python-hwpx-automation", "bundleAutomationIsNewestInMajor")):
            pinned = pins.get(name)
            if pinned is None:
                raise CheckFailed(f"the Claude bundle pins no {name} version")
            _expect(checks, key, pinned, newest_in_major(pypi_releases(name), pinned))
        return checks

    def run(self) -> dict[str, Any]:
        self.step("install", self.install)
        installed = self.steps["install"]["ok"]
        for name, body in (("readme", self.readme), ("mcp", self.mcp), ("deepPath", self.deep_path)):
            if installed:
                self.step(name, body)
            else:
                self.steps[name] = {"ok": False, "error": "skipped: install failed"}
        if not self.args.skip_bundle:
            self.step("bundle", self.bundle)
        self.step("corePin", self.core_pin)
        if not self.args.allow_stale_bundle:
            self.step("bundleCurrent", self.bundle_current)
        return {
            "ok": all(step["ok"] for step in self.steps.values()),
            "automation": self.args.automation,
            "core": self.args.core,
            "tag": self.tag,
            "distRef": self.args.dist_ref,
            "steps": self.steps,
        }

    def close(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--automation", help="published automation version (default: currentPublic)")
    parser.add_argument("--core", help="published core version (default: currentPublic)")
    parser.add_argument("--dist-ref", default="origin/plugins-dist", help="git ref of the exported bundles")
    parser.add_argument("--python", default="3.12", help="interpreter for the clean environment")
    parser.add_argument("--timeout", type=int, default=900, help="seconds allowed per MCP handshake")
    parser.add_argument("--skip-bundle", action="store_true", help="skip starting the Claude bundle")
    parser.add_argument("--allow-stale-bundle", action="store_true",
                        help="do not fail when the Claude bundle pins older versions than PyPI serves")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    automation, core = public_coordinates(json.loads((ROOT / "src" / "hwpx_automation" / "identity.json").read_text(encoding="utf-8")))
    args.automation = args.automation or automation
    args.core = args.core or core

    checker = Checker(args)
    try:
        result = checker.run()
    finally:
        checker.close()
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.report:
        args.report.write_text(text + "\n", encoding="utf-8")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
