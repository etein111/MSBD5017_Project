"""A self-consistent, synthetic bundle 鈥?the verifier's own test bench.

Why this exists. The verifier's output is only meaningful if the *good* case
passes: a checker that reports failure on everything is as useless as one that
reports success on everything. This module builds a complete, internally
consistent signal 鈥?dataset, table, plan, record, event, and a chain capture that
answers every query 鈥?so that L0鈥揕3 can be exercised end-to-end without a GPU, an
RPC key, or a Sepolia deployment. Every failure fixture in ``tests/`` is a
one-field mutation of this bundle (C6), which is the only way "detected 10/10"
can mean anything.

**It is synthetic and says so.** The price path is generated, not read from
Uniswap; the block hashes are digests of the block number, not real headers. The
bundle carries ``"synthetic": true`` in ``meta.json``, the CLI prints a warning,
and nothing produced here may be reported as an experimental result. Real numbers
come from I1/I2 runs whose artifacts land in the same layout.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from eth_abi import encode as abi_encode

from agent.executor import EXECUTOR_VERSION, build_signal_record, compute_code_hash, execute
from agent.metrics import build_table
from agent.metrics.base import PoolSnapshot, Swap
from agent.planner import PlanChoice, build_plan
from schemas import DataEnvelope, DatasetManifest, SignalPlan, SignalRecord
from schemas.canon import dataset_root, sha256_hex
from schemas.plan import BlockRef

from .chain import ChainRecording, RecordedChain, call_key
from .commitment import SIGNAL_COMMITTED_TOPIC0, signal_hash
from .store import Bundle, DirectoryStore
from .types import BlockHeader, Commitment
from .verify import VERIFIER_VERSION

__all__ = ["DemoScenario", "build", "dataset_id", "header_hash"]

#: Data chain (where the cutoff lives) and settlement chain (where the ledger is).
DATA_CHAIN_ID = 1
SETTLEMENT_CHAIN_ID = 11_155_111

CUTOFF_BLOCK = 23_100_000
SAMPLE_INTERVAL = 100
SNAPSHOT_COUNT = 320
HORIZON_BLOCKS = 7_200
ENTRY_OFFSET = 12
COMMIT_OFFSET = 5_000
#: 2026-10-01T00:00:00Z; every other timestamp is derived from this and the height.
#: (The epoch matters because L0 compares the data chain's cutoff time with the
#: settlement chain's commit time; a value that does not match the documented
#: date makes a correct run look 9 days late.)
CUTOFF_TIMESTAMP = 1_790_812_800
BLOCK_SECONDS = 12

AGENT_ADDRESS = "0x" + "a1" * 20
POOL_ADDRESS = "0x" + "88" * 20
AAVE_POOL = "0x" + "99" * 20
#: Stand-in ledger address. The CLI uses it for the offline reproduction run, so
#: the two halves of the demo (verify one signal, rebuild the ledger) agree.
CONTRACT_ADDRESS = "0x" + "5e" * 20


def dataset_id() -> str:
    return f"demo-weth-{CUTOFF_BLOCK}"


@dataclass(frozen=True)
class DemoScenario:
    """Everything a verification needs, already consistent with itself."""

    root: Path
    bundle: Bundle
    commitment: Commitment
    recording: ChainRecording
    plan: SignalPlan
    signal: SignalRecord

    # ------------------------------------------------------------------ views
    @property
    def data(self) -> RecordedChain:
        return self.recording.reader(DATA_CHAIN_ID)

    @property
    def independent(self) -> RecordedChain:
        """A second reader over the same capture.

        Offline, the "independent provider" can only be a second reader over the
        same bytes; the report labels that (``same_capture=true``) instead of
        claiming a second opinion it does not have. Live mode (C7) uses a real
        second RPC endpoint.
        """
        return ChainRecording.from_dict(self.recording.to_dict()).reader(DATA_CHAIN_ID).copy(
            name="demo-data-b"
        )

    @property
    def settlement(self) -> RecordedChain:
        return self.recording.reader(SETTLEMENT_CHAIN_ID)

    def recording_copy(self) -> ChainRecording:
        return ChainRecording.from_dict(self.recording.to_dict())


def build(
    root: Path | str,
    *,
    leak_block: int | None = None,
    entry_offset: int = ENTRY_OFFSET,
    commit_offset: int = COMMIT_OFFSET,
) -> DemoScenario:
    """Build the whole scenario and write the bundle + chain capture under ``root``.

    Three optional knobs exist so that the same engine produces both the positive
    control and the fault fixtures instead of a second, subtly different builder:

    ``leak_block``
        Add one envelope read at that height **without** moving the declared
        cutoff. Pass ``CUTOFF + delta`` and the bundle becomes configuration L:
        internally consistent, fully committed, and provably dirty at L1. This is
        the E4 leakage injection.
    ``entry_offset`` / ``commit_offset``
        Move the entry and commit heights relative to the cutoff, which is how the
        ``BLOCK_ORDER_INVALID`` and ``NOT_FINALIZED`` fixtures are produced.
    """
    target = Path(root)
    target.mkdir(parents=True, exist_ok=True)

    cutoff = CUTOFF_BLOCK
    entry = cutoff + entry_offset
    horizon_end = entry + HORIZON_BLOCKS
    commit = cutoff + commit_offset
    if entry <= cutoff:
        raise ValueError("entry_offset must be positive: entry must follow the cutoff")
    if commit >= horizon_end:
        raise ValueError("commit_offset must leave the commit before the horizon end")

    # ---------------------------------------------------------------- dataset
    first_block = cutoff - (SNAPSHOT_COUNT - 1) * SAMPLE_INTERVAL
    snapshots, swaps, rates = _synthetic_market(first_block)
    table = build_table(
        asset="WETH",
        as_of_block=cutoff,
        snapshots=snapshots,
        swaps=swaps,
        borrow_rates=rates,
    )
    table_payload = table.payload()

    # ------------------------------------------------------------------ plan
    cutoff_header = _header(DATA_CHAIN_ID, cutoff)
    choice = PlanChoice(
        template_id="trend_follow",
        direction="BUY",
        theta="0.010",
        reasoning_text="Momentum over the last 12h is positive; the demo path trends up.",
    )
    plan = build_plan(
        choice,
        asset="WETH",
        created_at_block=BlockRef(
            chain_id=DATA_CHAIN_ID, block_number=cutoff, block_hash=cutoff_header.hash
        ),
        horizon_blocks=HORIZON_BLOCKS,
    )
    result = execute(plan, table, EXECUTOR_VERSION)

    # -------------------------------------------------------------- envelopes
    envelopes = _envelopes(cutoff, cutoff_header)
    if leak_block is not None:
        envelopes.append(
            _envelope(
                leak_block,
                _header(DATA_CHAIN_ID, leak_block),
                "eth_call",
                {"to": POOL_ADDRESS, "data": "0x3850c7bd", "tag": hex(leak_block)},
                "0x" + "00" * 31 + "02",
            )
        )
    files = []
    for index, envelope in enumerate(envelopes, start=1):
        path = f"envelopes/{index:04d}.json"
        raw = _json_bytes(envelope.model_dump(mode="json"))
        files.append({"path": path, "sha256": sha256_hex(raw)})
    table_path = "artifacts/metrics_table.json"
    table_bytes = _json_bytes(table_payload)
    files.append({"path": table_path, "sha256": sha256_hex(table_bytes)})
    root_digest = dataset_root(files)

    manifest = DatasetManifest(
        dataset_id=dataset_id(),
        chain_id=DATA_CHAIN_ID,
        assets=["WETH"],
        start_block=first_block,
        end_block=cutoff,
        cutoff_block=cutoff,
        cutoff_block_hash=cutoff_header.hash,
        feature_defs_version="metrics/1.0",
        query_version="queries/1.0",
        processing_code_hash=compute_code_hash(),
        files=files,
        dataset_root=root_digest,
        storage=f"file://{target.as_posix()}/bundle",
    )

    signal_timestamp = _iso(synthetic_timestamp(SETTLEMENT_CHAIN_ID, commit))
    record = build_signal_record(
        result,
        plan,
        dataset_id=manifest.dataset_id,
        dataset_root=manifest.dataset_root,
        entry_block=entry,
        signal_timestamp=signal_timestamp,
    )

    commitment = Commitment(
        signal_id=record.signal_id,
        agent=AGENT_ADDRESS,
        dataset_root=manifest.dataset_root,
        plan_hash=plan.plan_hash(),
        signal_hash=signal_hash(record),
        code_hash=compute_code_hash(EXECUTOR_VERSION),
        data_chain_id=DATA_CHAIN_ID,
        data_cutoff_block=cutoff,
        data_cutoff_block_hash=cutoff_header.hash,
        entry_block=entry,
        horizon_end_block=horizon_end,
        trial_index=1,
        manifest_uri=f"demo://{manifest.dataset_id}",
        committed_at_block=commit,
        committed_at_timestamp=synthetic_timestamp(SETTLEMENT_CHAIN_ID, commit),
        tx_hash="0x" + "1f" * 32,
        log_index=0,
    )

    # ------------------------------------------------------------------ chain
    recording = _recording(commitment, envelopes, cutoff_header)

    bundle_root = target / "bundle"
    bundle_root.mkdir(parents=True, exist_ok=True)
    bundle = Bundle(DirectoryStore(bundle_root))
    store = bundle.store
    assert isinstance(store, DirectoryStore)
    store.write_json("manifest.json", manifest.model_dump(mode="json"))
    for index, envelope in enumerate(envelopes, start=1):
        store.write_bytes(
            f"envelopes/{index:04d}.json", _json_bytes(envelope.model_dump(mode="json"))
        )
    store.write_bytes(table_path, table_bytes)
    store.write_json(bundle.plan_path, plan.model_dump(mode="json"))
    store.write_json(bundle.signal_path, record.model_dump(mode="json"))
    store.write_json(
        "meta.json",
        {
            "synthetic": True,
            "note": "generated by verifier.demo; not real market data",
            "verifier_version": VERIFIER_VERSION,
            "executor_version": EXECUTOR_VERSION,
        },
    )
    recording.save(target / "chain-recording.json")

    return DemoScenario(
        root=target,
        bundle=bundle,
        commitment=commitment,
        recording=recording,
        plan=plan,
        signal=record,
    )


# ------------------------------------------------------------------- market


def _synthetic_market(
    first_block: int,
) -> tuple[list[PoolSnapshot], list[Swap], dict[int, int]]:
    """A deterministic market: rising into the cutoff, with one-sided flow.

    The last 36 samples (3,600 blocks) rise by 0.5% each, so ``price_momentum`` at
    the cutoff clears the demo plan's threshold and ``execute`` produces a real
    BUY rather than a HOLD. Flow is deliberately one-sided but not constant, so
    the z-scores have variance and the table builds without ``DataIncomplete``.
    """
    snapshots: list[PoolSnapshot] = []
    swaps: list[Swap] = []
    rates: dict[int, int] = {}

    price = Decimal("2000")
    for index in range(SNAPSHOT_COUNT):
        block = first_block + index * SAMPLE_INTERVAL
        if index >= SNAPSHOT_COUNT - 36:
            price = price * Decimal("1.005")
        snapshots.append(_snapshot(block, price))
        rates[block] = 50_000_000_000_000_000_000_000_000 + index * 10**21

        # Four swaps per sample, with a slowly rotating size and side pattern:
        # enough variation for a z-score, never a zero-variance window.
        for offset in range(4):
            amount = Decimal(3 + (index * 5 + offset * 7) % 11) / Decimal(10)
            side = "buy" if (index // 3 + offset) % 3 != 0 else "sell"
            swaps.append(
                Swap(block_number=min(block + offset, CUTOFF_BLOCK), side=side, amount_base=amount)
            )

    return snapshots, swaps, rates


def _snapshot(block: int, price: Decimal) -> PoolSnapshot:
    """A pool state whose ``spot_price`` is (very close to) ``price``.

    ``base_is_token0=False`` because in the real WETH/USDC pool WETH is token1;
    the decimals mirror that pool (USDC 6, WETH 18), so ``liquidity_depth_usd``
    lands in a realistic range instead of being off by 12 orders of magnitude.
    """
    # ratio = token1 per token0 = 1 / price, and ratio = (sqrt^2 / 2^192) * 10^(d0-d1)
    # with d0 = 6, d1 = 18 -> sqrt = 2^96 * sqrt(1e12 / price)
    sqrt_price_x96 = int(2**96 * math.sqrt(1e12 / float(price)))
    # 2*L/sqrt(P) in quote units is the depth, so L = depth * sqrt(P) / 2 with
    # depth = 4e7 USD expressed in the quote token's 6 decimals.
    liquidity = int(2 * 10_000_000 * 1e6 * (sqrt_price_x96 / 2**96))
    return PoolSnapshot(
        block_number=block,
        sqrt_price_x96=sqrt_price_x96,
        liquidity=liquidity,
        decimals0=6,
        decimals1=18,
        base_is_token0=False,
    )


# ----------------------------------------------------------------- envelopes


def _envelopes(cutoff: int, cutoff_header: BlockHeader) -> list[DataEnvelope]:
    slot0_params = {"to": POOL_ADDRESS, "data": "0x3850c7bd", "tag": hex(cutoff)}
    liquidity_params = {"to": POOL_ADDRESS, "data": "0x1a686502", "tag": hex(cutoff)}
    logs_params = {
        "address": POOL_ADDRESS,
        "fromBlock": hex(cutoff - 3_600),
        "toBlock": hex(cutoff),
        "topics": ["0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"],
    }
    aave_params = {"to": AAVE_POOL, "data": "0x35ea6a75", "tag": hex(cutoff - 100)}

    return [
        _envelope(cutoff, cutoff_header, "eth_call", slot0_params, "0x" + "00" * 31 + "01"),
        _envelope(cutoff, cutoff_header, "eth_call", liquidity_params, "0x" + "00" * 30 + "0200"),
        _envelope(cutoff, cutoff_header, "eth_getLogs", logs_params, []),
        _envelope(
            cutoff - 100,
            _header(DATA_CHAIN_ID, cutoff - 100),
            "eth_call",
            aave_params,
            "0x" + "0f" * 32,
        ),
    ]


def _envelope(
    block: int,
    header: BlockHeader,
    method: str,
    params: dict[str, Any],
    response: Any,
) -> DataEnvelope:
    return DataEnvelope(
        chain_id=DATA_CHAIN_ID,
        block_number=block,
        block_hash=header.hash,
        block_timestamp=header.timestamp,
        method=method,
        params=params,
        response=response,
        provider="demo",
        fetched_at="2026-11-15T00:00:00Z",
    )


# --------------------------------------------------------------------- chain


def _recording(
    commitment: Commitment, envelopes: list[DataEnvelope], cutoff_header: BlockHeader
) -> ChainRecording:
    data_blocks: dict[int, BlockHeader] = {CUTOFF_BLOCK: cutoff_header}
    calls: dict[str, Any] = {}
    for envelope in envelopes:
        data_blocks[envelope.block_number] = _header(DATA_CHAIN_ID, envelope.block_number)
        calls[call_key(envelope.method, envelope.params, envelope.block_number)] = envelope.response

    settlement_blocks = {
        commitment.committed_at_block: _header(
            SETTLEMENT_CHAIN_ID, commitment.committed_at_block
        )
    }

    data = RecordedChain(
        chain_id=DATA_CHAIN_ID,
        blocks=data_blocks,
        calls=calls,
        logs=[],
        name="demo-data",
    )
    settlement = RecordedChain(
        chain_id=SETTLEMENT_CHAIN_ID,
        blocks=settlement_blocks,
        calls={},
        logs=[_commit_log(commitment)],
        name="demo-settlement",
    )
    return ChainRecording({DATA_CHAIN_ID: data, SETTLEMENT_CHAIN_ID: settlement})


def _commit_log(commitment: Commitment) -> dict[str, Any]:
    """The log the contract would emit, ABI-encoded with the real signature."""
    data = abi_encode(
        [
            "bytes32",
            "bytes32",
            "bytes32",
            "bytes32",
            "uint64",
            "uint64",
            "bytes32",
            "uint64",
            "uint64",
            "uint32",
            "string",
        ],
        [
            _bytes32(commitment.dataset_root),
            _bytes32(commitment.plan_hash),
            _bytes32(commitment.signal_hash),
            _bytes32(commitment.code_hash),
            commitment.data_chain_id,
            commitment.data_cutoff_block,
            _bytes32(commitment.data_cutoff_block_hash),
            commitment.entry_block,
            commitment.horizon_end_block,
            commitment.trial_index,
            commitment.manifest_uri,
        ],
    )
    return {
        "address": CONTRACT_ADDRESS,
        "topics": [
            SIGNAL_COMMITTED_TOPIC0,
            "0x" + commitment.signal_id[2:],
            "0x" + "00" * 12 + commitment.agent[2:],
        ],
        "data": "0x" + data.hex(),
        "blockNumber": hex(commitment.committed_at_block),
        "blockHash": header_hash(SETTLEMENT_CHAIN_ID, commitment.committed_at_block),
        "transactionHash": commitment.tx_hash,
        "logIndex": "0x0",
        "removed": False,
    }


# ------------------------------------------------------------------- helpers


def header_hash(chain_id: int, number: int) -> str:
    """A deterministic stand-in for a block hash. Synthetic, and named as such."""
    return sha256_hex(f"demo-block:{chain_id}:{number}".encode())


def synthetic_timestamp(chain_id: int, number: int) -> int:
    """Synthetic timestamps: 12 s per block from the cutoff.

    The settlement and data chains share the Unix clock — Ethereum and Sepolia
    block timestamps are both UTC — so no chain offset is applied. Only the
    *heights* differ, which is exactly why L0 compares timestamps across chains
    (``verifier.levels.check_temporal``). An artificial offset here would make the
    demo fail the cross-chain horizon check for a reason that cannot happen on a
    real chain.
    """
    return CUTOFF_TIMESTAMP + BLOCK_SECONDS * (number - CUTOFF_BLOCK)


def synthetic_header(chain_id: int, number: int) -> BlockHeader:
    """A synthetic header. Used by the fixtures that move a block reference."""
    return BlockHeader(
        chain_id=chain_id,
        number=number,
        hash=header_hash(chain_id, number),
        timestamp=synthetic_timestamp(chain_id, number),
    )


def _header(chain_id: int, number: int) -> BlockHeader:
    return synthetic_header(chain_id, number)


def _iso(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _bytes32(value: str) -> bytes:
    raw = value[2:] if value.startswith("0x") else value
    if len(raw) != 64:
        raise ValueError(f"not a 32-byte hex string: {value!r}")
    return bytes.fromhex(raw)

