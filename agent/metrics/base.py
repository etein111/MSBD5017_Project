"""The six base metrics, as pure functions over decoded inputs.

Everything here is deterministic and network-free: Track B decodes events and
state into the dataclasses below, and these functions turn them into numbers.
That separation is deliberate — the verifier must be able to recompute a metric
from the manifest's raw responses without trusting *our* decoder, so the decoder
and the metric must be separable pieces.

Two conventions are fixed here and must be quoted whenever a number is reported:

**Valuation.** A swap is valued at the last sampled ``spot_price`` at or before
its own block, never at the window's end price. End-price valuation would make
``dex_volume_usd`` depend on where the window happens to close, which is a
choice the analyst makes *after* seeing the price path — a subtle look-ahead.

**Windows are half-open on the left:** ``(end - W, end]``. Consecutive windows
therefore partition history exactly, with no block counted twice.

All arithmetic is ``Decimal`` under an explicit context precision, because the
same inputs must produce the same digits on any machine (L2 replay).
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from fractions import Fraction
from typing import Literal

from .definitions import METRIC_SPECS, SCALE_RATE

#: Decimal context precision. 60 digits is far beyond what any metric needs; the
#: point is that it is *fixed*, so a platform's default context cannot change a
#: result.
PRECISION = 60


class DataIncomplete(Exception):
    """A required sample or input is missing.

    plan.md §C.3: do not interpolate. The signal is marked ``DATA_INCOMPLETE``
    and counted as a failure, because a filled-in number is indistinguishable
    from a measured one once it is in the table.
    """


@dataclass(frozen=True)
class PoolSnapshot:
    """State read from a Uniswap V3 pool at one pinned block."""

    block_number: int
    sqrt_price_x96: int
    liquidity: int
    decimals0: int
    decimals1: int
    base_is_token0: bool

    def __post_init__(self) -> None:
        if self.sqrt_price_x96 <= 0:
            raise ValueError("sqrtPriceX96 must be positive")
        if self.liquidity < 0:
            raise ValueError("liquidity must be non-negative")

    # ---------------------------------------------------------------- derived

    @property
    def ratio(self) -> Fraction:
        """``token1 human / token0 human`` — exact, as a rational.

        Exactness is not pedantry here. ``sqrtPriceX96`` is a 160-bit integer;
        squaring it in ``Decimal`` rounds at the context precision, and a price
        of $400 then comes back as ``400.0000000000000000000000000000000000…``
        with a tail in the 60th digit. Every equality check downstream (and the
        verifier's replay) would then disagree with a hand computation. A
        ``Fraction`` keeps the numerator and denominator as integers, so the
        only rounding left is the single conversion to ``Decimal`` at the end.
        """
        exponent = self.decimals0 - self.decimals1
        return Fraction(self.sqrt_price_x96**2, 1 << 192) * Fraction(10) ** exponent

    @property
    def token1_per_token0(self) -> Decimal:
        return _to_decimal(self.ratio)

    @property
    def quote_is_token1(self) -> bool:
        return self.base_is_token0


@dataclass(frozen=True)
class Swap:
    """One decoded ``Swap`` event, expressed in the base asset.

    ``side`` is the *taker* direction: ``buy`` means the taker bought the base
    asset (base flowed out of the pool). plan.md §C.3 forbids inferring this
    from ``sender``; it comes from the sign of the amount of the base token.
    """

    block_number: int
    side: Literal["buy", "sell"]
    amount_base: Decimal


class PriceSeries:
    """Sampled ``spot_price`` series, addressed by block.

    Lookup is "last sample at or before", never interpolation: the sample is a
    measurement, and the gap between samples is not evidence about the gap.
    """

    def __init__(self, samples: Sequence[tuple[int, Decimal]]) -> None:
        if not samples:
            raise ValueError("price series is empty")
        ordered = sorted(samples)
        blocks = [b for b, _ in ordered]
        if len(set(blocks)) != len(blocks):
            raise ValueError("duplicate block in price series")
        for _, price in ordered:
            if price <= 0:
                raise ValueError("price must be positive")
        self._blocks = blocks
        self._prices = [p for _, p in ordered]

    def price_at(self, block_number: int) -> Decimal:
        index = bisect_right(self._blocks, block_number) - 1
        if index < 0:
            raise DataIncomplete(f"no price sample at or before block {block_number}")
        return self._prices[index]

    @property
    def first_block(self) -> int:
        return self._blocks[0]


# ------------------------------------------------------------------ base metrics


def _to_decimal(value: Fraction) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = PRECISION
        return Decimal(value.numerator) / Decimal(value.denominator)


def spot_price(snapshot: PoolSnapshot) -> Decimal:
    return _to_decimal(snapshot.ratio if snapshot.base_is_token0 else 1 / snapshot.ratio)


def liquidity_depth_usd(snapshot: PoolSnapshot) -> Decimal:
    """USD value of the active band's virtual reserves.

    For active liquidity ``L`` the pool behaves like constant product with
    reserves ``x = L/sqrt(P)`` and ``y = L*sqrt(P)``, so the band's value at the
    current price is ``x*P + y = 2*L*sqrt(P)`` — in raw quote units, then
    divided by the quote token's decimals.

    This is a *local* depth measure: it says how much value sits in the band
    around the current tick, not how far the price can be pushed. Stated as such
    in the report rather than presented as full-book depth.
    """
    with localcontext() as ctx:
        ctx.prec = PRECISION
        root = Decimal(snapshot.sqrt_price_x96) / Decimal(1 << 96)
        if snapshot.quote_is_token1:
            raw = 2 * Decimal(snapshot.liquidity) * root
            return raw / Decimal(10) ** snapshot.decimals1
        raw = 2 * Decimal(snapshot.liquidity) / root
        return raw / Decimal(10) ** snapshot.decimals0


def price_momentum(prices: PriceSeries, *, end_block: int, window_blocks: int) -> Decimal:
    if window_blocks <= 0:
        raise ValueError("window_blocks must be positive")
    now = prices.price_at(end_block)
    then = prices.price_at(end_block - window_blocks)
    with localcontext() as ctx:
        ctx.prec = PRECISION
        return now / then - 1


def _in_window(swaps: Sequence[Swap], end_block: int, window_blocks: int):
    lower = end_block - window_blocks
    for swap in swaps:
        if lower < swap.block_number <= end_block:
            yield swap


def dex_volume_usd(
    swaps: Sequence[Swap], prices: PriceSeries, *, end_block: int, window_blocks: int
) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = PRECISION
        total = Decimal(0)
        for swap in _in_window(swaps, end_block, window_blocks):
            total += swap.amount_base * prices.price_at(swap.block_number)
        return total


def net_flow_usd(
    swaps: Sequence[Swap], prices: PriceSeries, *, end_block: int, window_blocks: int
) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = PRECISION
        total = Decimal(0)
        for swap in _in_window(swaps, end_block, window_blocks):
            signed = swap.amount_base if swap.side == "buy" else -swap.amount_base
            total += signed * prices.price_at(swap.block_number)
        return total


def borrow_rate(current_variable_borrow_rate_ray: int) -> Decimal:
    """Aave V3 rate in ray (1e27), annualised, to a decimal fraction."""
    if current_variable_borrow_rate_ray < 0:
        raise ValueError("borrow rate must be non-negative")
    with localcontext() as ctx:
        ctx.prec = PRECISION
        return Decimal(current_variable_borrow_rate_ray) / Decimal(10) ** 27


# ------------------------------------------------------------------ fixed point


def to_fixed(value: Decimal, scale: int) -> int:
    """Quantise to the table's integer representation, half-to-even.

    Half-to-even rather than half-up because it is unbiased over many values and
    is what ``decimal`` implements natively; the choice is fixed here so it
    cannot drift between the writer and the verifier.
    """
    with localcontext() as ctx:
        ctx.prec = PRECISION
        scaled = value.scaleb(scale)
        return int(scaled.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def from_fixed(value: int, scale: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = PRECISION
        return Decimal(value).scaleb(-scale)


def to_table_value(name: str, value: Decimal) -> int:
    return to_fixed(value, METRIC_SPECS[name].scale)


def rate_to_ppb(fraction: Decimal) -> int:
    """Convenience for rates that are already in the ``SCALE_RATE`` domain."""
    return to_fixed(fraction, SCALE_RATE)


__all__ = [
    "PRECISION",
    "DataIncomplete",
    "PoolSnapshot",
    "PriceSeries",
    "Swap",
    "borrow_rate",
    "dex_volume_usd",
    "from_fixed",
    "liquidity_depth_usd",
    "net_flow_usd",
    "price_momentum",
    "rate_to_ppb",
    "spot_price",
    "to_fixed",
    "to_table_value",
]
