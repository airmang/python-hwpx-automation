# SPDX-License-Identifier: Apache-2.0
"""Optional standard-library chat callback. Explicit discovery. No downloads, proxy or redirects."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ._local_input import ProfiledModel, Stop, text

# Model aliases are separate from API protocols. No "first available" fallback.
# name -> (server model id, protocol, free-text strategy, header strategy)
_PRESETS = {
    "e2b": ("gemma4:e2b", "ollama", "lite", "lite"),
    "e4b": ("gemma4:e4b", "ollama", "lite", "standard"),
}


@dataclass(frozen=True)
class LocalChat(ProfiledModel):
    """Connect only to a trusted model server on 127.0.0.1.

    The server must have this model installed and support JSON Schema. Choose
    'ollama' or the OpenAI-compatible 'openai' protocol (default port 8080). The optional thinking
    mode requires server and model support. Allocate enough max_tokens for
    both inference and the final answer. Only the final answer is returned.
    The caller is responsible for configuring a genuinely local model/backend.
    Constructing this object does no I/O. No credentials or file tools are used.
    """

    model: str
    api: str = "ollama"
    port: int | None = None
    context: int = 4096
    max_tokens: int = 800
    timeout: float = 180.0
    cpu_only: bool = False
    thinking: bool = False
    require_model_id: bool = False
    reasoning_effort: str | None = None

    _selected: tuple[str, str] | None = field(default=None, repr=False)
    memo_matches: int | None = field(default=None, compare=False)
    calibration: str | None = field(default=None, compare=False, repr=False)

    def calibration_info(self) -> dict[str, Any] | None:
        """Return the selected model and synthetic score without document data."""
        if self.calibration is None:
            return None
        return {"model": self.model, "api": self.api, "calibration": self.calibration,
                "memoMatches": self.memo_matches, "memoProfile": self.profiles[0],
                "headerProfile": self.profiles[1]}

    @classmethod
    def discover(cls, *, api: str | None = None, port: int | None = None) -> tuple[LocalChat, ...]:
        """List local chat candidates without generating text or loading weights.

        Without arguments the default ports are read: an OpenAI-compatible
        server on 8080 and Ollama on 11434. A server on another port needs
        both api and port.
        """
        _check_endpoint(api, port)
        return tuple(chat for chat, _ in _candidates(cls, api, None, port))

    @classmethod
    def auto(
        cls, model: str | None = None, *, api: str | None = None, port: int | None = None,
        refresh: bool = False, cache: bool = True, workdir: str | Path = ".",
    ) -> LocalChat:
        """Opt in to local discovery and calibration on synthetic HWPX tasks.

        Prefer a loaded model of the OpenAI-compatible server, then smaller
        installed Ollama models. A server on another port needs api and port. A named
        model must match exactly. Never switch models after a failed probe.
        Use a writable workdir within the configured document workspace.
        """
        if model is not None and not text(model):
            raise ValueError("모델 이름과 서버 종류를 확인하세요.")
        _check_endpoint(api, port)
        options = [(chat, identity) for chat, identity in _candidates(cls, api, model, port)
                   if model is None or chat.model == model]
        if not options:
            raise ValueError("사용할 로컬 대화 모델이 없습니다. 서버와 설치된 모델 이름을 확인하세요.")
        if model is not None and len(options) != 1:
            raise ValueError("같은 이름이 여러 서버에 있습니다. api를 지정하세요.")
        chat, identity = options[0]
        key = _cache_path(chat, identity) if cache and identity else None
        if key is not None and not refresh:
            profiles = _cached(key)
            if profiles:
                return replace(chat, _selected=profiles[:2], memo_matches=profiles[2], calibration="cached")
        profiles = _calibrate(chat, Path(workdir))
        state = "measured"
        if key is not None:
            try:
                _remember(key, profiles)
            except OSError:
                state = "uncached"
        return replace(chat, _selected=profiles[:2], memo_matches=profiles[2], calibration=state)

    @staticmethod
    def presets() -> tuple[str, ...]:
        """Available configurations. Does not check which models are installed."""
        return tuple(_PRESETS)

    @classmethod
    def preset(
        cls, name: str, *, thinking: bool = False, port: int | None = None, timeout: float = 180.0,
    ) -> LocalChat:
        """Configure an explicit local model without connecting or loading it.

        The presets name public Ollama models and use CPU-only Ollama. A
        different ID in the response stops the proposal. Use the regular
        constructor, or auto(), for any other model or server.
        """
        if not isinstance(name, str) or name not in _PRESETS:
            raise ValueError("choose a named LocalChat preset")
        model, api, _, _ = _PRESETS[name]
        if type(thinking) is not bool:
            raise ValueError("thinking must be a boolean")
        return cls(model, api=api, port=port, timeout=timeout, thinking=thinking, cpu_only=api == "ollama",
                   max_tokens=1536 if thinking else 800, require_model_id=True)

    @property
    def profiles(self) -> tuple[str, str]:
        """Recommended (memo, header) strategies for the selected local model."""
        if self._selected is not None:
            return self._selected
        for model, api, memo, header in _PRESETS.values():
            if self.model == model and self.api == api:
                return memo, header
        return "lite", "standard"

    def __post_init__(self) -> None:
        if (
            not text(self.model) or self.api not in ("ollama", "openai")
            or (self.port is not None and (type(self.port) is not int or not 0 < self.port < 65536))
            or type(self.context) is not int or type(self.max_tokens) is not int
            or not 0 < self.max_tokens < self.context - 128
            or not 0 < self.timeout < float("inf")
            or type(self.thinking) is not bool or type(self.require_model_id) is not bool
            or (self.reasoning_effort is not None and (
                self.reasoning_effort != "low" or self.api != "openai" or not self.thinking
            ))
            or type(self.cpu_only) is not bool or (self.api != "ollama" and self.cpu_only)
        ):
            raise ValueError("invalid local chat settings")

    def _body(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        # A conservative UTF-8 budget prevents the local server silently
        # truncating the beginning (including the list of permitted targets).
        intent = schema.get("properties") == {"수정": {"type": "boolean"}}
        # A small cap is sufficient only when the server generates the decision directly.
        cap = min(56, self.max_tokens) if intent and not self.thinking else self.max_tokens
        if len(prompt.encode("utf-8")) + cap + 128 > self.context:
            raise Stop("CONTEXT_LIMIT", "메모를 줄이거나 모델의 문맥 한도를 확인해 주세요.")
        body: dict[str, Any] = {
            "model": self.model, "stream": False,
            "messages": [{"role": "user", "content": prompt}],
        }
        # For a generic JSON object there is no column grammar to encode.
        # The host checks the complete object after generation in either mode.
        generic = schema == {"type": "object"}
        if self.api == "ollama":
            options = {"num_ctx": self.context, "num_predict": cap,
                       "temperature": 0.0, "seed": 2718}
            if self.cpu_only:
                options["num_gpu"] = 0
            body.update(think=self.thinking, format="json" if generic else schema, options=options)
        else:
            body.update(
                temperature=0.0, seed=2718, max_tokens=cap,
                chat_template_kwargs={"enable_thinking": self.thinking},
                response_format={"type": "json_object"} if generic else {
                    "type": "json_schema", "json_schema": {"name": "answer", "schema": schema},
                },
            )
            if self.reasoning_effort is not None:
                body["reasoning_effort"] = self.reasoning_effort
        return body

    def __call__(self, prompt: str, schema: dict[str, Any]) -> str:
        """Require a complete, unambiguous reply. Never execute a tool call."""
        from http.client import HTTPConnection, HTTPException

        from ._local_edit import _unique_keys

        data = json.dumps(self._body(prompt, schema), ensure_ascii=False).encode("utf-8")
        port, path = (11434, "/api/chat") if self.api == "ollama" else (8080, "/v1/chat/completions")
        connection = HTTPConnection("127.0.0.1", self.port or port, timeout=self.timeout)
        limit = 1024 * 1024
        try:
            connection.request("POST", path, body=data, headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise Stop("MODEL_HTTP", f"로컬 모델 요청이 실패했습니다. HTTP {response.status}")
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise Stop("MODEL_RESPONSE", "로컬 모델의 응답이 너무 깁니다.")
        except (OSError, HTTPException) as exc:
            raise Stop("MODEL_UNAVAILABLE", "로컬 모델의 실행 상태와 포트를 확인해 주세요.") from exc
        finally:
            connection.close()
        try:
            result = json.loads(raw, object_pairs_hook=_unique_keys)
            if not isinstance(result, dict):
                raise TypeError("expected a response object")
            if self.api == "ollama":
                complete = result["done"] is True and result["done_reason"] == "stop"
                message = result["message"]
            else:
                (choice,) = result["choices"]
                complete = choice["finish_reason"] == "stop"
                message = choice["message"]
            content = message["content"]
            valid = isinstance(content, str) and not message.get("tool_calls") and not message.get("refusal")
        except (TypeError, KeyError, ValueError, RecursionError) as exc:
            raise Stop("INVALID_REPLY", "로컬 모델 응답 형식을 확인해 주세요.") from exc
        if self.require_model_id and result.get("model") != self.model:
            raise Stop("MODEL_MISMATCH", "선택한 모델과 응답한 모델 이름이 다릅니다. 로컬 서버 설정을 확인해 주세요.")
        if not complete or not valid:
            raise Stop("INCOMPLETE_REPLY", "완료된 응답을 받지 못했습니다. 일부만 적용할 수 없습니다.")
        return content


_STRATEGIES = ("lite", "standard", "compare")


def _metadata(port: int, route: str, model: str | None = None) -> dict[str, Any]:
    """Bound the metadata exchange. Neither proxies nor redirects are used."""
    from http.client import HTTPConnection, HTTPException

    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        body = json.dumps({"model": model}).encode() if model else None
        conn.request("POST" if model else "GET", route, body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return {}
        raw = response.read(1048577)
        if len(raw) > 1048576:
            return {}
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except (OSError, HTTPException, ValueError, RecursionError):
        return {}
    finally:
        conn.close()


def _check_endpoint(api: str | None, port: int | None) -> None:
    if api not in (None, "openai", "ollama"):
        raise ValueError("모델 이름과 서버 종류를 확인하세요.")
    if port is not None and (api is None or type(port) is not int or not 0 < port < 65536):
        raise ValueError("포트를 지정할 때는 서버 종류(api)도 함께 지정하세요.")


def _candidates(
    cls: type[LocalChat], api: str | None = None, target: str | None = None, custom_port: int | None = None,
) -> list[tuple[LocalChat, str]]:
    items: list[tuple[int, int, str, LocalChat, str]] = []
    seen = set()
    for backend, port, route, key in (
        ("openai", 8080, "/v1/models", "data"), ("ollama", 11434, "/api/tags", "models"),
    ):
        if api and api != backend:
            continue
        if custom_port is not None:
            port = custom_port
        models = _metadata(port, route).get(key)
        if not isinstance(models, list):
            continue
        for item in models:
            if not isinstance(item, dict):
                continue
            name = item.get("id" if backend == "openai" else "name")
            if not isinstance(name, str) or not name.isprintable() or not name.strip() or (backend, name) in seen:
                continue
            if target is not None and name != target:
                continue
            if backend == "ollama":
                if name.endswith((":cloud", "-cloud")) or item.get("remote_model") or item.get("remote_host"):
                    continue
                info = _metadata(port, "/api/show", name)
                capabilities = info.get("capabilities")
                if not isinstance(capabilities, list) or "completion" not in capabilities:
                    continue
                if info.get("remote_model") or info.get("remote_host"):
                    continue
                identity = item.get("digest")
                size = item.get("size")
                if type(size) is not int or size <= 0:
                    size = 2**63
            else:
                status = item.get("status")
                if status is not None and (not isinstance(status, dict) or status.get("value") != "loaded"):
                    continue
                arch = item.get("architecture")
                if isinstance(arch, dict) and (not isinstance(arch.get("output_modalities"), list)
                                               or "text" not in arch["output_modalities"]):
                    continue
                if "embed" in name.lower() or "rerank" in name.lower():
                    continue
                identity = item.get("created")
                size = 0
            seen.add((backend, name))
            chat = cls(name, api=backend, port=custom_port, require_model_id=True, cpu_only=backend == "ollama")
            items.append((int(backend == "ollama"), size, name, chat, str(identity or "")))
    return [(chat, identity) for _, _, _, chat, identity in sorted(items)]


def _cache_path(chat: LocalChat, identity: str) -> Path:
    from hashlib import sha256

    spec = json.dumps(["local-task-v2", chat.api, chat.port, chat.model, identity, chat.context, chat.max_tokens])
    return Path.home() / ".cache" / "hwpx-automation" / (sha256(spec.encode()).hexdigest() + ".json")


def _cached(path: Path) -> tuple[str, str, int] | None:
    import time

    try:
        if not 0 <= time.time() - path.stat().st_mtime < 7 * 86400:
            return None
        with path.open("rb") as stream:
            pair = json.loads(stream.read(256))
        if (isinstance(pair, list) and len(pair) == 3 and all(x in _STRATEGIES for x in pair[:2])
                and type(pair[2]) is int and pair[2] in (1, 2)):
            return pair[0], pair[1], pair[2]
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _remember(path: Path, profiles: tuple[str, str, int]) -> None:
    import tempfile

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        stage = Path(temp) / "choice.json"
        stage.write_text(json.dumps(profiles), encoding="utf-8")
        stage.replace(path)


def _calibrate(chat: LocalChat, root: Path) -> tuple[str, str, int]:
    """Choose two strategies using synthetic copies. Never pass real inputs to the probes."""
    import tempfile
    import time

    from ._local_task import LocalTask

    task = LocalTask(("행사명", "장소", "시각"), title="행사 준비")
    expected = {"행사명": "별빛 낭독회", "장소": "솔마루"}
    cases = (
        ("행사명은 ‘별빛 낭독회’, 장소는 ‘솔마루’입니다.", expected),
        ("노을관에서 오후 3시에 열립니다.", {"장소": "노을관", "시각": "오후 3시"}),
        ({"행사 이름": "별빛 낭독회", "개최 장소": "솔마루"}, expected),
        ({"냉장고 소비전력": "105W"}, None),
    )
    scores: list[list[tuple[int, int, float, str]]] = [[], []]
    with tempfile.TemporaryDirectory(dir=root) as work:
        for strategy in _STRATEGIES:
            for group in (0, 1):
                start = time.monotonic()
                hits = wrong = 0
                for idx in (2 * group, 2 * group + 1):
                    source, gold = cases[idx]
                    draft = task.propose(source, model=chat, profile=strategy)
                    view = draft.preview()
                    if not draft.ok:
                        code = view["error"]["code"]
                        if code in ("MODEL_UNAVAILABLE", "MODEL_MISMATCH"):
                            raise Stop(code, view["error"]["message"])
                        if gold is None and code not in ("UNRESOLVED", "UNVERIFIED"):
                            wrong += 1
                        continue
                    if gold is None or view["values"] != gold or view["tables"]:
                        wrong += 1
                        continue
                    out = Path(work) / f"{strategy}-{idx}.hwpx"
                    if not draft.save_copy(out, review_id=view["reviewId"])["ok"]:
                        raise ValueError("시험용 HWPX 사본을 검증할 수 없습니다.")
                    hits += 1
                if hits and (group == 0 or not wrong):
                    scores[group].append((-hits, wrong, time.monotonic() - start, strategy))
    if not all(scores):
        raise ValueError("시험에서 신뢰할 수 있는 설정을 찾지 못했습니다. 모델을 직접 선택하거나 값을 확인해 입력하세요.")
    memo = min(scores[0])
    return memo[-1], min(scores[1])[-1], -memo[0]
