"""B9 + B10 on a replay window: run every baseline at every replay cutoff.

    python -m scripts.run_baselines runs/b1/is.sqlite runs/b9/is

Reads the replay schedule written by ``scripts.build_replay``, rebuilds each
cutoff's envelope set from the backfill, checks it reproduces the published
``dataset_root``, builds the metrics table and runs the baselines through
``execute``. The forward return comes from ``outcomes.json`` and is attached
only after the record is built, so it cannot reach a decision.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from agent.baselines import BASELINES, BASELINES_VERSION, decide
from agent.executor import EXECUTOR_VERSION, build_signal_record
from agent.metrics.table import build_table
from data.quality import decode_inputs
from data.replay import read_config, select
from schemas.canon import dataset_root
from schemas.plan import BlockRef, Direction

ASSETS = ("WETH", "WBTC")


def run(database: Path, replay_dir: Path) -> dict:
    points = json.loads((replay_dir / "points.json").read_text())
    outcomes = {
        (o["dataset_id"], o["asset"]): o
        for o in json.loads((replay_dir / "outcomes.json").read_text())
    }
    rows = []
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        backfill = read_config(db)
        for point in points["points"]:
            cutoff = point["cutoff_block"]
            envelopes = select(db, backfill, cutoff)
            root = dataset_root(
                {"path": f"envelopes/{h[2:]}.json", "sha256": h}
                for h in sorted({e.envelope_hash() for e in envelopes})
            )
            if root != point["dataset_root"]:
                raise ValueError(f"cutoff {cutoff} does not reproduce its dataset_root")
            header = next(e for e in envelopes if e.block_number == cutoff)
            created = BlockRef(chain_id=1, block_number=cutoff, block_hash=header.block_hash)
            stamp = datetime.fromtimestamp(header.block_timestamp, UTC).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            horizon = point["horizon_end_block"] - point["entry_block"]
            for asset in ASSETS:
                decoded = decode_inputs(envelopes, asset)
                table = build_table(
                    asset=asset, as_of_block=cutoff, snapshots=decoded.snapshots,
                    swaps=decoded.swaps, borrow_rates=decoded.borrow_rates,
                )
                outcome = outcomes[(point["dataset_id"], asset)]
                forward = Decimal(outcome["exit_price"]) / Decimal(outcome["entry_price"]) - 1
                for name in BASELINES:
                    decision = decide(name, table, created, horizon, EXECUTOR_VERSION)
                    record = build_signal_record(
                        decision.result, decision.plan, dataset_id=point["dataset_id"],
                        dataset_root=point["dataset_root"], entry_block=point["entry_block"],
                        signal_timestamp=stamp,
                    )
                    sign = {Direction.BUY: 1, Direction.SELL: -1, Direction.HOLD: 0}[
                        record.direction
                    ]
                    rows.append({
                        "baseline": name, "asset": asset, "cutoff_block": cutoff,
                        "status": decision.result.status, "direction": record.direction.value,
                        "signal_id": record.signal_id, "plan_hash": record.plan_hash,
                        "table_hash": table.table_hash(),
                        "forward_return": format(forward, ".8f"),
                        "signed_return": format(sign * forward, ".8f"),
                        "hit": None if sign == 0 else (sign * forward > 0),
                    })
    return {
        "baselines_version": BASELINES_VERSION, "executor_version": EXECUTOR_VERSION,
        "window": points["window"], "parent_dataset_root": points["parent_dataset_root"],
        "summary": summarize(rows), "signals": rows,
    }


def summarize(rows: list[dict]) -> dict:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[row["baseline"]].append(row)
    out = {}
    for name, items in groups.items():
        traded = [r for r in items if r["hit"] is not None]
        out[name] = {
            "signals": len(items),
            "directions": dict(Counter(r["direction"] for r in items)),
            "data_incomplete": sum(r["status"] != "OK" for r in items),
            "hit_rate": round(sum(r["hit"] for r in traded) / len(traded), 4) if traded else None,
            "mean_signed_return": format(
                sum((Decimal(r["signed_return"]) for r in traded), Decimal(0)) / len(traded),
                ".6f",
            ) if traded else None,
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("database", type=Path)
    parser.add_argument("replay", type=Path, help="output directory of scripts.build_replay")
    args = parser.parse_args()
    report = run(args.database, args.replay)
    (args.replay / "baselines.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"window": report["window"], "summary": report["summary"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
