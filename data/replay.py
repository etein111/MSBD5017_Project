"""B9: point-in-time replay datasets cut from a completed B1 backfill.

Each replay signal gets its own ``DatasetManifest`` whose files are exactly the
envelopes the decision may see, so a signal's ``dataset_root`` attests its own
cutoff rather than the whole quarter.

Schedule (plan.md §D.4): two signals per asset per week, i.e. one cutoff every
3.5 days (25,200 blocks). The first cutoff leaves ``HISTORY_BLOCKS`` of history,
the same history I3 uses, so every planner template and baseline has its
z-score warm-up and 7200-block transform window. The last cutoff leaves room for
``ENTRY_DELAY + HORIZON_BLOCKS`` inside the backfill, so the outcome of every
signal is observable from the same dataset.

Log pages in the backfill are aligned to its start, so the page that contains
the cutoff block ends after it. That page is excluded rather than trimmed:
trimming would change a stored RPC response. Swap logs therefore cover
``[start, cutoff - 1]`` and pool state covers ``[start, cutoff]``.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from dataclasses import asdict, dataclass

from agent.metrics import METRICS_VERSION
from agent.tools.context import parse_block, resolve_block
from data.cas import EnvelopeStore
from data.fetcher import POOL_ASSETS
from data.manifest import build_manifest
from schemas.envelope import DataEnvelope
from schemas.manifest import DatasetManifest

REPLAY_VERSION = "replay/1"
GRID = 100
HISTORY_BLOCKS = 36_100
STRIDE_BLOCKS = 25_200
ENTRY_DELAY = 100
HORIZON_BLOCKS = 7200
QUERY_VERSION = "queries/b1-raw/1"
_SNAPSHOT_CALLS = 3 * len(POOL_ASSETS)


@dataclass(frozen=True)
class ReplayPoint:
    window: str
    dataset_id: str
    start_block: int
    cutoff_block: int
    cutoff_block_hash: str
    entry_block: int
    horizon_end_block: int
    files: int
    dataset_root: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Backfill:
    start: int
    end: int
    page_size: int
    log_count: int


def read_config(db: sqlite3.Connection) -> Backfill:
    chain_id, start, end, page_size, _, version = json.loads(
        db.execute("SELECT spec FROM config WHERE id = 1").fetchone()[0]
    )
    if version != "b1/1" or chain_id != 1 or page_size != GRID:
        raise ValueError("replay needs a mainnet b1/1 backfill with 100-block pages")
    pages = (end - start + page_size) // page_size
    return Backfill(start, end, page_size, pages * len(POOL_ASSETS))


def schedule(start: int, end: int) -> list[int]:
    """Cutoffs on the backfill's sample grid, ``STRIDE_BLOCKS`` apart."""
    first = start + HISTORY_BLOCKS
    last = end - ENTRY_DELAY - HORIZON_BLOCKS
    return list(range(first, last + 1, STRIDE_BLOCKS))


def rows(db: sqlite3.Connection, low: int, high: int) -> Iterator[DataEnvelope]:
    for (payload,) in db.execute(
        "SELECT payload FROM envelopes WHERE id BETWEEN ? AND ? ORDER BY id", (low, high)
    ):
        yield DataEnvelope.model_validate_json(payload)


def select(db: sqlite3.Connection, backfill: Backfill, cutoff: int) -> list[DataEnvelope]:
    """Envelopes visible at ``cutoff``: full log pages and state samples in range."""
    first = cutoff - HISTORY_BLOCKS
    if (cutoff - backfill.start) % GRID or first < backfill.start or cutoff > backfill.end:
        raise ValueError(f"cutoff {cutoff} is off the grid or outside the backfill")
    pools = len(POOL_ASSETS)
    first_page, cutoff_page = (first - backfill.start) // GRID, (cutoff - backfill.start) // GRID
    logs = list(rows(db, first_page * pools, cutoff_page * pools - 1))
    states = list(rows(
        db,
        backfill.log_count + first_page * _SNAPSHOT_CALLS,
        backfill.log_count + (cutoff_page + 1) * _SNAPSHOT_CALLS - 1,
    ))
    for envelope in logs:
        start = parse_block(envelope.params["fromBlock"], tool="eth_getLogs",
                            field="fromBlock", cutoff=envelope.block_number)
        if envelope.method != "eth_getLogs" or start < first or envelope.block_number >= cutoff:
            raise ValueError("log page lies outside the replay history")
    for envelope in states:
        height = resolve_block(envelope.params, tool=envelope.method, cutoff=cutoff)
        if envelope.method != "eth_call" or not first <= height <= cutoff:
            raise ValueError("state sample lies outside the replay history")
    expected = (cutoff_page - first_page) * (pools + _SNAPSHOT_CALLS) + _SNAPSHOT_CALLS
    if len(logs) + len(states) != expected:
        raise ValueError(f"replay history at {cutoff} is incomplete")
    return logs + states


def build_point(
    db: sqlite3.Connection,
    backfill: Backfill,
    store: EnvelopeStore,
    *,
    window: str,
    parent: DatasetManifest,
    cutoff: int,
    processing_code_hash: str,
) -> tuple[ReplayPoint, DatasetManifest, list[DataEnvelope]]:
    envelopes = select(db, backfill, cutoff)
    cutoff_hash = next(e.block_hash for e in envelopes if e.block_number == cutoff)
    dataset_id = f"{parent.dataset_id}-c{cutoff}"
    manifest = build_manifest(
        envelopes, store,
        dataset_id=dataset_id, chain_id=1, assets=list(parent.assets),
        start_block=cutoff - HISTORY_BLOCKS, end_block=cutoff, cutoff_block=cutoff,
        cutoff_block_hash=cutoff_hash, feature_defs_version=METRICS_VERSION,
        query_version=QUERY_VERSION, processing_code_hash=processing_code_hash,
        storage=parent.storage,
    )
    parent_files = {entry.path for entry in parent.files}
    if not {entry.path for entry in manifest.files} <= parent_files:
        raise ValueError("replay dataset references envelopes outside its parent")
    entry = cutoff + ENTRY_DELAY
    point = ReplayPoint(
        window=window, dataset_id=dataset_id, start_block=manifest.start_block,
        cutoff_block=cutoff, cutoff_block_hash=cutoff_hash, entry_block=entry,
        horizon_end_block=entry + HORIZON_BLOCKS, files=len(manifest.files),
        dataset_root=manifest.dataset_root,
    )
    return point, manifest, envelopes
