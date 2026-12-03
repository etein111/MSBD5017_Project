"""B9: cut per-signal replay manifests from completed IS/OOS backfills.

    python -m scripts.build_replay is runs/b1/is.sqlite runs/b1/is-dataset-v1 runs/b9/is

Envelopes are stored in the parent dataset directory (they are already there, so
``put`` only re-verifies them); each replay manifest is a subset of the parent's
file list and points at the parent's storage URI. Outputs per window:

* ``manifests/<dataset_id>.json`` — one ``DatasetManifest`` per cutoff;
* ``points.json`` — the schedule: cutoff, entry and horizon-end blocks and roots;
* ``outcomes.json`` — spot price at entry and horizon end per asset, read from
  the same backfill. Kept apart from the manifests: outcomes are after the cutoff
  and must never be part of a decision dataset.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from agent.metrics.base import spot_price
from data.cas import EnvelopeStore, write_once
from data.quality import decode_inputs
from data.replay import (
    REPLAY_VERSION,
    build_point,
    read_config,
    rows,
    schedule,
)
from schemas.canon import canonicalize, code_hash
from schemas.manifest import DatasetManifest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CODE_FILES = (
    "data/cas.py", "data/manifest.py", "data/replay.py",
    "scripts/datasets/build_replay.py",
)
ASSETS = ("WETH", "WBTC")


def _prices_at(db: sqlite3.Connection, backfill, heights: set[int]) -> dict[str, dict[int, str]]:
    """Spot price per asset at the requested sample heights."""
    snapshots = (len(ASSETS) * 3)
    out: dict[str, dict[int, str]] = {asset: {} for asset in ASSETS}
    for height in sorted(heights):
        index = (height - backfill.start) // 100
        low = backfill.log_count + index * snapshots
        envelopes = list(rows(db, low, low + snapshots - 1))
        for asset in ASSETS:
            (snapshot,) = decode_inputs(envelopes, asset).snapshots
            if snapshot.block_number != height:
                raise ValueError(f"outcome sample at {snapshot.block_number}, wanted {height}")
            out[asset][height] = format(spot_price(snapshot), "f")
    return out


def build(window: str, database: Path, parent_dir: Path, output: Path) -> dict:
    parent = DatasetManifest.model_validate_json((parent_dir / "manifest.json").read_bytes())
    parent.verify_root()
    store = EnvelopeStore(parent_dir)
    processing = code_hash(
        f"{REPLAY_VERSION}", ((n, (PROJECT_ROOT / n).read_bytes()) for n in CODE_FILES)
    )
    points = []
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        backfill = read_config(db)
        if (backfill.start, backfill.end) != (parent.start_block, parent.end_block):
            raise ValueError("backfill and parent manifest cover different blocks")
        for cutoff in schedule(backfill.start, backfill.end):
            point, manifest, _ = build_point(
                db, backfill, store, window=window, parent=parent, cutoff=cutoff,
                processing_code_hash=processing,
            )
            path = output / "manifests" / f"{manifest.dataset_id}.json"
            payload = canonicalize(manifest.model_dump(mode="json"))
            try:
                write_once(path, payload)
            except FileExistsError:
                if path.read_bytes() != payload:
                    raise ValueError(f"{path} exists with different content") from None
            points.append(point.to_dict())
        heights = {p["entry_block"] for p in points} | {p["horizon_end_block"] for p in points}
        prices = _prices_at(db, backfill, heights)

    outcomes = [
        {
            "dataset_id": p["dataset_id"], "asset": asset,
            "entry_block": p["entry_block"], "horizon_end_block": p["horizon_end_block"],
            "entry_price": prices[asset][p["entry_block"]],
            "exit_price": prices[asset][p["horizon_end_block"]],
        }
        for p in points for asset in ASSETS
    ]
    summary = {
        "replay_version": REPLAY_VERSION, "window": window,
        "parent_dataset_id": parent.dataset_id, "parent_dataset_root": parent.dataset_root,
        "storage": parent.storage, "processing_code_hash": processing,
        "points": points,
    }
    for name, body in (("points.json", summary), ("outcomes.json", outcomes)):
        (output / name).write_text(json.dumps(body, indent=2) + "\n")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("window", choices=("is", "oos"))
    parser.add_argument("database", type=Path)
    parser.add_argument("parent", type=Path, help="exported B3 dataset directory")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary = build(args.window, args.database, args.parent, args.output)
    print(json.dumps({"window": args.window, "points": len(summary["points"]),
                      "signals_per_config": len(summary["points"]) * len(ASSETS)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
