"""Signal rigor for the agent's output: regime conditioning and effect size.

The reviewers asked for effect size, confidence intervals, regime conditioning
and overfitting control. CI and DSR already live in ``eval/stats.py``; this
script adds the two agent-side pieces that turn the full-window LLM run into a
defensible result rather than a single hit rate:

* **regime conditioning** — every signal is tagged by the market's *own* state
  (volume z-score and momentum), never by the template the model picked, so the
  stratification is not circular;
* **effect size** — the LLM-vs-rule hit-rate difference with Cohen's h, so
  "lower" is quantified rather than asserted.

It reads the already-produced run records (``runs/replay-llm/B``) and rebuilds
each cutoff's metrics from the published dataset, so nothing is re-decided and
no GPU is needed.

    python scripts/agent_rigor.py --replay runs/replay-llm --out runs/agent-rigor
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from data.replay import schedule  # noqa: E402
from scripts.pipeline.i1_replay_from_dataset import build_item, load_parent  # noqa: E402

SCALE_RATE = 9  # volume_z / price_momentum are stored at 1e9


def regime_of(table) -> str:
    """Market's own state, from volume z-score and momentum — not the model's choice."""
    vz = table.value("volume_z", 3600) / 10**SCALE_RATE
    momentum = abs(table.value("price_momentum", 3600)) / 10**SCALE_RATE
    if vz < -0.5 and momentum < 0.005:
        return "quiet"
    if vz > 1.0 or momentum > 0.02:
        return "volatile"
    return "normal"


def cohens_h(p1: float, p2: float) -> float:
    """Cohen's h for two proportions."""
    return 2 * math.asin(math.sqrt(p1)) - 2 * math.asin(math.sqrt(p2))


def hit_rate(hits: int, traded: int) -> float | None:
    return (hits / traded) if traded else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", required=True, type=Path, help="runs/replay-llm")
    parser.add_argument("--rule", type=Path, default=None, help="runs/replay-final (rule baseline)")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    # ------------------------------------------------------------------ data
    datasets = {
        "is": load_parent(REPO / "runs/b1/is-dataset-v1"),
        "oos": load_parent(REPO / "runs/b1/oos-dataset-v1"),
    }
    tables: dict[tuple[str, int, str], object] = {}
    for window, (parent, records) in datasets.items():
        for cutoff in schedule(parent.start_block, parent.end_block):
            for asset in ("WETH", "WBTC"):
                item = build_item(parent, records, asset=asset, cutoff=cutoff, forward=None)
                tables[(window.upper(), cutoff, asset)] = item.table

    def load_records(root: Path) -> list[dict]:
        out = []
        for path in sorted((root / "B").glob("*.json")):
            out.append(json.loads(path.read_text("utf-8")))
        return out

    def tag(records: list[dict]) -> list[dict]:
        for record in records:
            table = tables[(record["window"], record["cutoff_block"], record["asset"])]
            record["regime"] = regime_of(table)
        return records

    llm = tag(load_records(args.replay))

    # --------------------------------------------------------- regime strata
    strata: dict[str, dict[str, dict[str, list[int]]]] = {}
    for record in llm:
        regime = record["regime"]
        window = record["window"]
        bucket = strata.setdefault(regime, {}).setdefault(window, {"hit": [], "ret": []})
        fwd = record.get("forward_return")
        if record["direction"] in ("BUY", "SELL") and fwd is not None:
            sign = 1 if record["direction"] == "BUY" else -1
            bucket["hit"].append(1 if sign * Decimal(fwd) > 0 else 0)
            bucket["ret"].append(sign * Decimal(fwd))

    regime_report = {}
    for regime in ("quiet", "normal", "volatile"):
        regime_report[regime] = {}
        for window in ("IS", "OOS"):
            bucket = strata.get(regime, {}).get(window, {"hit": [], "ret": []})
            traded = len(bucket["hit"])
            hr = hit_rate(sum(bucket["hit"]), traded)
            mean_ret = (
                float(sum(bucket["ret"]) / Decimal(len(bucket["ret"])))
                if bucket["ret"]
                else None
            )
            regime_report[regime][window] = {
                "signals": traded,
                "hit_rate": hr,
                "mean_forward_return": mean_ret,
            }

    # ----------------------------------------------------------- effect size
    def summary(records: list[dict], window: str) -> dict:
        hits = 0
        traded = 0
        rets = []
        for record in records:
            if record["window"] != window:
                continue
            fwd = record.get("forward_return")
            if record["direction"] in ("BUY", "SELL") and fwd is not None:
                traded += 1
                sign = 1 if record["direction"] == "BUY" else -1
                hits += int(sign * Decimal(fwd) > 0)
                rets.append(sign * Decimal(fwd))
        return {
            "traded": traded,
            "hit_rate": hit_rate(hits, traded),
            "mean_return": float(sum(rets) / Decimal(len(rets))) if rets else None,
        }

    effect = {}
    if args.rule is not None:
        rule = tag(load_records(args.rule))
        for window in ("IS", "OOS"):
            llm_summary, rule_summary = summary(llm, window), summary(rule, window)
            effect[window] = {
                "llm_hit": llm_summary["hit_rate"],
                "rule_hit": rule_summary["hit_rate"],
                "llm_mean_return": llm_summary["mean_return"],
                "rule_mean_return": rule_summary["mean_return"],
                "hit_delta": (
                    (llm_summary["hit_rate"] - rule_summary["hit_rate"])
                    if llm_summary["hit_rate"] is not None
                    and rule_summary["hit_rate"] is not None
                    else None
                ),
                "cohens_h": (
                    cohens_h(llm_summary["hit_rate"], rule_summary["hit_rate"])
                    if llm_summary["hit_rate"] is not None
                    and rule_summary["hit_rate"] is not None
                    else None
                ),
            }

    report = {
        "regime_conditioning": regime_report,
        "effect_size_vs_rule": effect,
        "regime_counts": {
            regime: sum(
                len(strata.get(regime, {}).get(window, {}).get("hit", []))
                for window in ("IS", "OOS")
            )
            for regime in ("quiet", "normal", "volatile")
        },
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "rigor.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
