"""Run B1 probes or resume a pinned Ethereum historical backfill."""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path

from agent.tools.context import resolve_block
from data.fetcher import RetryableRPCError, RPCError, RPCProvider, log_queries, snapshot_queries
from schemas.envelope import DataEnvelope

WINDOWS = {
    "is": (18_223_165, 18_908_894),
    "oos": (23_450_444, 24_136_052),
}
CU_RATES = {"eth_chainId": 0, "eth_getLogs": 60, "eth_getBlockByNumber": 20, "eth_call": 26}


def fetch(provider: RPCProvider, method: str, params: dict, cutoff: int) -> DataEnvelope:
    height = resolve_block(params, tool=method, cutoff=cutoff)
    block_hash, timestamp = provider.header(height)
    response = provider.call(method, params, height).result
    if method == "eth_getLogs" and not isinstance(response, list):
        raise RPCError("eth_getLogs: expected an array")
    if method == "eth_call" and (
        not isinstance(response, str) or not response.startswith("0x") or len(response) <= 2
    ):
        raise RPCError("eth_call: missing historical contract state")
    return DataEnvelope(
        chain_id=1,
        block_number=height,
        block_hash=block_hash,
        block_timestamp=timestamp,
        method=method,
        params=params,
        response=response,
        provider=provider.name,
        fetched_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def backfill(provider: RPCProvider, window: str, size: int, output: Path, blocks: int | None):
    start, end = WINDOWS[window]
    if blocks is not None:
        end = min(end, start + blocks - 1)
    spec = json.dumps([1, start, end, size, provider.name, "b1/1"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(output)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY, spec TEXT NOT NULL)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS envelopes "
            "(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)"
        )
        with db:
            db.execute("INSERT OR IGNORE INTO config VALUES (1, ?)", (spec,))
            if db.execute("SELECT spec FROM config WHERE id = 1").fetchone()[0] != spec:
                raise ValueError("output already belongs to a different backfill")
        queries = chain(log_queries(start, end, size), snapshot_queries(start, end))
        for index, (method, params) in enumerate(queries):
            if db.execute("SELECT 1 FROM envelopes WHERE id = ?", (index,)).fetchone():
                continue
            envelope = fetch(provider, method, params, end)
            with db:
                db.execute(
                    "INSERT OR IGNORE INTO envelopes VALUES (?, ?)",
                    (index, envelope.model_dump_json()),
                )
            if (index + 1) % 500 == 0:
                print(f"{window}: {index + 1} queries saved", flush=True)
        return end - start + 1


def probe(provider: RPCProvider) -> bool:
    usable = True
    for window, (start, _) in WINDOWS.items():
        page_ok = False
        for size in (500, 100, 10):
            begin = time.monotonic()
            log_count = 0
            try:
                for method, params in log_queries(start, start + size - 1, size):
                    log_count += len(fetch(provider, method, params, start + size - 1).response)
                page_ok = True
                result = {"logs": log_count, "ok": True}
            except RPCError as exc:
                result = {"ok": False, "error": str(exc)}
            print(json.dumps({
                "window": window, "page_size": size, "seconds": time.monotonic() - begin,
                **result,
            }), flush=True)
        usable &= page_ok
        try:
            for method, params in snapshot_queries(start, start):
                fetch(provider, method, params, start)
        except RPCError as exc:
            usable = False
            print(json.dumps({"window": window, "archive": False, "error": str(exc)}))
        else:
            print(json.dumps({"window": window, "archive": True}))
    return usable


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("probe", "is", "oos"))
    parser.add_argument("--provider", required=True, help="public label without credentials")
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--rps", type=float, default=5)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--blocks", type=int, help="limit to this many blocks for a smoke test")
    args = parser.parse_args()
    url = os.environ.get("ETH_RPC_URL")
    if not url:
        parser.error("set ETH_RPC_URL")
    if args.page_size < 1 or (args.blocks is not None and args.blocks < 1):
        parser.error("page size and blocks must be positive")
    if args.mode != "probe" and args.output is None:
        parser.error("backfill requires --output")
    provider = RPCProvider(url, name=args.provider, rps=args.rps)
    start = time.monotonic()
    complete = False
    exit_code = 1
    covered_blocks = None
    try:
        if provider.chain_id() != 1:
            raise RPCError("endpoint is not Ethereum mainnet")
        if args.mode == "probe":
            complete = probe(provider)
        else:
            covered_blocks = backfill(provider, args.mode, args.page_size, args.output, args.blocks)
            complete = True
    except RetryableRPCError as exc:
        exit_code = os.EX_TEMPFAIL
        print(json.dumps({"error": str(exc)}), flush=True)
    except (RPCError, ValueError, KeyboardInterrupt) as exc:
        print(json.dumps({"error": str(exc) or "interrupted"}), flush=True)
    finally:
        elapsed = time.monotonic() - start
        attempts = sum(provider.attempts.values())
        print(json.dumps({
            "mode": args.mode,
            "complete": complete,
            "seconds": elapsed,
            "covered_blocks": covered_blocks,
            "requests_per_second": attempts / elapsed,
            "attempts": dict(provider.attempts),
            "successes": dict(provider.successes),
            "alchemy_cu_estimate_for_attempts": sum(
                CU_RATES[method] * count for method, count in provider.attempts.items()
            ),
        }), flush=True)
    return 0 if complete else exit_code


if __name__ == "__main__":
    raise SystemExit(main())
