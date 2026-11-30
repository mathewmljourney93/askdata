"""Model clients. All expose complete(system, messages) -> ModelResult."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable, Protocol

import httpx


@dataclass
class ModelResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class ModelClient(Protocol):
    name: str

    def complete(self, system: str, messages: list[dict]) -> ModelResult: ...


class OllamaClient:
    def __init__(self, model: str, url: str | None = None, timeout: float = 300):
        self.model = model
        self.name = f"ollama:{model}"
        self.url = (url or os.getenv("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.timeout = timeout

    def complete(self, system, messages):
        payload = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": 0},
            "messages": [{"role": "system", "content": system}, *messages],
        }
        r = httpx.post(f"{self.url}/api/chat", json=payload, timeout=self.timeout)
        r.raise_for_status()
        d = r.json()
        return ModelResult(d["message"]["content"], d.get("prompt_eval_count", 0), d.get("eval_count", 0))


class AnthropicClient:
    """Used only when ANTHROPIC_API_KEY is set. Never called by tests."""

    def __init__(self, model: str, api_key: str | None = None, timeout: float = 120):
        key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        self._key, self.model, self.timeout = key, model, timeout
        self.name = f"anthropic:{model}"

    def complete(self, system, messages):
        r = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": self._key, "anthropic-version": "2023-06-01"},
            json={"model": self.model, "max_tokens": 1024, "temperature": 0, "system": system, "messages": messages},
            timeout=self.timeout,
        )
        r.raise_for_status()
        d = r.json()
        text = "".join(b.get("text", "") for b in d["content"] if b.get("type") == "text")
        u = d.get("usage", {})
        return ModelResult(text, u.get("input_tokens", 0), u.get("output_tokens", 0))


class OpenAIClient:
    """Used only when OPENAI_API_KEY is set. Never called by tests."""

    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None, timeout: float = 120):
        key = api_key or os.getenv("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY is not set")
        self._key, self.model, self.timeout = key, model, timeout
        self.base = (base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self.name = f"openai:{model}"

    def complete(self, system, messages):
        r = httpx.post(
            f"{self.base}/chat/completions",
            headers={"Authorization": f"Bearer {self._key}"},
            json={"model": self.model, "temperature": 0,
                  "messages": [{"role": "system", "content": system}, *messages]},
            timeout=self.timeout,
        )
        r.raise_for_status()
        d = r.json()
        u = d.get("usage", {})
        return ModelResult(d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0), u.get("completion_tokens", 0))


class StubModel:
    """Deterministic model for tests and dry runs.

    `responder(question, call_index, messages)` returns text. `call_index` counts calls for the
    current question (0 = first attempt), so tests can script failures followed by a fix.
    A plain list of strings is also accepted and replayed in order.
    """

    name = "stub"

    def __init__(self, responder: Callable[[str, int, list[dict]], str] | list[str] | None = None):
        self._list = list(responder) if isinstance(responder, list) else None
        self._fn = responder if callable(responder) else None
        self.calls = 0
        self._per_q: dict[str, int] = {}

    def complete(self, system, messages):
        question = messages[0]["content"]
        idx = self._per_q.get(question, 0)
        self._per_q[question] = idx + 1
        self.calls += 1
        if self._list is not None:
            text = self._list[min(self.calls - 1, len(self._list) - 1)]
        elif self._fn is not None:
            text = self._fn(question, idx, messages)
        else:
            text = "REFUSE: stub has no answer"
        return ModelResult(text, input_tokens=len(system.split()) + sum(len(m["content"].split()) for m in messages),
                           output_tokens=len(text.split()))


def build_model(backend: str, model: str) -> ModelClient:
    if backend == "ollama":
        return OllamaClient(model)
    if backend == "anthropic":
        return AnthropicClient(model)
    if backend == "openai":
        return OpenAIClient(model)
    raise ValueError(f"unknown backend {backend!r}")
