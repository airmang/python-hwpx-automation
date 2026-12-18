#!/usr/bin/env python3
"""Start the Claude bundle's MCP server exactly as its .mcp.json declares.

The Claude bundle starts through ``scripts/hwpx_launch.py``: by default the newest
engines inside the install window, and with ``HWPX_STACK_CHANNEL=verified`` the pair
locked in ``server/uv.lock`` (``uv run --frozen``). This smoke runs both. Each
copies the bundle into a temporary plugin root (Claude Code installs a copy under
``~/.claude/plugins/cache``), substitutes ``${CLAUDE_PLUGIN_ROOT}`` and
``${CLAUDE_PLUGIN_DATA}`` the way Claude Code does, starts the server from an
empty user project, and checks the MCP handshake, the default tool count from
the tool contract, the reported engine versions, where the runtime environment
was created, and that nothing was written to the user's project. Needs ``uv`` and network access for the first install.

Usage::

    python3 scripts/claude_locked_runtime_smoke.py [--report out.json]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "plugins" / "claude" / "hwpx-plugin"


def _release(version: object) -> tuple[int, ...] | None:
    if not isinstance(version, str) or not re.fullmatch(r"\d+(\.\d+)*", version):
        return None
    return tuple(int(part) for part in version.split("."))


def _in_window(version: object, floor: str) -> bool:
    found, lowest = _release(version), _release(floor)
    return found is not None and lowest is not None and found >= lowest and found[0] == lowest[0]


def start_once(server: dict, contract: dict, expected_automation: str, expected_core: str,
               timeout: int, *, locked: bool) -> dict:
    """One start from a fresh plugin copy. *locked* runs HWPX_STACK_CHANNEL=verified."""
    extra_env = {"HWPX_STACK_CHANNEL": "verified"} if locked else {}
    cache = Path(tempfile.mkdtemp(prefix="claude-plugin-cache-"))
    plugin_root = cache / "hwpx-plugin"
    shutil.copytree(BUNDLE, plugin_root)
    data = Path(tempfile.mkdtemp(prefix="claude-plugin-data-"))
    project = Path(tempfile.mkdtemp(prefix="claude-user-project-"))

    def sub(value: str) -> str:
        return value.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin_root)).replace("${CLAUDE_PLUGIN_DATA}", str(data))

    command = [sub(server["command"]), *[sub(a) for a in server.get("args", [])]]
    env = {**os.environ, **{k: sub(v) for k, v in server.get("env", {}).items()}}
    env.update(CLAUDE_PLUGIN_ROOT=str(plugin_root), CLAUDE_PLUGIN_DATA=str(data))
    for key in ("VIRTUAL_ENV", "UV_PYTHON", "HWPX_AUTOMATION_REPO", "PYTHON_HWPX_REPO", "HWPX_STACK_CHANNEL"):
        env.pop(key, None)
    env.update(extra_env)

    started = time.time()
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, env=env, cwd=project)
    result: dict = {"mode": "verified" if locked else "default", "command": command, "ok": False}
    try:
        def send(message: dict) -> None:
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(message) + "\n")
            proc.stdin.flush()

        def receive(request_id: int) -> dict:
            assert proc.stdout is not None
            while True:
                if time.time() - started > timeout:
                    raise TimeoutError(f"no response within {timeout}s")
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("server exited: " + (proc.stderr.read() if proc.stderr else "")[-2000:])
                message = json.loads(line)
                if message.get("id") == request_id:
                    if "error" in message:
                        raise RuntimeError(f"request {request_id} failed: {message['error']}")
                    return message["result"]

        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "claude-locked-runtime-smoke", "version": "1"}}})
        info = receive(1)["serverInfo"]
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools = receive(2)["tools"]
        send({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "mcp_server_health", "arguments": {}}})
        health_text = json.dumps(receive(3), ensure_ascii=False)

        core_reported = re.findall(r'pythonHwpxVersion\\*"\s*:\s*\\*"([^"\\]+)', health_text)
        if locked:
            checks = {
                "serverVersion": info.get("version") == expected_automation,
                "defaultToolCount": len(tools) == contract["defaultToolCount"],
                "coreVersionReported": expected_core in core_reported,
                "runtimeInsidePluginCopy": (plugin_root / "server" / ".venv").is_dir(),
                "userProjectUntouched": not any(project.iterdir()),
            }
        else:
            # The default start runs the newest pair inside the window: at least the pins,
            # same major. A newer automation may add tools, never drop them inside a major.
            checks = {
                "serverVersionInWindow": _in_window(info.get("version"), expected_automation),
                "coreVersionInWindow": any(_in_window(value, expected_core) for value in core_reported),
                "noToolDropped": len(tools) >= contract["defaultToolCount"],
                "noRuntimeInsidePluginCopy": not (plugin_root / "server" / ".venv").exists(),
                "refreshScheduled": any(data.glob("refresh-*.stamp")),
                "userProjectUntouched": not any(project.iterdir()),
            }
        result.update(
            ok=all(checks.values()),
            checks=checks,
            serverInfo=info,
            tools=len(tools),
            expectedTools=contract["defaultToolCount"],
            seconds=round(time.time() - started, 1),
        )
    except Exception as exc:  # report every failure as a record, then exit non-zero
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(cache, ignore_errors=True)
        shutil.rmtree(project, ignore_errors=True)

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--timeout", type=int, default=900, help="seconds allowed for the first install and handshake")
    args = parser.parse_args(argv)

    identity = json.loads((ROOT / "packaging" / "product-identity.json").read_text(encoding="utf-8"))["components"]
    contract = json.loads((ROOT / "references" / "tool-contract.generated.json").read_text(encoding="utf-8"))
    server = json.loads((BUNDLE / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["hwpx"]
    # The locked pair is whatever server/pyproject.toml pins: the refresh bot may move it
    # ahead of the identity's verified coordinates inside the install window.
    pins = dict(re.findall(r'"(python-hwpx(?:-automation)?)\[[^\]]*\]==([^"]+)"',
                           (BUNDLE / "server" / "pyproject.toml").read_text(encoding="utf-8")))
    expected_automation = pins[identity["automation"]["distribution"]]
    expected_core = pins[identity["core"]["distribution"]]

    results = [
        start_once(server, contract, expected_automation, expected_core, args.timeout, locked=locked)
        for locked in (False, True)
    ]
    result = {"ok": all(item["ok"] for item in results), "starts": results}
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.report:
        args.report.write_text(text + "\n", encoding="utf-8")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
