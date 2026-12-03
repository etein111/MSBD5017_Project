"""I3 daily live run: fetch to a finalized cutoff, build the manifest, emit signals.

One invocation produces one dataset and one signal per configured rule plan:

1. pick ``cutoff`` = the finalized height minus ``FINALITY_DEPTH``, rounded down
   to the 100-block sample grid, so the B4 depth check holds against the
   finalized block itself;
2. fetch ``HISTORY_BLOCKS`` of logs and state samples ending at ``cutoff``.
   Every query sits on an absolute 100-block grid, so consecutive days repeat
   most queries; a SQLite cache keyed by the query reuses those envelopes;
3. store the envelopes in CAS, build the manifest (B3) and check it (B4);
4. decode (B6), build each asset's ``MetricsTable`` and add it to that asset's
   manifest as ``artifacts/metrics_table.json`` (C-line §10.3: the verifier
   replays the committed table, so it must be inside ``dataset_root``);
5. run ``execute`` on the fixed rule plans (plan.md §E.4: 11-16 to 11-23 use
   hand-fixed plans) and write one verifier bundle per signal;
6. write ``signals.json`` with the plan, decision and ``SignalRecord``.

The envelopes are shared, but each asset has its own table, so each asset has
its own manifest and ``dataset_root``. The shared ``dataset/manifest.json``
lists the envelopes only and is never committed.

Layout under ``<output>/<day>/``::

    dataset/                     shared envelopes + envelope-only manifest
    bundles/<ASSET>-<i>-<rule>/  what the verifier opens for one signal
    signals.json

On-chain commitment is not done here. It needs the Sepolia ``SignalLedger``
(Track C, C3); ``signals.json`` carries what ``commitSignal`` takes.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path

from agent.executor import EXECUTOR_VERSION, build_signal_record, execute
from agent.metrics import METRICS_VERSION
from agent.metrics.table import build_table
from agent.orchestrator import TABLE_PATH, attach_table, write_bundle
from agent.planner.build import build_plan
from agent.planner.choice import PlanChoice
from data.cas import EnvelopeStore, write_once
from data.fetcher import RPCError, RPCProvider, log_queries, snapshot_queries
from data.manifest import build_manifest
from data.pit import FINALITY_DEPTH, BlockHeader, check_dataset
from data.quality import decode_inputs
from schemas.canon import canonicalize, code_hash
from schemas.envelope import DataEnvelope
from schemas.plan import BlockRef
from scripts.datasets.backfill import fetch

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GRID = 100
# 28,800 blocks of z-score warm-up (4 x 7200), one 7200-block transform window
# and one extra sample: enough for every planner template.
HISTORY_BLOCKS = 36_100
HORIZON_BLOCKS = 7200
QUERY_VERSION = "queries/b1-raw/1"
ASSETS = ("WETH", "WBTC")
# Fixed rule plans for the rule-plan phase: changing this list changes every
# later plan_hash. 2026-11-19: added the SELL mirror so each day yields four
# signals (two rules x two assets); with one rule the 11-18..11-29 window gives
# exactly 24 and a single missed day falls short (docs/sepolia_handoff.md §8.2).
RULE_PLANS = (
    {"template_id": "trend_follow", "direction": "BUY", "theta": "0.01"},
    {"template_id": "trend_follow", "direction": "SELL", "theta": "0.01"},
)
CODE_FILES = (
    "data/cas.py", "data/fetcher.py", "data/manifest.py", "data/quality.py",
    "scripts/datasets/backfill.py", "scripts/live/live_daily.py",
)


class LiveProvider(RPCProvider):
    def tip(self, tag: str) -> int:
        """Height of a moving tag. Only used to choose the cutoff, never as data."""
        block = self._request("eth_getBlockByNumber", [tag, False]).result
        if not isinstance(block, dict) or "number" not in block:
            raise RPCError(f"missing {tag} block")
        return int(block["number"], 16)


def choose_cutoff(finalized: int) -> int:
    cutoff = (finalized - FINALITY_DEPTH) // GRID * GRID
    if cutoff < HISTORY_BLOCKS:
        raise ValueError("chain is too short for the history window")
    return cutoff


def queries(cutoff: int, page_size: int):
    start = cutoff - HISTORY_BLOCKS
    return start, chain(log_queries(start, cutoff, page_size), snapshot_queries(start, cutoff))


def fetch_cached(provider: RPCProvider, cache: Path, cutoff: int, page_size: int):
    """Return (start, envelopes), reusing envelopes fetched on earlier days."""
    start, planned = queries(cutoff, page_size)
    cache.parent.mkdir(parents=True, exist_ok=True)
    envelopes = []
    with closing(sqlite3.connect(cache)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS envelopes "
            "(query TEXT PRIMARY KEY, provider TEXT NOT NULL, payload TEXT NOT NULL)"
        )
        for method, params in planned:
            key = canonicalize({"method": method, "params": params}).decode()
            row = db.execute(
                "SELECT payload FROM envelopes WHERE query = ? AND provider = ?",
                (key, provider.name),
            ).fetchone()
            if row is not None:
                envelope = DataEnvelope.model_validate_json(row[0])
            else:
                envelope = fetch(provider, method, params, cutoff)
                with db:
                    db.execute(
                        "INSERT INTO envelopes VALUES (?, ?, ?)",
                        (key, provider.name, envelope.model_dump_json()),
                    )
            envelopes.append(envelope)
    return start, envelopes


def run(
    provider: LiveProvider,
    *,
    output: Path,
    cache: Path,
    storage: str,
    page_size: int = 100,
    entry_delay: int = 300,
    now: datetime | None = None,
) -> dict:
    now = now or datetime.now(UTC)
    finalized = provider.tip("finalized")
    head = provider.tip("latest")
    cutoff = choose_cutoff(finalized)
    day = now.strftime("%Y-%m-%d")
    run_dir = output / day
    if (run_dir / "signals.json").exists():
        raise ValueError(f"{run_dir} already has signals; one run per UTC day")

    start, envelopes = fetch_cached(provider, cache, cutoff, page_size)
    cutoff_hash, cutoff_time = provider.header(cutoff)
    manifest = build_manifest(
        envelopes,
        EnvelopeStore(run_dir / "dataset"),
        dataset_id=f"live-{day}",
        chain_id=1,
        assets=list(ASSETS),
        start_block=start,
        end_block=cutoff,
        cutoff_block=cutoff,
        cutoff_block_hash=cutoff_hash,
        feature_defs_version=METRICS_VERSION,
        query_version=QUERY_VERSION,
        processing_code_hash=code_hash(
            "i3-live/1.0", ((name, (PROJECT_ROOT / name).read_bytes()) for name in CODE_FILES)
        ),
        storage=storage,
    )
    write_once(
        run_dir / "dataset" / "manifest.json", canonicalize(manifest.model_dump(mode="json"))
    )

    def headers(chain_id: int, height: int) -> BlockHeader | None:
        if chain_id != 1:
            return None
        block_hash, timestamp = provider.header(height)
        return BlockHeader(block_hash, timestamp)

    pit = check_dataset(manifest, headers, reference_block=finalized)
    if not pit.ok:
        raise ValueError(f"B4 rejected the dataset: {pit.issues}")

    created = BlockRef(chain_id=1, block_number=cutoff, block_hash=cutoff_hash)
    entry_block = head + entry_delay
    dataset_dir = run_dir / "dataset"
    envelope_bytes = {
        entry.path: (dataset_dir / entry.path).read_bytes() for entry in manifest.files
    }
    signals = []
    datasets = {}
    for asset in ASSETS:
        decoded = decode_inputs(envelopes, asset)
        table = build_table(
            asset=asset,
            as_of_block=cutoff,
            snapshots=decoded.snapshots,
            swaps=decoded.swaps,
            borrow_rates=decoded.borrow_rates,
        )
        asset_manifest, table_bytes = attach_table(
            manifest.model_copy(update={"dataset_id": f"{manifest.dataset_id}-{asset.lower()}"}),
            table,
        )
        datasets[asset] = {
            "dataset_id": asset_manifest.dataset_id,
            "dataset_root": asset_manifest.dataset_root,
            "files": len(asset_manifest.files),
            "table_hash": table.table_hash(),
        }
        for index, rule in enumerate(RULE_PLANS):
            plan = build_plan(
                PlanChoice(**rule), asset=asset, created_at_block=created,
                horizon_blocks=HORIZON_BLOCKS,
            )
            result = execute(plan, table, EXECUTOR_VERSION)
            record = build_signal_record(
                result, plan, dataset_id=asset_manifest.dataset_id,
                dataset_root=asset_manifest.dataset_root, entry_block=entry_block,
                signal_timestamp=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
            bundle = run_dir / "bundles" / f"{asset}-{index}-{rule['template_id']}"
            write_bundle(
                bundle, manifest=asset_manifest, plan=plan, record=record,
                files={**envelope_bytes, TABLE_PATH: table_bytes},
            )
            signals.append({
                "plan_source": "rule",
                "rule": rule,
                "bundle": str(bundle.relative_to(run_dir)),
                "plan": plan.model_dump(mode="json"),
                "table_hash": table.table_hash(),
                "result": result.to_dict(),
                "record": record.model_dump(mode="json"),
                "commit": record.onchain_fields(),
                "commitment": None,
            })

    summary = {
        "day": day,
        "finalized_block": finalized,
        "head_block": head,
        "cutoff_block": cutoff,
        "cutoff_timestamp": cutoff_time,
        "entry_block": entry_block,
        "envelope_dataset_id": manifest.dataset_id,
        "envelope_root": manifest.dataset_root,
        "envelopes": len(manifest.files),
        "datasets": datasets,
        "signals": signals,
    }
    write_once(run_dir / "signals.json", json.dumps(summary, indent=2).encode() + b"\n")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, help="public label without credentials")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--rps", type=float, default=4)
    parser.add_argument("--output", type=Path, default=Path("runs/i3"))
    parser.add_argument("--cache", type=Path, default=Path("runs/i3/cache.sqlite"))
    parser.add_argument("--storage", help="dataset URI for the manifest (default: run dir)")
    parser.add_argument(
        "--entry-delay", type=int, default=300,
        help="blocks after the observed head; must leave time to commit before entry",
    )
    args = parser.parse_args()
    url = os.environ.get("ETH_RPC_URL")
    if not url:
        parser.error("set ETH_RPC_URL")
    if args.page_size < 1 or args.page_size > GRID or GRID % args.page_size:
        parser.error(f"page size must divide {GRID}")
    if args.entry_delay < 1:
        parser.error("entry delay must be positive")
    provider = LiveProvider(url, name=args.provider, rps=args.rps)
    if provider.chain_id() != 1:
        print(json.dumps({"error": "endpoint is not Ethereum mainnet"}))
        return 1
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    summary = run(
        provider, output=args.output, cache=args.cache,
        storage=args.storage or f"file:runs/i3/{day}/dataset",
        page_size=args.page_size, entry_delay=args.entry_delay,
    )
    print(json.dumps({
        "cutoff_block": summary["cutoff_block"],
        "dataset_roots": {a: d["dataset_root"] for a, d in summary["datasets"].items()},
        "signals": [
            (s["record"]["asset"], s["record"]["direction"], s["result"]["status"])
            for s in summary["signals"]
        ],
        "requests": dict(provider.attempts),
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
