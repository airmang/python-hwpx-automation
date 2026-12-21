# SPDX-License-Identifier: Apache-2.0
"""Optional standard-library chat callback. No discovery, downloads, proxy or redirects."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from ._local_input import Stop, text

# Model aliases are separate from API protocols. No "first available" fallback.
# name -> (server model id, protocol, free-text strategy, header strategy)
_PRESETS = {
    "mistral": ("nemochonk-ultra", "strata", "compare", "compare"),
    "e2b": ("gemma4:e2b", "ollama", "lite", "lite"),
    "e4b": ("gemma4:e4b", "ollama", "lite", "standard"),
    "qwen4": ("qwen4-35b-a3b-balanced", "strata", "compare", "compare"),
}


@dataclass(frozen=True)
class LocalChat:
    """Connect only to a trusted model server on 127.0.0.1.

    The server must have this model installed and support JSON Schema. Choose
    'ollama' or the OpenAI-compatible 'strata' protocol. The optional thinking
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

    @staticmethod
    def presets() -> tuple[str, ...]:
        """Available configurations. Does not check which models are installed."""
        return tuple(_PRESETS)

    @classmethod
    def preset(
        cls, name: str, *, thinking: bool = False, reasoning_effort: str | None = None,
        port: int | None = None, timeout: float = 180.0,
    ) -> LocalChat:
        """Configure an explicit local model without connecting or loading it.

        The Gemma presets use CPU-only Ollama. Strata presets are addressed
        by their exact local model IDs. A different ID in the response stops
        the proposal. Use the regular constructor for other server aliases.
        For Mistral, reasoning_effort="low" enables thinking with a shared
        2048-token output budget for reasoning and the final JSON.
        """
        if not isinstance(name, str) or name not in _PRESETS:
            raise ValueError("choose a named LocalChat preset")
        model, api, _, _ = _PRESETS[name]
        if type(thinking) is not bool:
            raise ValueError("thinking must be a boolean")
        if reasoning_effort is not None:
            if name != "mistral" or reasoning_effort != "low":
                raise ValueError('only the Mistral preset supports reasoning_effort="low"')
            thinking = True
        output = (3072 if api == "strata" else 1536) if thinking else 800
        return cls(model, api=api, port=port, timeout=timeout, thinking=thinking, cpu_only=api == "ollama",
                   context=8192 if thinking and api == "strata" else 4096,
                   max_tokens=2048 if reasoning_effort else output,
                   require_model_id=True, reasoning_effort=reasoning_effort)

    @property
    def profiles(self) -> tuple[str, str]:
        """Recommended (memo, header) strategies for the selected local model."""
        for model, api, memo, header in _PRESETS.values():
            if self.model == model and self.api == api:
                return memo, header
        return "lite", "standard"

    def __post_init__(self) -> None:
        if (
            not text(self.model) or self.api not in ("ollama", "strata")
            or (self.port is not None and (type(self.port) is not int or not 0 < self.port < 65536))
            or type(self.context) is not int or type(self.max_tokens) is not int
            or not 0 < self.max_tokens < self.context - 128
            or not 0 < self.timeout < float("inf")
            or type(self.thinking) is not bool or type(self.require_model_id) is not bool
            or (self.reasoning_effort is not None and (
                self.reasoning_effort != "low" or self.api != "strata" or not self.thinking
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
        port, path = (11434, "/api/chat") if self.api == "ollama" else (8090, "/v1/chat/completions")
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
