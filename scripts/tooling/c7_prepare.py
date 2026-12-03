"""Prepare a third-party reproduction set (C7/I5) from an I1 replay run.

The replay does not send transactions, so its commitments live in the run
directory rather than on Sepolia. A third party still needs the same three inputs
the live harness takes: a set of commitments, a chain to read them from, and a
directory whose bundles are addressable by ``signal_id``. This script writes all
three:

    <out>/events.jsonl                 one Commitment per line (what an indexer would find)
    <out>/settlement-recording.json    the one-block headers the commitments landed on
    <runs>/bundle-index.json           signal_id -> bundles/<config>/<run_id>
    <out>/meta.json                    what was included, and the caveat

The settlement recording is **replay-mode**: its block hashes are synthetic and
the commitment is not a Sepolia transaction. The report must say so; the data
chain half of C7 can still be run against two live providers.

    python scripts/c7_prepare.py --runs runs/replay-final --out runs/c7 --window is
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from schemas.canon import sha256_hex  # noqa: E402
from verifier.chain import ChainRecording, RecordedChain  # noqa: E402
from verifier.types import BlockHeader, Commitment  # noqa: E402

SETTLEMENT_CHAIN_ID = 11_155_111
#: The replay's agent address is a stand-in; the live address is an I3 fact.
PLACEHOLDER_AGENT = "0x" + "a1" * 20


def settlement_hash(block: int) -> str:
    """Same derivation ``scripts/i1_gpu_demo.recorded_settlement`` uses."""
    return sha256_hex(f"i1-replay-settlement:{block}".encode())


def build_commitments(
    runs: Path,
    *,
    config: str,
    window: str,
    assets: set[str] | None,
    per_window: int = 0,
    stride: int = 1,
):
    records = [
        json.loads(path.read_text("utf-8")) for path in sorted((runs / config).glob("*.json"))
    ]
    selected = []
    for record in records:
        if window != "all" and record["window"].lower() != window:
            continue
        if assets and record["asset"] not in assets:
            continue
        selected.append(record)
    if per_window:
        # Spread the spot check across each window instead of taking the first N
        # (the first N are all adjacent cutoffs). ``stride`` is applied before the
        # cap, so the sample covers the whole quarter.
        spread: list[dict] = []
        for name in ("IS", "OOS", "live"):
            bucket = [record for record in selected if record["window"] == name]
            spread.extend(bucket[:: max(stride, 1)][:per_window])
        selected = spread
    if not selected:
        raise SystemExit(f"no {config} records under {runs / config}")

    commitments: list[Commitment] = []
    index: dict[str, str] = {}
    for position, record in enumerate(selected):
        commit = json.loads(
            (runs / "commits" / config / f"{record['run_id']}.json").read_text("utf-8")
        )["commit"]
        block = int(record["committed_at_block"])
        timestamp = int(record["commit_timestamp"])
        trial = int(record["trial_index"])
        commitments.append(
            Commitment(
                signal_id=record["signal_id"],
                agent=PLACEHOLDER_AGENT,
                dataset_root=commit["dataset_root"],
                plan_hash=commit["plan_hash"],
                signal_hash=commit["signal_hash"],
                code_hash=commit["code_hash"],
                data_chain_id=int(commit["data_chain_id"]),
                data_cutoff_block=int(commit["data_cutoff_block"]),
                data_cutoff_block_hash=commit["data_cutoff_block_hash"],
                entry_block=int(commit["entry_block"]),
                horizon_end_block=int(commit["horizon_end_block"]),
                trial_index=trial,
                manifest_uri=commit["manifest_uri"],
                committed_at_block=block,
                committed_at_timestamp=timestamp,
                tx_hash=sha256_hex(f"i1-recorded:{record['signal_id']}:{trial}".encode()),
                log_index=position,
            )
        )
        index[record["signal_id"]] = f"bundles/{config}/{record['run_id']}"
    return commitments, index, selected


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--runs", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--config", default="C", choices=("B", "C"))
    parser.add_argument("--window", default="all", choices=("all", "is", "oos"))
    parser.add_argument("--asset", action="append", choices=("WETH", "WBTC"))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument(
        "--per-window",
        type=int,
        default=0,
        help="take at most N signals per window (spread with --stride); 0 = all",
    )
    parser.add_argument(
        "--stride",
        type=int,
        default=1,
        help="take every Nth record of a window before --per-window",
    )
    parser.add_argument(
        "--index-at",
        type=Path,
        default=None,
        help="where to write bundle-index.json (default: the --runs root)",
    )
    args = parser.parse_args(argv)

    assets = set(args.asset) if args.asset else None
    commitments, index, records = build_commitments(
        args.runs,
        config=args.config,
        window=args.window,
        assets=assets,
        per_window=args.per_window,
        stride=args.stride,
    )
    if args.limit:
        keep = {record["signal_id"] for record in records[: args.limit]}
        commitments = [item for item in commitments if item.signal_id in keep]
        index = {key: value for key, value in index.items() if key in keep}
    if not commitments:
        raise SystemExit("nothing selected after --limit")

    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "events.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for commitment in commitments:
            handle.write(json.dumps(commitment.to_dict(), sort_keys=True) + "\n")

    blocks = {
        commitment.committed_at_block: BlockHeader(
            chain_id=SETTLEMENT_CHAIN_ID,
            number=commitment.committed_at_block,
            hash=settlement_hash(commitment.committed_at_block),
            timestamp=commitment.committed_at_timestamp,
        )
        for commitment in commitments
    }
    recording = ChainRecording(
        {
            SETTLEMENT_CHAIN_ID: RecordedChain(
                chain_id=SETTLEMENT_CHAIN_ID, blocks=blocks, name="c7-replay-settlement"
            )
        }
    )
    recording.save(args.out / "settlement-recording.json")

    index_path = (args.index_at or args.runs) / "bundle-index.json"
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_path.write_text(
        json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    meta = {
        "config": args.config,
        "window": args.window,
        "signals": len(commitments),
        "events": str(args.out / "events.jsonl"),
        "settlement_recording": str(args.out / "settlement-recording.json"),
        "bundle_index": str(index_path),
        "bundle_root": str(args.runs),
        "settlement_mode": "replay",
        "agent_address": PLACEHOLDER_AGENT,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "caveat": (
            "the replay sends no transaction; the settlement headers are synthetic and "
            "this set cannot support a commit<=entry claim. The data-chain half is real."
        ),
    }
    (args.out / "meta.json").write_text(
        json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
