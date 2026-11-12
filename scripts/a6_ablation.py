"""A6 precondition — planner prompt ablation.

The A4 probe measured the *interface* (guided 20/20 accepted). What it could not
measure is whether the planner's *choice* responds to the data: all 40 outputs
were ``confirmed_breakout``/BUY/0.02 regardless of whether the synthetic table
was bullish, bearish, or quiet. Before A6 claims the strategy selection reflects
the market, we need a prompt under which the choice actually varies with the
regime.

This script tests three single-factor prompt variants against the same three
synthetic regimes as A4, guided only (that is the production path):

* ``baseline``      — the frozen ``build_messages`` prompt. Reproduces the
  collapse so the other two have a control.
* ``no-default``    — the catalogue drops the ``default X`` clause. Hypothesis:
  the model latches onto ``confirmed_breakout``'s printed default ``0.02`` and
  that anchors both the template and the threshold.
* ``regime-first``  — the system and user prompts ask the model to *first* name
  the regime (bullish / bearish / quiet) and *then* pick the template whose
  trigger matches it. Hypothesis: the numbers are never made salient enough to
  drive a choice, so the model falls back to the last-listed template.

Each run reports the raw template/direction/theta distributions and a per-regime
cross-tab. A variant is a candidate A6 prompt if, for the same N, it shows
template or direction diversity and the bullish/bearish regimes separate (bullish
BUY, bearish SELL or a reversion template). The report is the evidence; this
script does not decide for you.

Run under ``m5017`` with a vLLM server on ``$VLLM_BASE_URL`` (same as a4_probe).
Writes ``runs/a6/ablation.json`` and ``runs/a6/raw_{variant}.jsonl``.
Use ``--dry-run`` to exercise everything that does not need a GPU.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))  # sibling import of a4_probe

from a4_probe import (  # noqa: E402
    TABLES,
    build_request_body,
    load_schema,
    score,
)

from agent.planner import TEMPLATES, render_metrics  # noqa: E402
from agent.planner.prompt import render_catalogue  # noqa: E402

OUT_DIR = REPO / "runs" / "a6"
SCHEMA_PATH = REPO / "schemas" / "json" / "planner-choice.schema.json"

BASE_URL = os.environ.get("VLLM_BASE_URL", "http://127.0.0.1:8100/v1")
MODEL = os.environ.get("VLLM_MODEL", "qwen2.5-7b-instruct")
N = int(os.environ.get("A6_N", "20"))
TIMEOUT = float(os.environ.get("A6_TIMEOUT", "180"))

#: as_of_block -> regime label, matching a4_probe._REGIMES ordering.
_REGIME_BY_BLOCK = {
    23_100_000: "bullish",
    23_200_000: "bearish",
    23_300_000: "quiet",
}

#: The A4 prompt (planner-prompt/1.0), frozen here so the ablation's control
#: stays a historical record after production moves to 1.1 (regime-v2). This
#: module must not drift when agent/planner/prompt.py changes.
_LEGACY_SYSTEM = (
    "You are a quantitative research agent trading a single crypto asset on a "
    "decentralised exchange. You do not compute numbers; you choose one strategy "
    "template, one direction and one threshold. All figures come from a "
    "point-in-time table that ends at the cutoff block; you cannot see anything "
    "after it. Answer with JSON only."
)


def _legacy_messages(table: Any) -> list[dict[str, str]]:
    """The planner-prompt/1.0 ``build_messages``, kept byte-for-byte."""
    user = "\n".join(
        [
            "Metrics at the cutoff:",
            "",
            render_metrics(table),
            "",
            "Templates:",
            "",
            render_catalogue(),
            "",
            "SELL uses the mirrored condition of the template; provide theta for the "
            "BUY side and it will be negated for SELL.",
            "",
            'Respond with JSON: {"template_id": ..., "direction": "BUY"|"SELL", '
            '"theta": "<decimal>", "reasoning_text": "<one or two sentences>"}',
        ]
    )
    return [
        {"role": "system", "content": _LEGACY_SYSTEM},
        {"role": "user", "content": user},
    ]


def _render_catalogue_no_default() -> str:
    """The A4 catalogue minus the ``default X`` clause (single-factor change)."""
    blocks = []
    for spec in TEMPLATES:
        buy = "; ".join(f"{c.lhs} {c.op} {c.rhs}" for c in spec.conditions)
        blocks.append(
            "\n".join(
                [
                    f"- {spec.id}: {spec.title}",
                    f"  {spec.description}",
                    f"  buy_when: {buy}",
                    f"  theta: {spec.theta_unit}, allowed [{spec.theta_min}, {spec.theta_max}]",
                ]
            )
        )
    return "\n".join(blocks)


def messages_baseline(table: Any) -> list[dict[str, str]]:
    return _legacy_messages(table)


def messages_no_default(table: Any) -> list[dict[str, str]]:
    user = "\n".join(
        [
            "Metrics at the cutoff:",
            "",
            render_metrics(table),
            "",
            "Templates:",
            "",
            _render_catalogue_no_default(),
            "",
            "SELL uses the mirrored condition of the template; provide theta for the "
            "BUY side and it will be negated for SELL.",
            "",
            'Respond with JSON: {"template_id": ..., "direction": "BUY"|"SELL", '
            '"theta": "<decimal>", "reasoning_text": "<one or two sentences>"}',
        ]
    )
    return [
        {"role": "system", "content": _LEGACY_SYSTEM},
        {"role": "user", "content": user},
    ]


_REGIME_SYSTEM = (
    "You are a quantitative research agent trading a single crypto asset on a "
    "decentralised exchange. You do not compute numbers; you choose one strategy "
    "template, one direction and one threshold. All figures come from a "
    "point-in-time table that ends at the cutoff block; you cannot see anything "
    "after it. First diagnose the regime, then choose the template whose trigger "
    "matches it. Answer with JSON only."
)


def messages_regime_first(table: Any) -> list[dict[str, str]]:
    user = "\n".join(
        [
            "Metrics at the cutoff:",
            "",
            render_metrics(table),
            "",
            "Templates:",
            "",
            render_catalogue(),
            "",
            "SELL uses the mirrored condition of the template; provide theta for the "
            "BUY side and it will be negated for SELL.",
            "",
            "In reasoning_text, first name the current regime in one phrase "
            "(bullish / bearish / quiet), then say why the chosen template fits it.",
            "",
            'Respond with JSON: {"template_id": ..., "direction": "BUY"|"SELL", '
            '"theta": "<decimal>", "reasoning_text": "<one or two sentences>"}',
        ]
    )
    return [
        {"role": "system", "content": _REGIME_SYSTEM},
        {"role": "user", "content": user},
    ]


_REGIME_SYSTEM_V2 = (
    "You are a quantitative research agent trading a single crypto asset on a "
    "decentralised exchange. You do not compute numbers; you choose one strategy "
    "template, one direction and one threshold. All figures come from a "
    "point-in-time table that ends at the cutoff block; you cannot see anything "
    "after it. First diagnose the regime, then choose the template whose trigger "
    "matches it. The threshold must stay inside the template's listed allowed "
    "range, even when the signal is weak. Answer with JSON only."
)


def messages_regime_v2(table: Any) -> list[dict[str, str]]:
    user = "\n".join(
        [
            "Metrics at the cutoff:",
            "",
            render_metrics(table),
            "",
            "Templates:",
            "",
            render_catalogue(),
            "",
            "SELL uses the mirrored condition of the template; provide theta for the "
            "BUY side and it will be negated for SELL.",
            "",
            "In reasoning_text, first name the current regime in one phrase "
            "(bullish / bearish / quiet), then say why the chosen template fits it.",
            "",
            "A quiet or sideways market does not force a tiny threshold: choose a "
            "theta inside the template's allowed range. If nothing is clearly "
            "bullish or bearish, a conservative valid theta that keeps the trigger "
            "dormant is fine.",
            "",
            'Respond with JSON: {"template_id": ..., "direction": "BUY"|"SELL", '
            '"theta": "<decimal>", "reasoning_text": "<one or two sentences>"}',
        ]
    )
    return [
        {"role": "system", "content": _REGIME_SYSTEM_V2},
        {"role": "user", "content": user},
    ]


VARIANTS: dict[str, tuple[Callable[[Any], list[dict[str, str]]], str]] = {
    "baseline": (messages_baseline, "frozen A4 prompt — reproduces the collapse"),
    "no-default": (
        messages_no_default,
        "catalogue drops the default X clause — tests default-value anchoring",
    ),
    "regime-first": (
        messages_regime_first,
        "diagnose the regime before choosing — tests salience of the numbers",
    ),
    "regime-v2": (
        messages_regime_v2,
        "regime-first plus an explicit allowed-range and quiet-market guidance",
    ),
}


def _post(
    client: httpx.Client, messages: list[dict[str, str]], schema: dict | None
) -> tuple[str, float, dict[str, Any]]:
    body = build_request_body(messages, schema)
    started = time.perf_counter()
    response = client.post("/chat/completions", json=body)
    if response.status_code != 200:
        raise SystemExit(f"HTTP {response.status_code}: {response.text[:600]}")
    payload = response.json()
    choice = payload["choices"][0]
    meta = {
        "finish_reason": choice.get("finish_reason"),
        "usage": payload.get("usage", {}),
    }
    return choice["message"]["content"], time.perf_counter() - started, meta


def _run(
    client: httpx.Client, schema: dict, builder: Callable[[Any], list[dict[str, str]]]
) -> dict[str, Any]:
    stages = {"json": 0, "schema": 0, "range": 0, "accepted": 0}
    templates: dict[str, int] = {}
    directions: dict[str, int] = {}
    thetas: list[str] = []
    by_regime: dict[str, dict[str, dict[str, int]]] = {}
    per_sample: list[dict[str, Any]] = []

    for index in range(N):
        table = TABLES[index % len(TABLES)]
        regime = _REGIME_BY_BLOCK[table.as_of_block]
        messages = builder(table)
        content, latency, meta = _post(client, messages, schema)
        stage, reason, payload = score(content, table)
        stages[stage] += 1

        template_id = direction = theta = None
        if payload:
            choice = payload["choice"]
            template_id = choice["template_id"]
            direction = choice["direction"]
            theta = choice["theta"]
            templates[template_id] = templates.get(template_id, 0) + 1
            directions[direction] = directions.get(direction, 0) + 1
            thetas.append(theta)
            reg = by_regime.setdefault(regime, {"template": {}, "direction": {}})
            reg["template"][template_id] = reg["template"].get(template_id, 0) + 1
            reg["direction"][direction] = reg["direction"].get(direction, 0) + 1

        per_sample.append(
            {
                "i": index,
                "regime": regime,
                "as_of_block": table.as_of_block,
                "stage": stage,
                "reason": reason,
                "template_id": template_id,
                "direction": direction,
                "theta": theta,
                "content": content,
                "latency_s": round(latency, 3),
                **meta,
            }
        )
        print(f"[{index + 1}/{N}] {regime:8s} {stage:9s} {template_id or '-'} {direction or '-'}")

    accepted = stages["accepted"]
    structural = accepted + stages["range"]
    distinct = {(sample["template_id"], sample["direction"]) for sample in per_sample}
    distinct.discard((None, None))
    return {
        "total": N,
        "stages": stages,
        "structural": structural,
        "structural_rate": round(structural / N, 4),
        "accepted": accepted,
        "pass_rate": round(accepted / N, 4),
        "distinct_choices": len(distinct),
        "template_counts": dict(sorted(templates.items())),
        "direction_counts": dict(sorted(directions.items())),
        "thetas": thetas,
        "by_regime": {
            k: by_regime.get(k, {"template": {}, "direction": {}})
            for k in sorted(_REGIME_BY_BLOCK.values())
        },
        "samples": per_sample,
    }


def dry_run() -> int:
    """Everything except the network; wired into ``scripts/preflight.py``."""
    schema = load_schema()
    for name, (builder, _) in VARIANTS.items():
        for table in TABLES:
            messages = builder(table)
            assert messages[0]["role"] == "system" and messages[1]["role"] == "user"
            text = "\n".join(m["content"] for m in messages)
            assert str(table.as_of_block) in text
            for template_id in (t.id for t in TEMPLATES):
                assert template_id in text, f"{template_id} missing from {name} prompt"
        if name == "no-default":
            assert "default " not in text, "no-default variant still prints defaults"
        body = build_request_body(builder(TABLES[0]), schema)
        assert "guided_decoding_backend" not in body, "F4: backend is server-side"
    print(f"dry-run ok: {len(VARIANTS)} variants x {N} samples, {len(TEMPLATES)} templates")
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
        "variants": list(VARIANTS),
        "hypotheses": {name: desc for name, (_, desc) in VARIANTS.items()},
        "tables": {k: v for k, v in _REGIME_BY_BLOCK.items()},
    }
    with httpx.Client(base_url=BASE_URL, timeout=TIMEOUT) as client:
        models = client.get("/models").json()
        report["served_models"] = [m["id"] for m in models.get("data", [])]
        print(f"served models: {report['served_models']}")
        for name, (builder, _) in VARIANTS.items():
            print(f"\n=== {name} ===")
            result = _run(client, schema, builder)
            report[name] = result
            (OUT_DIR / f"raw_{name}.jsonl").write_text(
                "\n".join(json.dumps(sample) for sample in result.pop("samples")) + "\n",
                encoding="utf-8",
            )

    (OUT_DIR / "ablation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print("\n=== summary ===")
    for name in VARIANTS:
        r = report[name]
        print(
            f"{name:14s} accepted {r['pass_rate']:.1%}  "
            f"distinct {r['distinct_choices']}  templates {r['template_counts']}  "
            f"dirs {r['direction_counts']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
