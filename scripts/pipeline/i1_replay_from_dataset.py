"""Cut one B9-style replay point from a **published** B3 dataset directory.

B9's own builder (``data.replay``) needs the backfill sqlite, which was never
published. The published dataset (B7 tarball -> ``runs/b1/is-dataset-v1``) has
everything a replay point needs — the envelopes themselves — so this module
reproduces ``data.replay.select`` over the files:

* log pages: ``fromBlock >= cutoff - 36,100`` and ``toBlock < cutoff`` (the page
  that straddles the cutoff is dropped whole, never trimmed);
* state samples: ``cutoff - 36,100 <= height <= cutoff``.

The result must contain the same 2,894 files a B9 cutoff has — that count is the
cross-check that this file-based selection matches B's sqlite-based one.

It also computes the **forward return** from the parent dataset when the parent
covers the horizon: entry and horizon-end prices are read from the same pinned
state samples, and the result goes into ``meta.json`` only — never into the
dataset's ``files[]``, so it cannot reach a decision.

The same functions are imported by ``scripts/i1_replay_all.py`` to run every
cutoff in one process without materialising a dataset directory per point.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agent.metrics.base import spot_price  # noqa: E402
from agent.metrics.definitions import METRICS_VERSION  # noqa: E402
from agent.metrics.table import build_table  # noqa: E402
from agent.orchestrator import TABLE_PATH, attach_table  # noqa: E402
from data.quality import decode_inputs  # noqa: E402
from data.replay import ENTRY_DELAY, HISTORY_BLOCKS, HORIZON_BLOCKS, schedule  # noqa: E402
from schemas.canon import dataset_root  # noqa: E402
from schemas.envelope import DataEnvelope  # noqa: E402
from schemas.manifest import DatasetManifest, FileEntry  # noqa: E402
from scripts.datasets.backfill import WINDOWS  # noqa: E402
from scripts.pipeline.i1_run import Item  # noqa: E402

#: A B9 cutoff has this many files: 361 log pages x 2 pools + 362 heights x 6 calls.
EXPECTED_ENVELOPES = 2_894


@dataclass(frozen=True)
class Record:
    """One published envelope: its CAS path, raw bytes and parsed payload."""

    path: str
    raw: bytes
    payload: dict


def load_parent(dataset: Path) -> tuple[DatasetManifest, list[Record]]:
    manifest = DatasetManifest.model_validate_json((dataset / "manifest.json").read_bytes())
    manifest.verify_root()
    records = []
    for entry in manifest.files:
        # Only envelopes can be replayed. A non-envelope artifact (the metrics
        # table, once Track B publishes it in files[]) is rebuilt, not selected.
        if not entry.path.startswith("envelopes/"):
            continue
        raw = (dataset / entry.path).read_bytes()
        records.append(Record(entry.path, raw, json.loads(raw)))
    return manifest, records


def check_window(manifest: DatasetManifest, window: str) -> None:
    """Refuse to label an in-sample dataset as out-of-sample (and vice versa).

    ``eval.replay`` splits the report only on the ``window`` field, so a
    copy-pasted command would silently turn IS data into the "OOS" row.
    """
    pair = (manifest.start_block, manifest.end_block)
    matched = [name for name, span in WINDOWS.items() if span == pair]
    if matched and window not in matched:
        raise SystemExit(
            f"dataset {manifest.dataset_id} covers the {matched[0].upper()} window "
            f"({pair[0]}..{pair[1]}) but --window is {window.upper()}"
        )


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
        return _height(params["fromBlock"]) >= first and _height(params["toBlock"]) < cutoff
    if method == "eth_call":
        return first <= _height(params["tag"]) <= cutoff
    raise ValueError(f"unexpected method {method!r}")


def select(records: Sequence[Record], *, first: int, cutoff: int) -> list[Record]:
    return [record for record in records if visible(record.payload, first=first, cutoff=cutoff)]


def price_at(records: Sequence[Record], asset: str, height: int) -> Decimal | None:
    """Spot price at a pinned height, from the parent's state samples."""
    subset = [record.payload for record in records if record.payload["block_number"] == height]
    if not subset:
        return None
    decoded = decode_inputs([DataEnvelope.model_validate(payload) for payload in subset], asset)
    return spot_price(decoded.snapshots[0])


def forward_return(
    records: Sequence[Record], asset: str, entry: int, horizon_end: int
) -> Decimal | None:
    """``exit / entry - 1`` when the parent covers both heights, else ``None``.

    ``None`` means "not observable from this dataset", which the evaluation
    treats as different from zero. If the parent does cover the horizon, a
    missing value would silently shrink E2's sample, so it is computed eagerly.
    """
    entry_price = price_at(records, asset, entry)
    exit_price = price_at(records, asset, horizon_end)
    if entry_price is None or exit_price is None or entry_price == 0:
        return None
    return exit_price / entry_price - 1


def build_item(
    parent: DatasetManifest,
    records: Sequence[Record],
    *,
    asset: str,
    cutoff: int,
    forward: Decimal | None,
) -> Item:
    """Assemble the ``Item`` the traced pipeline consumes, without touching disk."""
    first = cutoff - HISTORY_BLOCKS
    selected = select(records, first=first, cutoff=cutoff)
    envelopes = tuple(DataEnvelope.model_validate(record.payload) for record in selected)
    cutoff_sample = next(
        e for e in envelopes if e.block_number == cutoff and e.method == "eth_call"
    )
    decoded = decode_inputs(envelopes, asset)
    table = build_table(
        asset=asset,
        as_of_block=cutoff,
        snapshots=decoded.snapshots,
        swaps=decoded.swaps,
        borrow_rates=decoded.borrow_rates,
    )
    files = [
        FileEntry(path=record.path, sha256=envelope.envelope_hash())
        for record, envelope in zip(selected, envelopes, strict=True)
    ]
    files.sort(key=lambda entry: entry.path)
    base = DatasetManifest(
        dataset_id=f"{parent.dataset_id}-c{cutoff}",
        chain_id=parent.chain_id,
        assets=list(parent.assets),
        start_block=first,
        end_block=cutoff,
        cutoff_block=cutoff,
        cutoff_block_hash=cutoff_sample.block_hash,
        feature_defs_version=METRICS_VERSION,
        query_version=parent.query_version,
        processing_code_hash=parent.processing_code_hash,
        files=files,
        dataset_root=dataset_root(entry.model_dump(mode="json") for entry in files),
        storage=parent.storage,
    )
    manifest, table_bytes = attach_table(base, table)
    entry = cutoff + ENTRY_DELAY
    return Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": cutoff,
            "entry_block": entry,
            "horizon_end_block": entry + HORIZON_BLOCKS,
        },
        asset=asset,
        manifest=manifest,
        table=table,
        table_bytes=table_bytes,
        envelope_bytes={record.path: record.raw for record in selected},
        stamp=datetime.fromtimestamp(cutoff_sample.block_timestamp, UTC).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        forward=forward,
        envelopes=envelopes,
        decoded=decoded,
    )


def plot(point: Item, parent: DatasetManifest) -> dict:
    return {
        "dataset_id": point.manifest.dataset_id,
        "dataset_root": point.manifest.dataset_root,
        "table_hash": point.table.table_hash(),
        "snapshots": len(point.decoded.snapshots) if point.decoded else 0,
        "swaps": len(point.decoded.swaps) if point.decoded else 0,
        "files": len(point.manifest.files),
        "envelopes": len(point.envelopes),
        "forward": None if point.forward is None else str(point.forward),
        "parent": parent.dataset_id,
    }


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

    parent, records = load_parent(args.dataset)
    check_window(parent, args.window)
    cutoffs = schedule(parent.start_block, parent.end_block)
    if not 0 <= args.index < len(cutoffs):
        parser.error(f"--index must be in [0, {len(cutoffs) - 1}]")
    cutoff = cutoffs[args.index]
    entry = cutoff + ENTRY_DELAY
    forward = forward_return(records, args.asset, entry, entry + HORIZON_BLOCKS)
    print(
        f"parent {parent.dataset_id} root={parent.dataset_root} files={len(parent.files)}",
        flush=True,
    )
    print(
        f"{args.window.upper()} cutoff #{args.index} = {cutoff}, forward="
        f"{'n/a' if forward is None else format(forward, '.8f')}",
        flush=True,
    )

    item = build_item(parent, records, asset=args.asset, cutoff=cutoff, forward=forward)
    if len(item.envelopes) != EXPECTED_ENVELOPES:
        print(
            f"WARNING: {len(item.envelopes)} envelopes != {EXPECTED_ENVELOPES}",
            file=sys.stderr,
        )
    print(f"selected {len(item.envelopes)} envelopes (B9 expects {EXPECTED_ENVELOPES})")

    dataset_dir = args.out / "dataset"
    for record in select(records, first=cutoff - HISTORY_BLOCKS, cutoff=cutoff):
        target = dataset_dir / record.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(record.raw)
    (dataset_dir / TABLE_PATH).parent.mkdir(parents=True, exist_ok=True)
    (dataset_dir / TABLE_PATH).write_bytes(item.table_bytes)
    (dataset_dir / "manifest.json").write_text(
        json.dumps(item.manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (dataset_dir / "meta.json").write_text(
        json.dumps(
            {
                "asset": args.asset,
                "stamp": item.stamp,
                "forward": None if item.forward is None else str(item.forward),
                "point": item.point,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(plot(item, parent), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
