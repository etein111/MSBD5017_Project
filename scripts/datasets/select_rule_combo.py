"""B10: select the rule-based baseline on IS and freeze it.

    python -m scripts.select_rule_combo runs/b1/is.sqlite runs/b9/is

Evaluates every pre-registered candidate in ``agent.baselines.rule_combo`` on
the IS replay cutoffs, writes the full trial log to ``<replay>/rule_combo_trials.json``
and the selected parameters to ``agent/baselines/rule_combo_v1.json``.

Refuses to run on anything but the IS window, and refuses to overwrite an
existing frozen file: re-selecting after seeing OOS would defeat the point.
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from agent.baselines import decide_plans, rule_combo
from agent.executor import EXECUTOR_VERSION
from scripts.datasets.run_baselines import SIGN, cutoffs


def search(
    database: Path, replay_dir: Path, min_trades: int = rule_combo.MIN_TRADES
) -> dict:
    points = json.loads((replay_dir / "points.json").read_text())
    if points["window"] != "is":
        raise ValueError("the rule-based baseline is selected on IS only")
    candidates = rule_combo.candidates()
    returns: dict[str, list[Decimal | None]] = {c.candidate_id: [] for c in candidates}
    for item in cutoffs(database, replay_dir):
        for params in candidates:
            plans = rule_combo.plans(params, item.asset, item.created, item.horizon)
            decision = decide_plans("rule_combo", plans, item.table, EXECUTOR_VERSION)
            if decision.result.status != "OK":
                raise ValueError(f"{params.candidate_id} is DATA_INCOMPLETE at "
                                 f"{item.created.block_number}")
            sign = SIGN[decision.result.direction]
            returns[params.candidate_id].append(sign * item.forward if sign else None)
    trials = [(params, rule_combo.score(returns[params.candidate_id])) for params in candidates]
    selected = rule_combo.select(trials, min_trades)
    return {
        "search_version": rule_combo.SEARCH_VERSION,
        "selected_on": {"window": "is", "parent_dataset_root": points["parent_dataset_root"],
                        "cutoffs": len(points["points"])},
        "objective": "max mean signed forward return; ties by hit rate, then candidate id",
        "min_trades": min_trades,
        "trial_count": len(trials),
        "selected": selected.to_dict(),
        "trials": [
            {**params.to_dict(),
             "trades": s["trades"],
             "hit_rate": None if s["hit_rate"] is None else round(s["hit_rate"], 4),
             "mean_signed_return": None if s["mean_signed_return"] is None
             else format(s["mean_signed_return"], ".6f")}
            for params, s in trials
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("database", type=Path)
    parser.add_argument("replay", type=Path, help="IS output directory of scripts.build_replay")
    parser.add_argument("--frozen", type=Path, default=rule_combo.FROZEN_PATH)
    args = parser.parse_args()
    if args.frozen.exists():
        parser.error(f"{args.frozen} already exists; selection is one-shot")
    log = search(args.database, args.replay)
    (args.replay / "rule_combo_trials.json").write_text(json.dumps(log, indent=2) + "\n")
    frozen = {key: log[key] for key in
              ("search_version", "selected_on", "objective", "min_trades", "trial_count",
               "selected")}
    args.frozen.write_text(json.dumps(frozen, indent=2) + "\n")
    print(json.dumps({"trial_count": log["trial_count"], "selected": log["selected"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
