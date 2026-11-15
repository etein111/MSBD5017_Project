"""Cut one B9-style replay point from a **published** B3 dataset directory.

B9's own builder (``data.replay``) needs the backfill sqlite, which was never
published. The published dataset (B7 tarball -> ``runs/b1/is-dataset-v1``) has
everything a replay point needs — the envelopes themselves — so this script
reproduces ``data.replay.select`` over the files:

* log pages: ``fromBlock >= cutoff - 36,100`` and ``toBlock < cutoff`` (the page
  that straddles the cutoff is dropped whole, never trimmed);
* state samples: ``cutoff - 36,100 <= height <= cutoff``.

The result must contain the same 2,894 files a B9 cutoff has — that count is the
cross-check that this file-based selection matches B's sqlite-based one.

Output is the ``--dataset`` directory ``scripts/i1_gpu_demo.py`` consumes.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from agent.executor import compute_code_hash  # noqa: E402
from agent.metrics.definitions import METRICS_VERSION  # noqa: E402
from agent.metrics.table import build_table  # noqa: E402
from agent.orchestrator import TABLE_PATH, attach_table  # noqa: E402
from data.cas import EnvelopeStore  # noqa: E402
from data.manifest import build_manifest  # noqa: E402
from data.quality import decode_inputs  # noqa: E402
from data.replay import ENTRY_DELAY, HISTORY_BLOCKS, HORIZON_BLOCKS, schedule  # noqa: E402
from schemas.envelope import DataEnvelope  # noqa: E402
from schemas.manifest import DatasetManifest  # noqa: E402

#: A B9 cutoff has this many files: 361 log pages x 2 pools + 362 sample heights x 6 calls.
EXPECTED_FILES = 2_894


def _height(value: object) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return int(value, 16) if value.startswith(("0x", "0X")) else int(value)
    raise ValueError(f"not a block reference: {value!r}")


def visible(payload: dict, *, first: int, cutoff: int) -> bool:
    method = payload["method"]
    params = payload["params"]
    if method == "eth_getLogs":
        start = _height(params["fromBlock"])
        end = _height(params["toBlock"])
        return start >= first and end < cutoff
    if method == "eth_call":
        height = _height(params["tag"])
        return first <= height <= cutoff
    raise ValueError(f"unexpected method {method!r}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataset", required=True, type=Path, help="unpacked B3 dataset dir")
    parser.add_argument("--window", required=True, choices=("is", "oos"))
    parser.add_argument("--asset", default="WETH")
    parser.add_argument("--index", type=int, default=0, help="which B9 cutoff (0-based)")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    parent = DatasetManifest.model_validate_json(
        (args.dataset / "manifest.json").read_bytes()
    )
    parent.verify_root()
    cutoffs = schedule(parent.start_block, parent.end_block)
    if not 0 <= args.index < len(cutoffs):
        parser.error(f"--index must be in [0, {len(cutoffs) - 1}]")
    cutoff = cutoffs[args.index]
    first = cutoff - HISTORY_BLOCKS
    print(
        f"parent {parent.dataset_id} root={parent.dataset_root} files={len(parent.files)}",
        flush=True,
    )
    print(
        f"{args.window.upper()} cutoff #{args.index} = {cutoff} "
        f"(history {first}, {len(cutoffs)} cutoffs)",
        flush=True,
    )

    selected = []
    cutoff_hash = None
    for entry in parent.files:
        payload = json.loads((args.dataset / entry.path).read_bytes())
        if not visible(payload, first=first, cutoff=cutoff):
            continue
        envelope = DataEnvelope.model_validate(payload)
        if envelope.block_number == cutoff and envelope.method == "eth_call":
            cutoff_hash = cutoff_hash or envelope.block_hash
        selected.append(envelope)
    if cutoff_hash is None:
        raise SystemExit(f"no state sample at cutoff {cutoff}")
    print(f"selected {len(selected)} envelopes (B9 expects {EXPECTED_FILES})", flush=True)
    if len(selected) != EXPECTED_FILES:
        print(
            f"WARNING: {len(selected)} != {EXPECTED_FILES}; the selection differs from B9",
            file=sys.stderr,
        )

    dataset_dir = args.out / "dataset"
    dataset_dir.mkdir(parents=True, exist_ok=True)
    store = EnvelopeStore(dataset_dir)
    dataset_id = f"{parent.dataset_id}-c{cutoff}"
    manifest = build_manifest(
        selected,
        store,
        dataset_id=dataset_id,
        chain_id=1,
        assets=list(parent.assets),
        start_block=first,
        end_block=cutoff,
        cutoff_block=cutoff,
        cutoff_block_hash=cutoff_hash,
        feature_defs_version=METRICS_VERSION,
        query_version="queries/b1-raw/1",
        processing_code_hash=compute_code_hash(),
        storage=f"file://{dataset_dir.as_posix()}",
    )
    decoded = decode_inputs(selected, args.asset)
    table = build_table(
        asset=args.asset,
        as_of_block=cutoff,
        snapshots=decoded.snapshots,
        swaps=decoded.swaps,
        borrow_rates=decoded.borrow_rates,
    )
    manifest, table_bytes = attach_table(manifest, table)
    (dataset_dir / TABLE_PATH).parent.mkdir(parents=True, exist_ok=True)
    (dataset_dir / TABLE_PATH).write_bytes(table_bytes)
    (dataset_dir / "manifest.json").write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    cutoff_ts = next(
        e.block_timestamp for e in selected if e.block_number == cutoff and e.method == "eth_call"
    )
    entry = cutoff + ENTRY_DELAY
    meta = {
        "asset": args.asset,
        "stamp": datetime.fromtimestamp(cutoff_ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "forward": None,
        "point": {
            "dataset_id": dataset_id,
            "cutoff_block": cutoff,
            "entry_block": entry,
            "horizon_end_block": entry + HORIZON_BLOCKS,
        },
    }
    (dataset_dir / "meta.json").write_text(
        json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    print(
        json.dumps(
            {
                "dataset_id": dataset_id,
                "dataset_root": manifest.dataset_root,
                "table_hash": table.table_hash(),
                "snapshots": len(decoded.snapshots),
                "swaps": len(decoded.swaps),
                "liquidations": len(decoded.liquidity_changes),
                "files": len(manifest.files),
                "dataset_dir": str(dataset_dir),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
