# SPDX-License-Identifier: Apache-2.0
"""Synthetic local model selection, without loading any model."""
import json
import os
import time

import pytest

from hwpx_automation.office.compact import LocalChat, LocalTask
from hwpx_automation.office.compact import _local_chat as auto
from hwpx_automation.office.compact._local_input import Stop


@pytest.fixture
def catalog(monkeypatch, tmp_path):
    monkeypatch.setenv("HWPX_AUTOMATION_WORKSPACE_ROOTS", str(tmp_path))
    monkeypatch.setattr(auto.Path, "home", classmethod(lambda cls: tmp_path))
    listing = [
        {"name": "new:27b", "size": 30, "digest": "large"},
        {"name": "tiny:2b", "size": 2, "digest": "small"},
        {"name": "embed", "size": 1},
        {"name": "remote:cloud"},
        {"name": "alias", "remote_host": "remote"},
        {"name": "alias2"},
        {"name": "malformed"},
        None,
    ]

    def server(port, route, model=None):
        if port in (8080, 9001):
            return {"data": [{"id": "active", "status": {"value": "loaded"}, "created": 52},
                             {"id": "sleeping", "status": {"value": "unloaded"}},
                             {"id": "embed-1"}, {"id": "vision", "architecture": {"output_modalities": ["image"]}}]}
        assert port == 11434
        if route == "/api/tags":
            return {"models": listing}
        assert route == "/api/show" and model not in ("remote:cloud", "alias")
        if model == "alias2":
            return {"remote_model": "elsewhere", "capabilities": ["completion"]}
        if model == "malformed":
            return {}
        return {"capabilities": ["embedding" if model == "embed" else "completion"]}

    monkeypatch.setattr(auto, "_metadata", server)
    return listing


def test_discovery_filters_non_chat_and_orders(catalog):
    assert [m.model for m in LocalChat.discover()] == ["active", "tiny:2b", "new:27b"]
    for name in ("embed", "remote:cloud", "missing", ""):
        with pytest.raises(ValueError):
            LocalChat.auto(name)
    for bad in ("unknown", "strata"):
        with pytest.raises(ValueError):
            LocalChat.auto(api=bad)
    # A server on another port is read only when the caller names its kind too.
    with pytest.raises(ValueError):
        LocalChat.discover(port=9001)
    (other,) = LocalChat.discover(api="openai", port=9001)
    assert (other.model, other.api, other.port) == ("active", "openai", 9001)
    assert all(chat.port is None for chat in LocalChat.discover())
    catalog.append({"name": "active", "digest": "duplicate"})
    with pytest.raises(ValueError, match="여러"):
        LocalChat.auto("active")


def test_auto_cache_is_per_model_and_version(catalog, tmp_path, monkeypatch):
    seen = []

    def measure(chat, root):
        seen.append(chat.model)
        assert chat.require_model_id and chat.cpu_only == (chat.api == "ollama")
        return ("standard", "lite", 1)

    monkeypatch.setattr(auto, "_calibrate", measure)
    assert LocalChat.auto().model == "active"
    assert LocalChat.auto().calibration == "cached"
    chat = LocalChat.auto(api="ollama")
    assert chat.model == "tiny:2b" and chat.profiles == ("standard", "lite")
    assert LocalChat.auto("tiny:2b").memo_matches == 1
    assert seen == ["active", "tiny:2b"]
    catalog[1]["digest"] = "changed"
    assert LocalChat.auto("tiny:2b").calibration == "measured"
    assert LocalChat.auto("tiny:2b", refresh=True).calibration == "measured"
    assert LocalChat.auto("tiny:2b", cache=False).calibration == "measured"
    f = auto._cache_path(chat, "changed")
    assert json.loads(f.read_bytes()) == ["standard", "lite", 1]
    f.write_bytes(b'["unknown","lite",1]')
    assert LocalChat.auto("tiny:2b").calibration == "measured"
    old = time.time() - 8 * 86400
    os.utime(f, (old, old))
    assert LocalChat.auto("tiny:2b").calibration == "measured"
    assert len(seen) == 7
    assert LocalChat.auto("new:27b").model == "new:27b"


def test_synthetic_documents_scored_and_cleaned(catalog, tmp_path, monkeypatch):
    calls = []
    original = LocalTask.propose

    def simulate(self, source, **kwargs):
        method = kwargs["profile"]
        calls.append((method, source))
        if isinstance(source, str):
            if "노을관" in source:
                data = {"장소" if method == "standard" else "행사명": "노을관", "시각": "오후 3시"}
            else:
                data = {"행사명": "별빛 낭독회", "장소": "솔마루"}
        elif "냉장고 소비전력" in source:
            if method == "compare":
                return original(self, source, model=lambda *_: '{"선택":"해당 없음"}', profile=method)
            data = {"장소": "105W"}
        else:
            data = {"행사명": "별빛 낭독회", "장소": "솔마루"}
        return original(self, data)

    monkeypatch.setattr(LocalTask, "propose", simulate)
    chat = LocalChat.auto(cache=False, workdir=tmp_path)
    assert chat.profiles == ("standard", "compare")
    assert chat.memo_matches == 2 and len(calls) == 12
    assert not list(tmp_path.iterdir())


def test_stops_do_not_count_as_success(catalog, tmp_path, monkeypatch):
    monkeypatch.setattr(LocalChat, "__call__", lambda *args: "bad json")
    with pytest.raises(ValueError, match="설정"):
        LocalChat.auto(workdir=tmp_path)
    assert not list(tmp_path.iterdir())


def test_no_switch_on_mismatch(catalog, tmp_path, monkeypatch):
    calls = []

    def fail(self, *_):
        calls.append(self.model)
        raise Stop("MODEL_MISMATCH", "changed")

    monkeypatch.setattr(LocalChat, "__call__", fail)
    with pytest.raises(Stop, match="changed"):
        LocalChat.auto(workdir=tmp_path)
    assert calls == ["active"]


def test_warn_on_partial_memo_score(catalog, tmp_path, monkeypatch):
    monkeypatch.setattr(auto, "_calibrate", lambda *_: ("lite", "standard", 1))
    monkeypatch.setattr(LocalChat, "__call__", lambda *_: '{"장소":"솔마루"}')
    chat = LocalChat.auto(cache=False)
    view = LocalTask(("장소",)).propose("장소는 솔마루", model=chat).preview()
    assert view["ok"] and view["autoWarning"]
    assert view["autoModel"]["memoMatches"] == 1
    assert "autoWarning" not in LocalTask(("장소",)).propose({"장소": "솔마루"}, model=chat).preview()
