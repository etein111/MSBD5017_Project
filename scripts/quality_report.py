"""Decode a completed B1 backfill and check every metric input (B6 acceptance)."""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from agent.metrics import PoolSnapshot
from agent.metrics.base import borrow_rate, liquidity_depth_usd, spot_price
from data.quality import POOLS, DecodedInputs, decode_inputs
from schemas.envelope import DataEnvelope

SAMPLE_INTERVAL = 100
# Loose sanity bands; a value outside them points at a decoding or unit error.
PRICE_BANDS = {
    "WETH": (Decimal(100), Decimal(100_000)),
    "WBTC": (Decimal(1_000), Decimal(1_000_000)),
}
MAX_SAMPLE_JUMP = Decimal("0.2")
MAX_BORROW_APR = Decimal(1)


def _config(db: sqlite3.Connection) -> tuple[int, int]:
    row = db.execute("SELECT spec FROM config WHERE id = 1").fetchone()
    if row is None:
        raise ValueError("missing B1 configuration")
    _, start, end, *_ = json.loads(row[0])
    return start, end


def _tick(snapshot: PoolSnapshot) -> int:
    """Uniswap V3 tick of a sample: ``floor(log_1.0001(raw price))``, for diagnostics."""
    return math.floor(2 * math.log(snapshot.sqrt_price_x96 / 2**96) / math.log(1.0001))


def _envelopes(db: sqlite3.Connection) -> Iterator[DataEnvelope]:
    for (payload,) in db.execute("SELECT payload FROM envelopes ORDER BY id"):
        yield DataEnvelope.model_validate_json(payload)


def check_asset(
    decoded: DecodedInputs, asset: str, start: int, end: int
) -> tuple[dict, list[str]]:
    """Return summary statistics and failed checks for one decoded asset."""
    failures = []
    heights = [snapshot.block_number for snapshot in decoded.snapshots]
    expected = list(range(start, end + 1, SAMPLE_INTERVAL))
    if heights != expected:
        failures.append(f"snapshot heights are not every {SAMPLE_INTERVAL} blocks from {start}")
    if sorted(decoded.borrow_rates) != heights:
        failures.append("borrow-rate samples do not match snapshot heights")

    prices = [spot_price(snapshot) for snapshot in decoded.snapshots]
    low, high = PRICE_BANDS[asset]
    if not all(low <= price <= high for price in prices):
        failures.append(f"spot price outside [{low}, {high}]")
    jumps = [abs(b / a - 1) for a, b in zip(prices, prices[1:], strict=False)]
    big = sum(jump > MAX_SAMPLE_JUMP for jump in jumps)
    if big:
        failures.append(f"{big} sample-to-sample price moves exceed {MAX_SAMPLE_JUMP:%}")
    if any(snapshot.liquidity == 0 for snapshot in decoded.snapshots):
        failures.append("zero active liquidity at a sample block")

    rates = [borrow_rate(value) for value in decoded.borrow_rates.values()]
    if not all(0 < rate < MAX_BORROW_APR for rate in rates):
        failures.append(f"borrow APR outside (0, {MAX_BORROW_APR})")

    swaps = decoded.swaps
    if not swaps:
        failures.append("no swaps decoded")
    if any(not start <= swap.block_number <= end for swap in swaps):
        failures.append("swap outside the dataset range")
    if any(swap.amount_base <= 0 for swap in swaps):
        failures.append("non-positive swap amount")
    # Uniswap V3 rejects a zero-liquidity Mint, so a zero delta is a Burn(0):
    # the standard "poke" that settles fees owed without moving liquidity.
    changes = decoded.liquidity_changes

    sides = Counter(swap.side for swap in swaps)
    depth = [liquidity_depth_usd(snapshot) for snapshot in decoded.snapshots]
    jump_at = max(range(len(jumps)), key=jumps.__getitem__, default=None)
    depth_at = max(range(len(depth)), key=depth.__getitem__)
    # liquidity_depth_usd is local depth (the band around the current tick), so a
    # large depth move is usually the price leaving a concentrated range, not LPs
    # leaving. Report the price move at the same step so the two can be read
    # together; not a failure, because JIT liquidity moves depth legitimately too.
    depth_moves = [
        abs(b / a - 1) if a else Decimal(0) for a, b in zip(depth, depth[1:], strict=False)
    ]
    depth_jump_at = max(range(len(depth_moves)), key=depth_moves.__getitem__, default=None)
    summary = {
        "snapshots": len(decoded.snapshots),
        "swaps": len(swaps),
        "buys": sides["buy"],
        "sells": sides["sell"],
        "swap_base_volume": str(sum((swap.amount_base for swap in swaps), Decimal(0))),
        "mints": sum(change.liquidity_delta > 0 for change in changes),
        "burns": sum(change.liquidity_delta < 0 for change in changes),
        "fee_pokes": sum(change.liquidity_delta == 0 for change in changes),
        "price_first": f"{prices[0]:.2f}",
        "price_last": f"{prices[-1]:.2f}",
        "price_min": f"{min(prices):.2f}",
        "price_max": f"{max(prices):.2f}",
        "max_sample_move": f"{max(jumps, default=Decimal(0)):.4%}",
        "max_sample_move_block": (
            None if jump_at is None else decoded.snapshots[jump_at + 1].block_number
        ),
        "depth_usd_min": f"{min(depth):.0f}",
        "depth_usd_median": f"{sorted(depth)[len(depth) // 2]:.0f}",
        "depth_usd_max": f"{max(depth):.0f}",
        "depth_usd_max_block": decoded.snapshots[depth_at].block_number,
        "max_depth_move": f"{max(depth_moves, default=Decimal(0)):.4%}",
        "max_depth_move_block": (
            None if depth_jump_at is None else decoded.snapshots[depth_jump_at + 1].block_number
        ),
        "price_move_at_max_depth_move": (
            None if depth_jump_at is None
            else f"{prices[depth_jump_at + 1] / prices[depth_jump_at] - 1:+.4%}"
        ),
        "tick_move_at_max_depth_move": (
            None if depth_jump_at is None
            else _tick(decoded.snapshots[depth_jump_at + 1])
            - _tick(decoded.snapshots[depth_jump_at])
        ),
        "borrow_apr_min": f"{min(rates):.4%}",
        "borrow_apr_max": f"{max(rates):.4%}",
    }
    return summary, failures


def report(database: Path) -> dict:
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        start, end = _config(db)
        result: dict = {"database": str(database), "start_block": start, "end_block": end}
        for asset in POOLS:
            decoded = decode_inputs(_envelopes(db), asset)
            summary, failures = check_asset(decoded, asset, start, end)
            result[asset] = {**summary, "failures": failures}
    result["passed"] = not any(result[asset]["failures"] for asset in POOLS)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("databases", type=Path, nargs="+")
    args = parser.parse_args()
    results = [report(path) for path in args.databases]
    print(json.dumps(results, indent=2))
    return 0 if all(result["passed"] for result in results) else 1


if __name__ == "__main__":
    sys.exit(main())
