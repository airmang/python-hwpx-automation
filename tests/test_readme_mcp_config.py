from __future__ import annotations

import json
import re
from pathlib import Path



ROOT = Path(__file__).resolve().parents[1]


def test_readme_host_config_is_parseable_and_resolves_distribution_explicitly() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)\n```", readme, flags=re.DOTALL)
    configs = [json.loads(block) for block in blocks]
    host = next(config for config in configs if "mcpServers" in config)
    server = host["mcpServers"]["hwpx"]

    # ``@latest``: uvx asks PyPI for the newest release on every start and falls back to the
    # cached one offline. An exact pin here went stale and kept every reader on an old server.
    assert server["command"] == "uvx"
    assert server["args"] == [
        "--from",
        "python-hwpx-automation[mcp]@latest",
        "hwpx-automation-mcp",
    ]
    assert "HWPX_AUTOMATION_WORKSPACE_ROOTS" in server["env"]
