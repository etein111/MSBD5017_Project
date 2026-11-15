"""A0 acceptance: the model client's request shape and its failure modes.

The request shape is the part A0 spent GPU minutes learning (findings F4/F6), so
it is asserted on every run: guided JSON as a request field, temperature 0, no
request-level decoding backend. The failure modes matter for a different reason
— a 4xx retried three times is three wasted calls against a hard GPU budget.
"""

from __future__ import annotations

import json

import httpx
import pytest

from agent.llm import ModelError, VLLMCaller, build_body


def _caller(handler, *, retries: int = 0) -> VLLMCaller:
    client = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://test/v1"
    )
    return VLLMCaller(client=client, retries=retries, backoff=0.0)


def _ok(content: str) -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"content": content}}]}
    )


def test_request_body_carries_guided_json_and_no_backend() -> None:
    schema = {"type": "object", "properties": {"x": {"type": "string"}}}
    body = build_body([{"role": "user", "content": "hi"}], schema, model="m", max_tokens=64)

    assert body["guided_json"] == schema
    assert body["temperature"] == 0
    assert body["top_p"] == 1
    assert body["max_tokens"] == 64
    assert "guided_decoding_backend" not in body


def test_unguided_call_omits_guided_json() -> None:
    body = build_body([{"role": "user", "content": "hi"}], None, model="m", max_tokens=64)
    assert "guided_json" not in body


def test_complete_returns_the_message_content() -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return _ok('{"template_id": "trend_follow"}')

    caller = _caller(handler)
    text = caller.complete([{"role": "user", "content": "hi"}], {"type": "object"})

    assert text == '{"template_id": "trend_follow"}'
    assert seen[0]["guided_json"] == {"type": "object"}


def test_a_client_error_is_not_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, text="bad schema")

    with pytest.raises(ModelError, match="HTTP 400"):
        _caller(handler, retries=3).complete([], None)
    assert calls == 1


def test_server_errors_are_retried_then_raised() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, text="busy")

    with pytest.raises(ModelError, match="HTTP 503"):
        _caller(handler, retries=2).complete([], None)
    assert calls == 3


def test_a_transient_failure_recovers() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(500, text="boom")
        return _ok("fine")

    assert _caller(handler, retries=1).complete([], None) == "fine"
    assert calls == 2


def test_a_malformed_payload_is_a_model_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(ModelError, match="malformed"):
        _caller(handler).complete([], None)
