"""A4 — planner guided-decoding probe.

A0 measured the *SignalPlan* grammar (20/20 guided, 0/20 unguided). A4 changed
the model-facing grammar to ``planner-choice/1.0``, a much smaller object, so
the A0 number cannot be reused. This probe answers one question:

    when Qwen2.5-7B is asked the production planner prompt, how often does it
    emit a ``PlanChoice`` that both validates against the schema **and** builds
    a plan (threshold inside the template's range)?

Two numbers are reported separately because they fail for different reasons:

* **structural** — schema-valid. A failure here means the guided grammar or the
  server is misconfigured; it should be ~100%.
* **accepted** — schema-valid *and* ``build_plan`` succeeds. The range check
  cannot live in the grammar (xgrammar sees one Decimal pattern, not seven
  per-template intervals), which is exactly finding F5: guided decoding
  guarantees structure, not semantics. A non-zero gap here is the evidence for
  keeping post-generation validation.

Guided and unguided runs use the same prompts and tables so the delta remains
attributable to guided decoding. The tables are synthetic — this measures the
interface, not the data (same stance as A0).

Run under the ``m5017`` env with a vLLM server on ``$VLLM_BASE_URL``.
Writes ``runs/a4/report.json`` and ``runs/a4/raw_{guided,unguided}.jsonl``.
Use ``--dry-run`` to exercise everything that does not need a GPU.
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

from agent.metrics.definitions import WINDOWS  # noqa: E402
from agent.metrics.table import MetricsTable  # noqa: E402
from agent.planner import TEMPLATE_IDS, PlanChoice, build_messages, build_plan  # noqa: E402
from schemas.plan import BlockRef  # noqa: E402

SCHEMA_PATH = REPO / "schemas" / "json" / "planner-choice.schema.json"
OUT_DIR = REPO / "runs" / "a4"

BASE_URL = os.environ.get("VLLM_BASE_URL", "http://127.0.0.1:8100/v1")
MODEL = os.environ.get("VLLM_MODEL", "qwen2.5-7b-instruct")
N = int(os.environ.get("A4_N", "20"))
TIMEOUT = float(os.environ.get("A4_TIMEOUT", "180"))

#: 0.95 matches A0's structural acceptance bar, applied here to *accepted*.
ACCEPTANCE = 0.95

#: Three regimes so the model sees different signs and magnitudes: bullish
#: pressure, bearish outflow, and a quiet market. Values are fixed-point
#: integers at each metric's declared scale (agent/metrics/definitions.py).
_REGIMES = [
    {
        "as_of_block": 23_100_000,
        "spot_price": 2_000_000_000,
        "price_momentum": (20_000_000, 35_000_000),
        "dex_volume_usd": (9_000_000_000, 17_000_000_000),
        "liquidity_depth": 8_000_000_000,
        "net_flow_usd": (1_200_000_000, 2_000_000_000),
        "borrow_rate": 50_000_000,
        "liquidity_change": (10_000_000, 30_000_000),
        "net_flow_z": (1_200_000_000, 800_000_000),
        "volume_z": (1_500_000_000, 1_100_000_000),
    },
    {
        "as_of_block": 23_200_000,
        "spot_price": 1_850_000_000,
        "price_momentum": (-35_000_000, -60_000_000),
        "dex_volume_usd": (7_000_000_000, 13_000_000_000),
        "liquidity_depth": 6_500_000_000,
        "net_flow_usd": (-2_500_000_000, -4_000_000_000),
        "borrow_rate": 90_000_000,
        "liquidity_change": (-60_000_000, -100_000_000),
        "net_flow_z": (-1_500_000_000, -900_000_000),
        "volume_z": (1_300_000_000, 900_000_000),
    },
    {
        "as_of_block": 23_300_000,
        "spot_price": 1_980_000_000,
        "price_momentum": (1_000_000, -2_000_000),
        "dex_volume_usd": (2_000_000_000, 3_500_000_000),
        "liquidity_depth": 8_200_000_000,
        "net_flow_usd": (100_000_000, -50_000_000),
        "borrow_rate": 30_000_000,
        "liquidity_change": (0, 0),
        "net_flow_z": (200_000_000, 100_000_000),
        "volume_z": (-200_000_000, -100_000_000),
    },
]


def _table(regime: dict[str, Any]) -> MetricsTable:
    values: dict[tuple[str, int], tuple[int, ...]] = {
        ("spot_price", 0): (regime["spot_price"],),
        ("liquidity_depth", 0): (regime["liquidity_depth"],),
        ("borrow_rate", 0): (regime["borrow_rate"],),
    }
    for name in (
        "price_momentum",
        "dex_volume_usd",
        "net_flow_usd",
        "liquidity_change",
        "net_flow_z",
        "volume_z",
    ):
        for window, value in zip(WINDOWS, regime[name], strict=True):
            values[(name, window)] = (value,)
    return MetricsTable(
        asset="WETH",
        as_of_block=regime["as_of_block"],
        sample_blocks=(regime["as_of_block"],),
        interval=100,
        values=values,
    )


TABLES = [_table(regime) for regime in _REGIMES]


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text("utf-8"))


def build_request_body(messages: list[dict[str, str]], guided: dict | None) -> dict[str, Any]:
    """The one place a chat request is shaped (see F4: no request-level backend)."""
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


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1] if "```" in text[3:] else text
        text = text.removeprefix("json").strip()
    return text


def score(content: str, table: MetricsTable) -> tuple[str, str | None, dict[str, Any] | None]:
    """Return ``(stage, reason, payload)``.

    ``stage`` is one of ``json`` / ``schema`` / ``range`` / ``accepted``; the
    first three are failures, named after the check that rejected the answer.
    Only ``accepted`` means a ``SignalPlan`` was actually built.
    """
    try:
        raw = json.loads(_strip_fences(content))
    except json.JSONDecodeError as exc:
        return "json", f"json_decode: {exc}", None
    try:
        choice = PlanChoice.model_validate(raw)
    except ValidationError as exc:
        return "schema", f"schema: {exc.errors()[0]['msg'][:120]}", None
    block = BlockRef(chain_id=1, block_number=table.as_of_block, block_hash="0x" + "ab" * 32)
    try:
        plan = build_plan(
            choice,
            asset=table.asset,
            created_at_block=block,
            horizon_blocks=7200,
        )
    except ValueError as exc:
        return "range", f"range: {exc}", {"choice": choice.model_dump(mode="json")}
    return (
        "accepted",
        None,
        {"choice": choice.model_dump(mode="json"), "plan_hash": plan.plan_hash()},
    )


def _post(
    client: httpx.Client, messages: list[dict[str, str]], guided: dict | None
) -> tuple[str, float, dict[str, Any]]:
    body = build_request_body(messages, guided)
    started = time.perf_counter()
    response = client.post("/chat/completions", json=body)
    if response.status_code != 200:
        # Never fall back to an unconstrained field: that would count
        # unguided output as guided (the diagnostic mistake A0 already made).
        raise SystemExit(f"HTTP {response.status_code}: {response.text[:600]}")
    payload = response.json()
    choice = payload["choices"][0]
    meta = {
        "finish_reason": choice.get("finish_reason"),
        "usage": payload.get("usage", {}),
    }
    return choice["message"]["content"], time.perf_counter() - started, meta


def _run(client: httpx.Client, schema: dict | None, label: str) -> dict[str, Any]:
    stages = {"json": 0, "schema": 0, "range": 0, "accepted": 0}
    failures: list[str] = []
    latencies: list[float] = []
    templates: dict[str, int] = {}
    directions: dict[str, int] = {}
    thetas: list[str] = []
    finishes: dict[str, int] = {}
    out = OUT_DIR / f"raw_{label}.jsonl"
    with out.open("w", encoding="utf-8") as sink:
        for index in range(N):
            table = TABLES[index % len(TABLES)]
            messages = build_messages(table)
            content, latency, meta = _post(client, messages, schema)
            stage, reason, payload = score(content, table)
            stages[stage] += 1
            latencies.append(latency)
            finishes[str(meta["finish_reason"])] = finishes.get(str(meta["finish_reason"]), 0) + 1
            if reason:
                failures.append(reason)
            if payload:
                choice = payload["choice"]
                templates[choice["template_id"]] = templates.get(choice["template_id"], 0) + 1
                directions[choice["direction"]] = directions.get(choice["direction"], 0) + 1
                thetas.append(choice["theta"])
            sink.write(
                json.dumps(
                    {
                        "i": index,
                        "as_of_block": table.as_of_block,
                        "stage": stage,
                        "reason": reason,
                        "content": content,
                        "parsed": payload,
                        "latency_s": round(latency, 3),
                        **meta,
                    }
                )
                + "\n"
            )
            print(f"[{label}] {index + 1}/{N} {stage} {reason or ''}")

    accepted = stages["accepted"]
    structural = accepted + stages["range"]
    return {
        "total": N,
        "stages": stages,
        "structural": structural,
        "structural_rate": round(structural / N, 4),
        "accepted": accepted,
        "pass_rate": round(accepted / N, 4),
        "acceptance_met": accepted / N >= ACCEPTANCE,
        "failure_reasons": sorted(set(failures)),
        "template_counts": dict(sorted(templates.items())),
        "direction_counts": dict(sorted(directions.items())),
        "thetas": thetas,
        "finish_reasons": dict(sorted(finishes.items())),
        "latency_s_mean": round(sum(latencies) / len(latencies), 3),
        "latency_s_max": round(max(latencies), 3),
        "guided": schema is not None,
    }


def dry_run() -> int:
    """Everything except the network; used by ``scripts/preflight.py``."""
    schema = load_schema()
    body = build_request_body(build_messages(TABLES[0]), schema)
    assert "guided_decoding_backend" not in body, "F4: backend is server-side"
    assert body["guided_json"] == schema
    columns = {column.metric for table in TABLES for column in table.columns()}
    expected = 15
    assert len(columns) == 9, f"unexpected metric set: {columns}"
    assert sum(len(table.columns()) for table in TABLES) // len(TABLES) == expected
    for table in TABLES:
        text = "\n".join(message["content"] for message in build_messages(table))
        assert str(table.as_of_block) in text
        for template_id in TEMPLATE_IDS:
            assert template_id in text, f"{template_id} missing from prompt"
    print(f"dry-run ok: {len(TABLES)} tables, {len(TEMPLATE_IDS)} templates, N={N}")
    return 0


def main(argv: list[str] | None = None) -> int:
    if "--dry-run" in (argv if argv is not None else sys.argv[1:]):
        return dry_run()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    schema = load_schema()
    report: dict[str, Any] = {
        "schema": "planner-choice/1.0",
        "configured_model": MODEL,
        "n": N,
        "acceptance_rule": f"accepted / total >= {ACCEPTANCE}",
        "tables": [table.as_of_block for table in TABLES],
    }
    with httpx.Client(base_url=BASE_URL, timeout=TIMEOUT) as client:
        models = client.get("/models").json()
        report["served_models"] = [m["id"] for m in models.get("data", [])]
        print(f"served models: {report['served_models']}")
        report["guided"] = _run(client, schema, "guided")
        report["unguided"] = _run(client, None, "unguided")

    (OUT_DIR / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("guided", "unguided")}, indent=2))
    ok = report["guided"]["acceptance_met"]
    print(
        f"A4 ACCEPTANCE: guided structural {report['guided']['structural_rate']:.1%}, "
        f"accepted {report['guided']['pass_rate']:.1%} -> {'PASS' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
