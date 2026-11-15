"""Decode pinned mainnet envelopes into Track A's metric inputs."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, localcontext

from agent.metrics import PoolSnapshot, Swap
from agent.tools.context import parse_block, resolve_block
from agent.tools.provider import Provider
from data.fetcher import AAVE_POOL, EVENT_TOPICS, LIQUIDITY, POOL_ASSETS, RESERVE, SLOT0
from schemas.canon import keccak256_hex
from schemas.envelope import DataEnvelope

USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
_HEX = re.compile(r"0x[0-9a-fA-F]*")


@dataclass(frozen=True)
class PoolSpec:
    address: str
    base_address: str
    base_decimals: int
    base_is_token0: bool

    @property
    def tokens(self) -> tuple[tuple[str, int], tuple[str, int]]:
        base = (self.base_address, self.base_decimals)
        quote = (USDC, 6)
        return (base, quote) if self.base_is_token0 else (quote, base)


POOLS = {
    "WETH": PoolSpec(POOL_ASSETS[0][0], "0x" + POOL_ASSETS[0][1], 18, False),
    "WBTC": PoolSpec(POOL_ASSETS[1][0], "0x" + POOL_ASSETS[1][1], 8, True),
}


@dataclass(frozen=True)
class LiquidityChange:
    block_number: int
    tick_lower: int
    tick_upper: int
    liquidity_delta: int


@dataclass(frozen=True)
class DecodedInputs:
    snapshots: tuple[PoolSnapshot, ...]
    swaps: tuple[Swap, ...]
    borrow_rates: dict[int, int]
    liquidity_changes: tuple[LiquidityChange, ...]


def _words(value: object, count: int) -> list[int]:
    if not isinstance(value, str) or not _HEX.fullmatch(value) or len(value) != 2 + 64 * count:
        raise ValueError(f"expected {count} ABI words")
    return [int(value[i:i + 64], 16) for i in range(2, len(value), 64)]


def _uint(value: int, bits: int) -> int:
    if value >= 1 << bits:
        raise ValueError(f"value exceeds uint{bits}")
    return value


def _signed(value: int, bits: int) -> int:
    if value >= 1 << 255:
        value -= 1 << 256
    if not -(1 << (bits - 1)) <= value < 1 << (bits - 1):
        raise ValueError(f"invalid int{bits} sign extension")
    return value


def _quantity(value: object) -> int:
    if not isinstance(value, str) or not _HEX.fullmatch(value) or len(value) <= 2:
        raise ValueError("expected a hexadecimal RPC quantity")
    return int(value, 16)


def _decode_log(
    log: object, pool: PoolSpec, envelope: DataEnvelope, start: int
) -> tuple[tuple[int, int], Swap | LiquidityChange | None]:
    if not isinstance(log, dict):
        raise ValueError("expected a log object")
    if log.get("address") != pool.address or log.get("removed") is not False:
        raise ValueError("log has the wrong pool or is marked removed")
    height = _quantity(log.get("blockNumber"))
    if not start <= height <= envelope.block_number:
        raise ValueError("log is outside its requested block range")
    if height == envelope.block_number and log.get("blockHash") != envelope.block_hash:
        raise ValueError("log hash differs from its page-end block hash")
    index = _quantity(log.get("logIndex"))
    topics = log.get("topics")
    if not isinstance(topics, list) or not topics:
        raise ValueError("log has no event topic")
    topic = topics[0]
    swap, mint, burn = EVENT_TOPICS
    if topic == swap and len(topics) == 3:
        raw0, raw1, price, liquidity, tick = _words(log.get("data"), 5)
        amount0, amount1 = _signed(raw0, 256), _signed(raw1, 256)
        if amount0 * amount1 > 0 or not _uint(price, 160):
            raise ValueError("invalid swap deltas or price")
        _uint(liquidity, 128)
        _signed(tick, 24)
        base = amount0 if pool.base_is_token0 else amount1
        with localcontext() as context:
            context.prec = 80
            amount = Decimal(abs(base)).scaleb(-pool.base_decimals)
        event = Swap(height, "buy" if base < 0 else "sell", amount) if base else None
        return (height, index), event
    if topic in (mint, burn) and len(topics) == 4:
        lower, upper = (_signed(_words(word, 1)[0], 24) for word in topics[2:4])
        words = _words(log.get("data"), 4 if topic == mint else 3)
        liquidity = _uint(words[-3], 128)
        if not -887272 <= lower < upper <= 887272:
            raise ValueError("invalid liquidity position tick range")
        delta = liquidity if topic == mint else -liquidity
        return (height, index), LiquidityChange(height, lower, upper, delta)
    raise ValueError("unexpected event topic or ABI layout")


def decode_inputs(envelopes: Iterable[DataEnvelope], asset: str) -> DecodedInputs:
    """Decode one asset from B1, rejecting duplicate or incomplete samples."""
    pool = POOLS[asset]
    reserve = RESERVE + pool.base_address[2:].zfill(64)
    calls = {(pool.address, SLOT0), (pool.address, LIQUIDITY), (AAVE_POOL, reserve)}
    samples: dict[int, dict[str, int]] = {}
    hashes: dict[int, str] = {}
    events: dict[tuple[int, int], Swap | LiquidityChange | None] = {}
    for envelope in envelopes:
        if envelope.chain_id != 1:
            raise ValueError("configured pools require Ethereum mainnet")
        params = envelope.params
        if envelope.method == "eth_getLogs" and params.get("address") == pool.address:
            if resolve_block(params, tool=envelope.method, cutoff=envelope.block_number) != (
                envelope.block_number
            ):
                raise ValueError("log page height differs from its envelope")
            start = parse_block(
                params["fromBlock"], tool=envelope.method, field="fromBlock",
                cutoff=envelope.block_number,
            )
            if not isinstance(envelope.response, list):
                raise ValueError("log response must be an array")
            for log in envelope.response:
                key, event = _decode_log(log, pool, envelope, start)
                if key in events:
                    raise ValueError(f"duplicate log at block/index {key}")
                events[key] = event
        if envelope.method == "eth_call" and (params.get("to"), params.get("data")) in calls:
            height = resolve_block(params, tool=envelope.method, cutoff=envelope.block_number)
            if height != envelope.block_number:
                raise ValueError("sample height differs from its envelope")
            if hashes.setdefault(height, envelope.block_hash) != envelope.block_hash:
                raise ValueError(f"state samples span different block hashes at {height}")
            selector = params["data"]
            sample = samples.setdefault(height, {})
            if selector in sample:
                raise ValueError(f"duplicate state sample at block {height}")
            if selector == SLOT0:
                sample[selector] = _uint(_words(envelope.response, 7)[0], 160)
            elif selector == LIQUIDITY:
                sample[selector] = _uint(_words(envelope.response, 1)[0], 128)
            else:
                sample[selector] = _uint(_words(envelope.response, 15)[4], 128)

    snapshots = []
    rates = {}
    if not samples:
        raise ValueError(f"no state samples for {asset}")
    for height, sample in sorted(samples.items()):
        if set(sample) != {SLOT0, LIQUIDITY, reserve}:
            raise ValueError(f"incomplete state sample at block {height}")
        (_, decimals0), (_, decimals1) = pool.tokens
        snapshots.append(PoolSnapshot(
            height, sample[SLOT0], sample[LIQUIDITY], decimals0, decimals1, pool.base_is_token0,
        ))
        rates[height] = sample[reserve]
    ordered = [event for _, event in sorted(events.items())]
    return DecodedInputs(
        tuple(snapshots), tuple(event for event in ordered if isinstance(event, Swap)), rates,
        tuple(event for event in ordered if isinstance(event, LiquidityChange)),
    )


def verify_contract_metadata(provider: Provider, block: int) -> str:
    """Check pinned token identity and decimals, and return the Aave implementation."""
    tag = hex(block)
    for pool in POOLS.values():
        for selector, (address, decimals) in zip(
            ("0x0dfe1681", "0xd21220a7"), pool.tokens, strict=True
        ):
            token = provider.call(
                "eth_call", {"to": pool.address, "data": selector, "tag": tag}, block
            ).result
            if _words(token, 1)[0] != int(address, 16):
                raise ValueError(f"unexpected token order in pool {pool.address}")
            precision = provider.call(
                "eth_call", {"to": address, "data": "0x313ce567", "tag": tag}, block
            ).result
            if _words(precision, 1)[0] != decimals:
                raise ValueError(f"unexpected decimals for token {address}")

    slot = hex(int(keccak256_hex(b"eip1967.proxy.implementation"), 16) - 1)
    storage = provider.call(
        "eth_getStorageAt", {"address": AAVE_POOL, "position": slot, "tag": tag}, block
    ).result
    value = _uint(_words(storage, 1)[0], 160)
    implementation = f"0x{value:040x}"
    code = provider.call(
        "eth_getCode", {"address": implementation, "tag": tag}, block
    ).result
    if not value or not isinstance(code, str) or not _HEX.fullmatch(code) or len(code) <= 2:
        raise ValueError("Aave implementation has no code at the sampled block")
    return implementation
