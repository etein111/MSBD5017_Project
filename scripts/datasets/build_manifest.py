"""Export a completed B1 SQLite backfill to a CAS directory and manifest.json."""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from itertools import chain
from pathlib import Path

from agent.metrics import METRICS_VERSION
from data.cas import EnvelopeStore, write_once
from data.fetcher import POOL_ASSETS, log_queries, snapshot_queries
from data.manifest import build_manifest
from schemas.canon import canonicalize, code_hash
from schemas.envelope import DataEnvelope
from schemas.manifest import DatasetManifest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CODE_FILES = (
    "data/cas.py", "data/fetcher.py", "data/manifest.py",
    "scripts/datasets/backfill.py", "scripts/datasets/build_manifest.py",
)


def _envelopes(
    db: sqlite3.Connection, start: int, end: int, page_size: int, provider: str
) -> Iterator[DataEnvelope]:
    queries = chain(log_queries(start, end, page_size), snapshot_queries(start, end))
    rows = db.execute("SELECT id, payload FROM envelopes ORDER BY id")
    for expected_id, ((method, params), (index, payload)) in enumerate(
        zip(queries, rows, strict=True)
    ):
        envelope = DataEnvelope.model_validate_json(payload)
        if (
            index != expected_id
            or envelope.method != method
            or envelope.params != params
            or envelope.provider != provider
        ):
            raise ValueError(f"B1 envelope {index} does not match its configured query")
        yield envelope


def export_backfill(
    database: Path, output: Path, *, dataset_id: str, storage: str, query_version: str
) -> DatasetManifest:
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        config = db.execute("SELECT spec FROM config WHERE id = 1").fetchone()
        if config is None:
            raise ValueError("missing B1 configuration")
        chain_id, start, end, page_size, provider, version = json.loads(config[0])
        if version != "b1/1" or chain_id != 1 or not 0 <= start <= end or page_size < 1:
            raise ValueError("unsupported B1 configuration")

        pages = (end - start + page_size) // page_size
        log_count = pages * len(POOL_ASSETS)
        snapshot_count = ((end - start) // 100 + 1) * len(POOL_ASSETS) * 3
        if db.execute("SELECT COUNT(*) FROM envelopes").fetchone()[0] != log_count + snapshot_count:
            raise ValueError("B1 backfill is incomplete or contains extra queries")
        cutoff = db.execute(
            "SELECT payload FROM envelopes WHERE id = ?", (log_count - 1,)
        ).fetchone()
        if cutoff is None:
            raise ValueError("missing final log page")
        cutoff_hash = DataEnvelope.model_validate_json(cutoff[0]).block_hash
        manifest = build_manifest(
            _envelopes(db, start, end, page_size, provider),
            EnvelopeStore(output),
            dataset_id=dataset_id,
            chain_id=chain_id,
            assets=["WETH", "WBTC"],
            start_block=start,
            end_block=end,
            cutoff_block=end,
            cutoff_block_hash=cutoff_hash,
            feature_defs_version=METRICS_VERSION,
            query_version=query_version,
            processing_code_hash=code_hash(
                "b1-cas/1.0", ((name, (PROJECT_ROOT / name).read_bytes()) for name in CODE_FILES)
            ),
            storage=storage,
        )

    payload = canonicalize(manifest.model_dump(mode="json"))
    path = output / "manifest.json"
    try:
        write_once(path, payload)
    except FileExistsError:
        if path.read_bytes() != payload:
            raise ValueError(
                "output contains a different manifest; use a new version directory"
            ) from None
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--storage", required=True, help="Dataset URI recorded in the manifest")
    parser.add_argument("--query-version", required=True)
    args = parser.parse_args()
    manifest = export_backfill(
        args.database, args.output, dataset_id=args.dataset_id, storage=args.storage,
        query_version=args.query_version,
    )
    print(json.dumps({"dataset_root": manifest.dataset_root, "files": len(manifest.files)}))


if __name__ == "__main__":
    main()
