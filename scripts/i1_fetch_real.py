"""I1 real-data fetch — a recent mainnet window, pinned, manifested and decoded.

The cluster has no B-line backfill, so this script builds a small, **real**
dataset directly from a public archive RPC. It is CPU-only and does what B1/B3
do for the published datasets, at one cutoff:

    log pages + state samples  ->  DataEnvelope files (CAS)
                               ->  DatasetManifest (envelopes + metrics table)
                               ->  MetricsTable

Output (consumed by ``scripts/i1_gpu_demo.py --dataset``)::

    <out>/dataset/manifest.json
    <out>/dataset/envelopes/<hash>.json
    <out>/dataset/artifacts/metrics_table.json
    <out>/dataset/meta.json          {asset, stamp, forward, point}
    <out>/dataset/fetched.jsonl      resume cache (query key -> envelope hash)

``forward`` stays null: the horizon ends after the cutoff, so the outcome is not
settled. That is honest, not missing.

Nothing here is synthetic: every envelope is an RPC answer at a pinned height,
and the manifest root is computed over those bytes. Re-running the same command
resumes from ``fetched.jsonl`` instead of re-spending RPC calls.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from agent.executor import compute_code_hash  # noqa: E402
from agent.metrics.definitions import METRICS_VERSION  # noqa: E402
from agent.metrics.table import build_table  # noqa: E402
from agent.orchestrator import TABLE_PATH, attach_table  # noqa: E402
from agent.tools.context import resolve_block  # noqa: E402
from data.cas import EnvelopeStore  # noqa: E402
from data.fetcher import (  # noqa: E402
    AAVE_POOL,
    EVENT_TOPICS,
    LIQUIDITY,
    RESERVE,
    SLOT0,
    RPCProvider,
)
from data.manifest import build_manifest  # noqa: E402
from data.quality import POOLS, decode_inputs  # noqa: E402
from schemas.canon import sha256_payload  # noqa: E402
from schemas.envelope import DataEnvelope  # noqa: E402

ENTRY_DELAY = 100
HORIZON_BLOCKS = 7_200
SAMPLE = 100


def queries(asset: str, start: int, end: int, page: int) -> Iterator[tuple[str, dict]]:
    """Log pages and state samples for **one** asset's pool, covering [start, end]."""
    pool = POOLS[asset]
    reserve = RESERVE + pool.base_address[2:].zfill(64)
    for first in range(start, end + 1, page):
        last = min(end, first + page - 1)
        yield "eth_getLogs", {
            "address": pool.address,
            "topics": [EVENT_TOPICS],
            "fromBlock": hex(first),
            "toBlock": hex(last),
        }
    for height in range(start, end + 1, SAMPLE):
        yield "eth_call", {"to": pool.address, "data": SLOT0, "tag": hex(height)}
        yield "eth_call", {"to": pool.address, "data": LIQUIDITY, "tag": hex(height)}
        yield "eth_call", {"to": AAVE_POOL, "data": reserve, "tag": hex(height)}


def query_key(method: str, params: dict, height: int) -> str:
    return sha256_payload({"method": method, "params": dict(params), "height": height})


def fetch(provider: RPCProvider, method: str, params: dict, cutoff: int) -> DataEnvelope:
    height = resolve_block(params, tool=method, cutoff=cutoff)
    block_hash, timestamp = provider.header(height)
    response = provider.call(method, params, height).result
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


def head_block(provider: RPCProvider) -> int:
    # ``RPCProvider`` has no public head helper; this is the one call it needs.
    return int(provider._request("eth_blockNumber", []).result, 16)  # noqa: SLF001


def load_cache(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    cache: dict[str, str] = {}
    for line in path.read_text("utf-8").splitlines():
        if line.strip():
            entry = json.loads(line)
            cache[entry["key"]] = entry["hash"]
    return cache


def collect(
    provider: RPCProvider,
    asset: str,
    start: int,
    cutoff: int,
    page: int,
    store: EnvelopeStore,
    cache_path: Path,
) -> list[DataEnvelope]:
    cache = load_cache(cache_path)
    if cache:
        print(f"resume: {len(cache)} queries already fetched", flush=True)
    envelopes: list[DataEnvelope] = []
    reused = 0
    with cache_path.open("a", encoding="utf-8") as sink:
        for index, (method, params) in enumerate(queries(asset, start, cutoff, page), start=1):
            height = resolve_block(params, tool=method, cutoff=cutoff)
            key = query_key(method, params, height)
            digest = cache.get(key)
            if digest is not None:
                path = store.root / "envelopes" / f"{digest[2:]}.json"
                if path.is_file():
                    envelopes.append(DataEnvelope.model_validate_json(path.read_bytes()))
                    reused += 1
                    continue
            envelope = fetch(provider, method, params, cutoff)
            entry = store.put(envelope)
            envelopes.append(envelope)
            sink.write(json.dumps({"key": key, "hash": entry.sha256}) + "\n")
            sink.flush()
            if index % 200 == 0:
                print(f"  {index} queries ({reused} reused)", flush=True)
    print(f"collected {len(envelopes)} envelopes ({reused} reused)", flush=True)
    return envelopes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--rpc-url", required=True)
    parser.add_argument("--provider-name", default="public-archive")
    parser.add_argument("--asset", default="WETH", choices=sorted(POOLS))
    parser.add_argument("--history-blocks", type=int, default=36_100)
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--rps", type=float, default=5.0)
    parser.add_argument("--cutoff-block", type=int, default=None)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    if args.history_blocks <= 0 or args.history_blocks % SAMPLE:
        parser.error("--history-blocks must be a positive multiple of 100")
    if args.page_size < 1:
        parser.error("--page-size must be positive")

    provider = RPCProvider(args.rpc_url, name=args.provider_name, rps=args.rps)
    if provider.chain_id() != 1:
        raise SystemExit("endpoint is not Ethereum mainnet")

    head = head_block(provider)
    cutoff = args.cutoff_block or head - 200
    start = cutoff - args.history_blocks
    if start < 0:
        raise SystemExit(f"history would precede genesis: start={start}")
    print(
        f"head={head} cutoff={cutoff} start={start} asset={args.asset} "
        f"blocks={args.history_blocks}",
        flush=True,
    )

    dataset_dir = args.out / "dataset"
    dataset_dir.mkdir(parents=True, exist_ok=True)
    store = EnvelopeStore(dataset_dir)
    started = datetime.now(UTC)
    envelopes = collect(
        provider, args.asset, start, cutoff, args.page_size, store,
        dataset_dir / "fetched.jsonl",
    )
    elapsed = (datetime.now(UTC) - started).total_seconds()
    print(f"fetch phase {elapsed:.0f}s, {sum(provider.attempts.values())} RPC calls", flush=True)

    cutoff_hash, cutoff_ts = provider.header(cutoff)
    dataset_id = f"i1-real-{args.asset.lower()}-{cutoff}"
    manifest = build_manifest(
        envelopes,
        store,
        dataset_id=dataset_id,
        chain_id=1,
        assets=[args.asset],
        start_block=start,
        end_block=cutoff,
        cutoff_block=cutoff,
        cutoff_block_hash=cutoff_hash,
        feature_defs_version=METRICS_VERSION,
        query_version="queries/i1-real/1",
        processing_code_hash=compute_code_hash(),
        storage=f"file://{dataset_dir.as_posix()}",
    )
    decoded = decode_inputs(envelopes, args.asset)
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
                "rpc_calls": sum(provider.attempts.values()),
                "dataset_dir": str(dataset_dir),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
