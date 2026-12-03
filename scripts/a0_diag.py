"""A0 diagnostic — isolate why guided decoding returns 400.

The schema compiles fine under bare xgrammar on CPU, so the failure is either
(a) the request field shape this vLLM build accepts, or (b) a schema construct
that compiles standalone but not with the model's tokenizer.

Each probe prints the HTTP status and the server's error body, so the next
iteration is driven by what the server actually says instead of by guessing.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8100/v1"
MODEL = "qwen2.5-7b-instruct"

FULL_SCHEMA = json.loads((REPO / "schemas" / "json" / "signal-plan.schema.json").read_text("utf-8"))

TRIVIAL = {
    "type": "object",
    "properties": {"a": {"type": "string"}},
    "required": ["a"],
    "additionalProperties": False,
}


def _strip_patterns(node):
    """Recursively drop `pattern` — a cheap way to test regex support."""
    if isinstance(node, dict):
        return {k: _strip_patterns(v) for k, v in node.items() if k != "pattern"}
    if isinstance(node, list):
        return [_strip_patterns(v) for v in node]
    return node


NO_PATTERN = _strip_patterns(FULL_SCHEMA)

MESSAGES = [
    {"role": "system", "content": "Reply with JSON only."},
    {"role": "user", "content": "Emit {\"a\":\"x\"}."},
]

PROBES = [
    ("trivial/guided_json", {"guided_json": TRIVIAL}),
    ("trivial/structured_outputs", {"structured_outputs": {"json": TRIVIAL}}),
    ("full/guided_json", {"guided_json": FULL_SCHEMA}),
    (
        "full/guided_json+backend",
        {"guided_json": FULL_SCHEMA, "guided_decoding_backend": "xgrammar"},
    ),
    ("full/structured_outputs", {"structured_outputs": {"json": FULL_SCHEMA}}),
    ("full_nopattern/guided_json", {"guided_json": NO_PATTERN}),
]


def main() -> int:
    with httpx.Client(base_url=BASE_URL, timeout=180) as client:
        for name, extra in PROBES:
            body = {
                "model": MODEL,
                "messages": MESSAGES,
                "temperature": 0,
                "max_tokens": 400,
                **extra,
            }
            try:
                response = client.post("/chat/completions", json=body)
            except Exception as exc:  # noqa: BLE001 - diagnostic: report anything
                print(f"[{name}] EXCEPTION {type(exc).__name__}: {exc}")
                continue
            snippet = response.text[:1200].replace("\n", " ")
            print(f"[{name}] status={response.status_code} body={snippet}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
