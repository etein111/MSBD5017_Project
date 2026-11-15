"""A0 — the model client: one guided completion against a vLLM server.

The planner never talks HTTP itself; ``agent.profiles.runner.ModelCaller`` is the
seam. This is the production implementation of that seam, kept to the request
shape A4/A6 validated:

* ``temperature: 0`` and ``top_p: 1`` — a decision must not vary between reruns;
* ``guided_json`` is a *request field*; a request-level
  ``guided_decoding_backend`` is rejected by vLLM ≥ 0.10 (finding F4);
* retries cover transport faults and 5xx only. A 4xx is a configuration error
  (bad schema, bad model name) and retrying it would just burn the GPU budget
  A0 already spent learning that lesson.
"""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

__all__ = ["ModelError", "VLLMCaller"]


class ModelError(RuntimeError):
    """The server answered, but not with a usable completion."""


class VLLMCaller:
    """``ModelCaller`` over vLLM's OpenAI-compatible ``/chat/completions``."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        model: str | None = None,
        max_tokens: int = 1200,
        timeout: float = 180.0,
        retries: int = 2,
        backoff: float = 0.5,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (
            base_url or os.environ.get("VLLM_BASE_URL", "http://127.0.0.1:8100/v1")
        ).rstrip("/")
        self.model = model or os.environ.get("VLLM_MODEL", "qwen2.5-7b-instruct")
        self.max_tokens = max_tokens
        self.retries = retries
        self.backoff = backoff
        self._client = client or httpx.Client(base_url=self.base_url, timeout=timeout)

    def complete(
        self, messages: list[dict[str, str]], guided: dict[str, Any] | None
    ) -> str:
        body = build_body(messages, guided, model=self.model, max_tokens=self.max_tokens)
        last: ModelError | None = None
        for attempt in range(self.retries + 1):
            try:
                response = self._client.post("/chat/completions", json=body)
            except httpx.HTTPError as exc:
                last = ModelError(f"transport error: {exc}")
            else:
                if response.status_code == 200:
                    return _content(response)
                last = ModelError(
                    f"HTTP {response.status_code}: {response.text[:300]}"
                )
                if response.status_code < 500:
                    raise last  # configuration error: retrying cannot help
            if attempt < self.retries:
                time.sleep(self.backoff * (attempt + 1))
        raise last or ModelError("model call failed")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> VLLMCaller:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def build_body(
    messages: list[dict[str, str]],
    guided: dict[str, Any] | None,
    *,
    model: str,
    max_tokens: int,
) -> dict[str, Any]:
    """The one place a chat request is shaped.

    Exported so a preflight check can assert the field set without a server.
    """
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "top_p": 1,
        "max_tokens": max_tokens,
    }
    if guided is not None:
        body["guided_json"] = guided
    return body


def _content(response: httpx.Response) -> str:
    try:
        payload = response.json()
        return str(payload["choices"][0]["message"]["content"])
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ModelError(f"malformed completion payload: {exc}") from exc
