"""B5: re-read a fixed sample of B1 envelopes from a second RPC provider.

The second provider's URL is read from ``ETH_RPC_URL_2`` and never written out.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from data.crosscheck import compare_envelope, sample_indices
from data.fetcher import POOL_ASSETS, RPCProvider
from schemas.envelope import DataEnvelope


def _log_count(db: sqlite3.Connection) -> tuple[int, int]:
    _, start, end, page_size, *_ = json.loads(
        db.execute("SELECT spec FROM config WHERE id = 1").fetchone()[0]
    )
    pages = (end - start + page_size) // page_size
    total = db.execute("SELECT COUNT(*) FROM envelopes").fetchone()[0]
    return pages * len(POOL_ASSETS), total


def run(database: Path, provider: RPCProvider, count: int, seed: int, log_page: int) -> dict:
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        logs, total = _log_count(db)
        picks = sample_indices(logs, total, count, seed)
        envelopes = [
            (index, DataEnvelope.model_validate_json(
                db.execute("SELECT payload FROM envelopes WHERE id = ?", (index,)).fetchone()[0]
            ))
            for index in picks
        ]
    results = [
        compare_envelope(
            index, envelope,
            lambda method, params, height: provider.call(method, params, height).result,
            provider.header, log_page=log_page,
        )
        for index, envelope in envelopes
    ]
    return {
        "database": str(database),
        "seed": seed,
        "secondary_provider": provider.name,
        "secondary_log_page": log_page,
        "summary": dict(Counter(result.status for result in results)),
        "results": [
            {"id": r.index, "method": r.method, "block": r.block_number, "status": r.status,
             "details": list(r.details)}
            for r in results
        ],
        "attempts": dict(provider.attempts),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("databases", type=Path, nargs="+")
    parser.add_argument("--provider", required=True, help="public label of the second provider")
    parser.add_argument("--count", type=int, default=25, help="samples per database")
    parser.add_argument("--seed", type=int, default=5017)
    parser.add_argument("--log-page", type=int, default=10, help="second provider's log page size")
    parser.add_argument("--rps", type=float, default=4)
    args = parser.parse_args()
    url = os.environ.get("ETH_RPC_URL_2")
    if not url:
        parser.error("set ETH_RPC_URL_2")
    provider = RPCProvider(url, name=args.provider, rps=args.rps)
    reports = [run(path, provider, args.count, args.seed, args.log_page) for path in args.databases]
    print(json.dumps(reports, indent=2))
    bad = sum(report["summary"].get("value", 0) for report in reports)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
