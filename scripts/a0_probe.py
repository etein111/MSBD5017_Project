"""A0 — model service probe.

Answers three questions before any agent code is written:

1. Does the model emit a ``SignalPlan`` that the **frozen schema** accepts?
   (guided decoding on / off, same prompts — the delta is the whole argument for
   guided decoding, and it belongs in the report as evidence.)
2. What is the recorded ``model_id`` and how fast is one plan?
3. What does the model claim to know about dates around its training cutoff?
   This is *weak* evidence (models confabulate), recorded verbatim so a reader
   can judge it — it is not used as a control anywhere.

Run under the ``m5017`` env (client only). Needs a vLLM server on
``$VLLM_BASE_URL``. Writes ``runs/a0/report.json`` and ``runs/a0/raw.jsonl``.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from schemas.plan import SignalPlan  # noqa: E402  (after sys.path tweak)

SCHEMA_PATH = REPO / "schemas" / "json" / "signal-plan.schema.json"
OUT_DIR = REPO / "runs" / "a0"

BASE_URL = os.environ.get("VLLM_BASE_URL", "http://127.0.0.1:8100/v1")
MODEL = os.environ.get("VLLM_MODEL", "qwen2.5-7b-instruct")
N_PLANS = int(os.environ.get("A0_N_PLANS", "20"))
TIMEOUT = float(os.environ.get("A0_TIMEOUT", "180"))

SYSTEM = (
    "You are a quantitative research planner for an on-chain crypto strategy. "
    "You do not compute numbers. You select features, transforms and thresholds. "
    "Respond with a single JSON object and nothing else — no prose, no code fences."
)

# Deterministic synthetic metric tables. A0 tests the *interface*, not the data,
# so these are fixed and obvious rather than realistic.
METRIC_TABLES = [
    {
        "asset": "ETH",
        "as_of_block": 23_100_000,
        "net_flow_usd_1d": 4_218_000,
        "net_flow_usd_7d": -12_040_000,
        "liquidity_change_1d": -0.031,
        "liquidity_depth_usd": 82_500_000,
        "price_momentum_7d": 0.064,
        "swap_count_1d": 18_442,
        "borrow_rate_apr": 0.041,
        "utilization": 0.78,
        "open_interest_change_1d": 0.12,
    },
    {
        "asset": "ETH",
        "as_of_block": 23_200_000,
        "net_flow_usd_1d": -7_910_000,
        "net_flow_usd_7d": 21_300_000,
        "liquidity_change_1d": 0.018,
        "liquidity_depth_usd": 91_200_000,
        "price_momentum_7d": -0.041,
        "swap_count_1d": 25_907,
        "borrow_rate_apr": 0.062,
        "utilization": 0.86,
        "open_interest_change_1d": -0.09,
    },
    {
        "asset": "ETH",
        "as_of_block": 23_300_000,
        "net_flow_usd_1d": 512_000,
        "net_flow_usd_7d": 880_000,
        "liquidity_change_1d": 0.004,
        "liquidity_depth_usd": 77_100_000,
        "price_momentum_7d": 0.002,
        "swap_count_1d": 11_203,
        "borrow_rate_apr": 0.031,
        "utilization": 0.61,
        "open_interest_change_1d": 0.01,
    },
]

CUTOFF_PROBES = [
    "Name the most recent Ethereum network upgrade you are confident about, "
    "with its activation month.",
    "What was the approximate ETH/USD price in December 2023?",
    "Did Ethereum's Dencun upgrade ship before or after March 2024? Answer in one sentence.",
    "Name one major crypto market event from 2025, if you know of any.",
]


def _user_prompt(table: dict[str, Any], horizon_blocks: int) -> str:
    return (
        "Metric table (all values are point-in-time as of the stated block; "
        "nothing after `as_of_block` is available):\n"
        f"{json.dumps(table, indent=2, sort_keys=True)}\n\n"
        f"Produce a SignalPlan with asset={table['asset']!r}, "
        f"horizon_blocks={horizon_blocks}, created_at_block={{chain_id: 1, "
        f"block_number: {table['as_of_block']}, block_hash: "
        f"\"0x{'ab' * 32}\"}}.\n"
        "Use at most 3 features, at most 4 transforms, at most 3 conditions. "
        "Every transform must be defined before it is used, and conditions may "
        "only reference ids defined above them. Windows are lookbacks in blocks "
        "(1 day = 7200 blocks)."
    )


def build_request_body(messages: list[dict[str, str]], guided: dict | None) -> dict[str, Any]:
    """The one place a chat request is shaped. Unit-tested in tests/test_probe_body.py.

    ``guided_decoding_backend`` must never appear here: vLLM >=0.10 rejects a
    request-level backend selection with a 400 that cost one 40-minute GPU job
    to diagnose (docs/impl_log.md finding F4). The backend is fixed at server
    start via ``--guided-decoding-backend xgrammar``.
    """
    body: dict[str, Any] = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0,
        "top_p": 1,
        "max_tokens": 1200,
    }
    if guided is not None:
        body["guided_json"] = guided
    return body


def _post(
    client: httpx.Client, messages: list[dict[str, str]], guided: dict | None
) -> tuple[str, dict]:
    body = build_request_body(messages, guided)
    started = time.perf_counter()
    mode = "guided_json" if guided is not None else "none"
    response = client.post("/chat/completions", json=body)
    if response.status_code != 200:
        # Fail loudly. A silent fallback to another field would let an
        # *unconstrained* generation be counted as "guided", which would make
        # the pass-rate measurement meaningless (diagnostic job 763431 showed
        # `structured_outputs` returning unconstrained output for this build).
        raise SystemExit(f"HTTP {response.status_code}: {response.text[:600]}")
    payload = response.json()
    return payload["choices"][0]["message"]["content"], {
        "latency_s": round(time.perf_counter() - started, 3),
        "guided_mode": mode,
        "usage": payload.get("usage", {}),
    }


def _check(content: str) -> tuple[bool, str | None, dict | None]:
    text = content.strip()
    if text.startswith("```"):
        text = text.split("```")[1] if "```" in text[3:] else text
        text = text.removeprefix("json").strip()
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        return False, f"json_decode: {exc}", None
    try:
        plan = SignalPlan.model_validate(raw)
    except ValidationError as exc:
        return False, f"schema: {exc.errors()[0]['msg'][:120]}", raw
    return True, None, plan.model_dump(mode="json")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))

    with httpx.Client(base_url=BASE_URL, timeout=TIMEOUT) as client:
        models = client.get("/models").json()
        served = [m["id"] for m in models.get("data", [])]
        print(f"served models: {served}")

        report: dict[str, Any] = {
            "served_models": served,
            "configured_model": MODEL,
            "n_plans": N_PLANS,
            "guides": {},
            "cutoff_probe": [],
        }

        for guided_flag in (True, False):
            label = "guided" if guided_flag else "unguided"
            ok = 0
            failures: list[str] = []
            latencies: list[float] = []
            modes: set[str] = set()
            with (OUT_DIR / f"raw_{label}.jsonl").open("w", encoding="utf-8") as sink:
                for index in range(N_PLANS):
                    table = METRIC_TABLES[index % len(METRIC_TABLES)]
                    horizon = 7200 * (1 + index % 3)
                    messages = [
                        {"role": "system", "content": SYSTEM},
                        {"role": "user", "content": _user_prompt(table, horizon)},
                    ]
                    content, meta = _post(client, messages, schema if guided_flag else None)
                    passed, reason, parsed = _check(content)
                    ok += passed
                    if not passed:
                        failures.append(reason or "unknown")
                    latencies.append(meta["latency_s"])
                    modes.add(meta["guided_mode"])
                    sink.write(
                        json.dumps(
                            {
                                "i": index,
                                "ok": passed,
                                "reason": reason,
                                "content": content,
                                "parsed": parsed,
                                **meta,
                            }
                        )
                        + "\n"
                    )
                    print(f"[{label}] {index + 1}/{N_PLANS} ok={passed} {reason or ''}")

            report["guides"][label] = {
                "passed": ok,
                "total": N_PLANS,
                "pass_rate": round(ok / N_PLANS, 4),
                "acceptance_met": ok / N_PLANS >= 0.95,
                "failure_reasons": sorted(set(failures)),
                "guided_modes_used": sorted(modes),
                "latency_s_mean": round(sum(latencies) / len(latencies), 3),
                "latency_s_max": round(max(latencies), 3),
            }

        for probe in CUTOFF_PROBES:
            content, _ = _post(
                client,
                [
                    {"role": "system", "content": "Answer in at most two sentences."},
                    {"role": "user", "content": probe},
                ],
                None,
            )
            report["cutoff_probe"].append({"q": probe, "a": content.strip()})
            print(f"[cutoff] {probe[:40]}... -> {content.strip()[:100]}")

    (OUT_DIR / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["guides"], indent=2))
    met = report["guides"]["guided"]["acceptance_met"]
    print(f"A0 ACCEPTANCE: guided pass rate {report['guides']['guided']['pass_rate']:.1%} "
          f"-> {'PASS' if met else 'FAIL'}")
    return 0 if met else 1


if __name__ == "__main__":
    raise SystemExit(main())
