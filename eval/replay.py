"""The replay evaluation: one command from run records to the report's tables.

    python -m eval.replay --runs runs/replay --out eval/results/replay

Consumes ``<runs>/<config>/*.json`` (``run-record/1.0``) and writes

    eval/results/replay/summary.json     E1 + E2 + E3, per configuration
    eval/results/replay/table.md         the same numbers as a markdown table

The IS and OOS windows are never pooled: they are separate rows everywhere,
including inside the bootstrap (see ``eval.leakage``).
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from eval.cost import cost_summary, quality_delta
from eval.leakage import leakage_signature
from eval.records import load_run_dir
from eval.verifiability import verifiability

__all__ = ["evaluate", "main", "render_table"]

SCHEMA_VERSION = "eval-report/1.0"


def evaluate(
    runs: Path | str,
    *,
    n_resamples: int = 10_000,
    seed: int = 0,
    synthetic: bool = False,
) -> dict[str, Any]:
    per_config = load_run_dir(runs)
    if not per_config:
        raise FileNotFoundError(f"no run records under {runs}")

    configs: dict[str, Any] = {}
    for config, records in per_config.items():
        configs[config] = {
            "verifiability": verifiability(records, config=config),
            "leakage": leakage_signature(
                records, config=config, n_resamples=n_resamples, seed=seed
            ),
            "cost": cost_summary(records, config=config),
        }

    comparisons = []
    if "B" in per_config and "C" in per_config:
        comparisons.append(quality_delta(per_config["B"], per_config["C"], name="B vs C"))
    if "A" in per_config and "B" in per_config:
        comparisons.append(quality_delta(per_config["A"], per_config["B"], name="A vs B"))
    if "B" in per_config and "L" in per_config:
        comparisons.append(quality_delta(per_config["B"], per_config["L"], name="B vs L"))

    return {
        "schema_version": SCHEMA_VERSION,
        "source": str(runs),
        "synthetic": synthetic,
        "seed": seed,
        "n_resamples": n_resamples,
        "configs": configs,
        "comparisons": comparisons,
    }


def render_table(report: dict[str, Any]) -> str:
    lines = [
        "| config | signals | committed | V_commit | V_partial | V_complete | "
        "IS hit | OOS hit | gap [95% CI] | gas/signal | latency (blocks, median) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for config, payload in sorted(report["configs"].items()):
        v = payload["verifiability"]
        leak = payload["leakage"]
        cost = payload["cost"]
        gap = leak["gap"]
        lines.append(
            "| {config} | {signals} | {committed} | {vc:.3f} | {vp:.3f} | {vx:.3f} | "
            "{ish:.3f} | {oosh:.3f} | {gap:+.3f} [{lo:+.3f}, {hi:+.3f}] | {gas} | {lat} |".format(
                config=config,
                signals=v["signals"],
                committed=v["committed"],
                vc=v["v_commit"],
                vp=v["v_partial"],
                vx=v["v_complete"],
                ish=(
                    leak["is"]["hit_rate"]
                    if leak["is"]["hit_rate"] == leak["is"]["hit_rate"]
                    else 0.0
                ),
                oosh=(
                    leak["oos"]["hit_rate"]
                    if leak["oos"]["hit_rate"] == leak["oos"]["hit_rate"]
                    else 0.0
                ),
                gap=gap["hit_rate"],
                lo=gap["ci95"][0],
                hi=gap["ci95"][1],
                gas=_int(cost["gas"]["per_signal_median"]),
                lat=_int(cost["latency"]["blocks_median"]),
            )
        )
    if report.get("synthetic"):
        lines.append("")
        lines.append(
            "> **Synthetic.** These rows come from generated records used to exercise "
            "the evaluation code; they are not experimental results."
        )
    return "\n".join(lines)


def _int(value: Any) -> Any:
    """Whole numbers print without a trailing ``.0`` in the markdown table."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate replay run records (I2).")
    parser.add_argument("--runs", type=Path, default=Path("runs/replay"))
    parser.add_argument("--out", type=Path, default=Path("eval/results/replay"))
    parser.add_argument("--resamples", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="mark the output as synthetic (required for fixtures, forbidden for real runs)",
    )
    args = parser.parse_args(argv)

    report = evaluate(
        args.runs, n_resamples=args.resamples, seed=args.seed, synthetic=args.synthetic
    )
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (args.out / "table.md").write_text(render_table(report) + "\n", encoding="utf-8")
    print(render_table(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
