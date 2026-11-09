"""Derived metrics: quantities that are functions of base metrics.

They are computed here rather than fetched, which is why they never appear in a
``DatasetManifest`` on their own — anyone holding the base series can recompute
them, and A3 stores the results in the metrics table so the executor can consume
them without arithmetic. (The executor still may not fetch; the table is data.)

Each definition states its window convention because the derived metrics are the
easiest place for a silent off-by-one to enter the pipeline.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext

from .base import (
    PRECISION,
    DataIncomplete,
    PriceSeries,
    Swap,
    dex_volume_usd,
    net_flow_usd,
)


def liquidity_change(depth_now: Decimal, depth_then: Decimal) -> Decimal:
    """``depth_now / depth_then - 1``.

    Raises ``DataIncomplete`` when the earlier depth is zero: the ratio is
    undefined, and returning infinity or a large sentinel would let an
    undefined quantity act like a strong signal.
    """
    if depth_then <= 0:
        raise DataIncomplete(f"liquidity depth at the earlier block is {depth_then}")
    with localcontext() as ctx:
        ctx.prec = PRECISION
        return depth_now / depth_then - 1


def zscore(values: Sequence[Decimal]) -> Decimal:
    """z-score of the **last** element against the whole window.

    Population standard deviation (``ddof=0``), fixed here so the writer and the
    verifier cannot disagree by a factor of ``sqrt(n/(n-1))``. Requires at least
    two points; a zero standard deviation is ``DataIncomplete`` rather than zero,
    because "no variation" and "average volume" are different facts.
    """
    if len(values) < 2:
        raise DataIncomplete(f"z-score needs >= 2 observations, got {len(values)}")
    with localcontext() as ctx:
        ctx.prec = PRECISION
        count = Decimal(len(values))
        mean = sum(values, Decimal(0)) / count
        variance = sum(((v - mean) ** 2 for v in values), Decimal(0)) / count
        if variance == 0:
            raise DataIncomplete("standard deviation is zero; z-score undefined")
        return (values[-1] - mean) / variance.sqrt()


def rolling_window_sums(
    swaps: Sequence[Swap],
    prices: PriceSeries,
    *,
    end_block: int,
    window_blocks: int,
    count: int,
    signed: bool,
) -> list[Decimal]:
    """Sums over the last ``count`` consecutive non-overlapping windows.

    Returned oldest-first, so the final element is the current window — the same
    orientation ``zscore`` expects. Because windows are half-open on the left,
    ``count`` windows span exactly ``count * window_blocks`` blocks with no
    overlap, which is what makes the z-score a comparison against *independent*
    history rather than a smoothed version of itself.
    """
    if count < 1:
        raise ValueError("count must be >= 1")
    compute = net_flow_usd if signed else dex_volume_usd
    return [
        compute(
            swaps,
            prices,
            end_block=end_block - i * window_blocks,
            window_blocks=window_blocks,
        )
        for i in range(count - 1, -1, -1)
    ]


def windowed_z(
    swaps: Sequence[Swap],
    prices: PriceSeries,
    *,
    end_block: int,
    window_blocks: int,
    count: int,
    signed: bool,
) -> Decimal:
    return zscore(
        rolling_window_sums(
            swaps,
            prices,
            end_block=end_block,
            window_blocks=window_blocks,
            count=count,
            signed=signed,
        )
    )


__all__ = [
    "liquidity_change",
    "rolling_window_sums",
    "windowed_z",
    "zscore",
]
