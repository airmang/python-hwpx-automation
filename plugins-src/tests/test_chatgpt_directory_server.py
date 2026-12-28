# SPDX-License-Identifier: Apache-2.0
"""The remote text checks of the ChatGPT directory plugin, and the package built around them."""

import importlib.util
import io
import json
import logging
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "packaging" / "chatgpt" / "directory"
URL = "https://checks.example.org/mcp"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


build = _load("build_chatgpt_skill", ROOT / "scripts" / "build_chatgpt_skill.py")
portal = _load("check_openai_plugin_zip", ROOT / "scripts" / "check_openai_plugin_zip.py")
OVERLAY = json.loads((DIRECTORY / "overlay.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def app():
    pytest.importorskip("mcp")
    return _load("chatgpt_directory_app", DIRECTORY / "server" / "app.py")


@pytest.fixture
def client(app):
    from starlette.testclient import TestClient

    server = app.build_server("checks.example.org", "backend.example.net")
    with TestClient(server.streamable_http_app(), base_url="https://checks.example.org") as client:
        yield client


def rpc(client, method: str, params: dict | None = None, **headers: str):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", json=body, headers={"Accept": "application/json, text/event-stream", **headers})


def call(client, name: str, text: str) -> dict:
    return rpc(client, "tools/call", {"name": name, "arguments": {"text": text}}).json()["result"]


def test_tools_are_the_two_read_only_text_checks(client) -> None:
    tools = rpc(client, "tools/list").json()["result"]["tools"]
    assert sorted(tool["name"] for tool in tools) == ["check_official_notation", "check_totals"]
    for tool in tools:
        hints = tool["annotations"]
        assert (hints["readOnlyHint"], hints["destructiveHint"], hints["openWorldHint"]) == (True, False, False)
        assert list(tool["inputSchema"]["properties"]) == ["text"]  # no file, path or URL
        assert tool["inputSchema"]["properties"]["text"]["maxLength"] == 2000


#: What each positive review case must show, by its description.
EXPECTED = {
    "Correct a date in a public notice": ("회의 2026-07-18 개최", "2026. 7. 18."),
    "Add thousands separators to an amount": ("지원금 1500000원 지급", "1,500,000원"),
    "Find a wrong total in a table": (None, "694,800"),
    "Find a wrong percentage": ("참석 대상 20명 중 15명(70%) 참석", "75%"),
    "Confirm a table whose total agrees": (None, "consistent"),
}


@pytest.mark.parametrize("case", OVERLAY["review"]["test_cases"]["positive"], ids=lambda case: case["description"])
def test_review_cases_give_the_result_they_promise(client, case) -> None:
    excerpt, expected = EXPECTED[case["description"]]
    if excerpt is None:
        excerpt = case["prompt"].split("\n", 1)[1]
    assert excerpt in case["prompt"]
    result = call(client, case["tools_triggered"], excerpt)
    assert not result.get("isError")
    assert expected in json.dumps(result["structuredContent"], ensure_ascii=False)


def test_an_excerpt_is_not_asked_for_the_closing_mark_and_lines_count_blank_ones(app) -> None:
    assert app.official_notation("다음과 같이 안내합니다.") == {"linesChecked": 1, "findings": []}
    assert [item["line"] for item in app.official_notation("안내\n\n회의 2026-07-18 개최")["findings"]] == [3]


def test_too_long_text_and_foreign_hosts_are_refused(client) -> None:
    assert call(client, "check_totals", "가" * 2001)["isError"]
    assert not call(client, "check_totals", "가" * 2000).get("isError")
    assert rpc(client, "tools/list", Host="evil.example").status_code == 421
    assert rpc(client, "tools/list", Host="backend.example.net").status_code == 200
    assert rpc(client, "tools/call", {"name": "check_totals", "arguments": {"text": "x" * 70_000}}).status_code == 413


def test_a_picture_path_in_the_text_is_not_read(app, monkeypatch: pytest.MonkeyPatch) -> None:
    read = Path.read_bytes

    def guarded(self: Path) -> bytes:
        assert self.name != "passwd"
        return read(self)

    monkeypatch.setattr(Path, "read_bytes", guarded)
    assert app.number_totals("![x](/etc/passwd)")["status"] == "nothing_to_check"


def test_nothing_the_caller_sends_is_logged(client, caplog: pytest.LogCaptureFixture, capfd) -> None:
    secret = "비밀문구7391"
    with caplog.at_level(logging.INFO):
        call(client, "check_official_notation", secret)
        call(client, "check_totals", f"![{secret}](/x.png)")
        call(client, "check_totals", secret * 400)  # refused as too long
    out, err = capfd.readouterr()
    assert secret not in caplog.text + out + err


def test_domain_challenge_returns_only_the_token(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_APPS_CHALLENGE", raising=False)
    assert client.get("/.well-known/openai-apps-challenge").status_code == 404
    monkeypatch.setenv("OPENAI_APPS_CHALLENGE", "token-1\n")
    assert client.get("/.well-known/openai-apps-challenge").text == "token-1"


def test_server_pins_the_engines_the_skill_ships() -> None:
    versions = build.load_json(build.LOCK)["versions"]
    pins = (DIRECTORY / "server" / "requirements.txt").read_text(encoding="utf-8").split()
    assert pins == [f"python-hwpx=={versions['core']}", f"python-hwpx-automation[mcp,http]=={versions['automation']}"]


def test_directory_package_passes_the_portal_preflight(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = build.load_json(build.LOCK)
    monkeypatch.setattr(build, "DIST", tmp_path)

    def local_bytes(url: str, sha256: str) -> bytes:  # instead of a download
        if not url.endswith(".whl"):
            return b"stand-in"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as wheel:
            wheel.writestr("engine.dist-info/METADATA", "License-Expression: MIT\nProject-URL: Source, https://example.org\n")
        return buffer.getvalue()

    monkeypatch.setattr(build, "cached", local_bytes)
    plugin = build.assemble_plugin(build.assemble(lock), lock)
    tree = build.assemble_directory_plugin(plugin, lock, URL)
    archive = build.write_zip(tree, tmp_path / "directory.zip", top_folder=False)

    assert portal.check(str(archive), directory=True) == []
    assert any("mcp.json" in problem for problem in portal.check(str(archive)))  # not a skills-only upload
    with zipfile.ZipFile(archive) as opened:
        assert json.loads(opened.read("mcp.json"))["mcpServers"]["python-hwpx"]["url"] == URL
        assert "check_official_notation" in opened.read("skills/hwpx/SKILL.md").decode("utf-8")
    assert "check_official_notation" not in (plugin / "skills" / "hwpx" / "SKILL.md").read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="https"):
        build.assemble_directory_plugin(plugin, lock, "http://localhost:8000/mcp")
