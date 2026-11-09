"""Metric definitions, versioned.

``metrics/1.0`` fixes four things that must never drift silently:

1. **which** six base metrics exist and what they mean economically;
2. **how** each is measured (window semantics, sampling, valuation convention);
3. **the fixed-point scale** each metric is stored at — the executor only sees
   integers (``MetricsTable.value() -> int``), because a float in the metrics
   table would make L2 replay depend on floating-point rounding;
4. the sampling interval and admissible windows.

Changing any of them is a version bump and therefore a new dataset manifest,
because the same raw chain data would otherwise produce a different number under
the same name. That is the whole point of versioning the definition rather than
the code.

Nothing here computes anything; ``base.py`` and ``derived.py`` do. This module is
the single place where a reader (or the verifier) can learn what a number means.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

METRICS_VERSION = "metrics/1.0"

#: Series sampling: one sample per 100 blocks (plan.md §C.2). A 3600-block
#: window therefore holds 36 points — enough for mean/std/zscore, cheap enough
#: that a 6-month backfill stays inside a free-tier CU budget.
SAMPLE_INTERVAL_BLOCKS = 100

#: The only two admissible lookback windows, in blocks (~12h and ~24h).
WINDOWS = (3600, 7200)

#: Fixed-point scales. ``value * 10**scale`` is what the table stores.
#: Chosen so that realistic magnitudes stay far below the JCS 2^53 limit even
#: after scaling: $1B of volume at scale 2 is 1e11, not 1e17.
SCALE_USD = 2  # cents
SCALE_PRICE = 6  # micro-USD
SCALE_RATE = 9  # parts per billion of a fraction (0.05 -> 50_000_000)
SCALE_RATIO = 9  # same, for dimensionless returns and z-scores

Kind = Literal["base", "derived"]


@dataclass(frozen=True)
class MetricSpec:
    name: str
    kind: Kind
    unit: str
    scale: int
    windowed: bool
    description: str
    rationale: str


#: The six base metrics (plan.md §C.2, "指标集与经济理由") plus the three derived
#: quantities the DSL exposes but that never enter the manifest on their own.
#:
#: ``windowed`` marks metrics whose value depends on ``window_blocks`` and must
#: therefore be stored once per admissible window; unwindowed metrics are stored
#: once per sample.
METRIC_SPECS: dict[str, MetricSpec] = {
    m.name: m
    for m in [
        MetricSpec(
            name="spot_price",
            kind="base",
            unit="quote per base (USD)",
            scale=SCALE_PRICE,
            windowed=False,
            description=(
                "Uniswap V3 sqrtPriceX96 at the pinned block, converted with both "
                "token decimals."
            ),
            rationale=(
                "The numeraire for every USD quantity and the denominator of "
                "momentum. Read as state, not as a trade price: no slippage, no fees."
            ),
        ),
        MetricSpec(
            name="price_momentum",
            kind="base",
            unit="fraction",
            scale=SCALE_RATE,
            windowed=True,
            description="spot_price(end) / spot_price(end - W) - 1 on the sampled series.",
            rationale=(
                "Trend continuation versus mean reversion is the cheapest hypothesis a "
                "7B model can express, and it needs no extra data source."
            ),
        ),
        MetricSpec(
            name="dex_volume_usd",
            kind="base",
            unit="usd",
            scale=SCALE_USD,
            windowed=True,
            description=(
                "Sum of swap notional in the window, each valued at the last sampled "
                "price at or before its block."
            ),
            rationale=(
                "Attention and liquidity consumption. Rising volume with flat depth "
                "precedes fragility."
            ),
        ),
        MetricSpec(
            name="liquidity_depth",
            kind="base",
            unit="usd",
            scale=SCALE_USD,
            windowed=False,
            description=(
                "USD value of the active band's virtual reserves: 2*L*sqrt(P) in "
                "quote-token units at the pinned block."
            ),
            rationale=(
                "A direct proxy for the cost of moving price: thinner depth means a "
                "given flow moves price further. Derived liquidity_change reads its "
                "time difference."
            ),
        ),
        MetricSpec(
            name="net_flow_usd",
            kind="base",
            unit="usd",
            scale=SCALE_USD,
            windowed=True,
            description=(
                "Signed swap notional (taker buys minus taker sells) in the window, "
                "same valuation convention as volume."
            ),
            rationale=(
                "Direction of pressure rather than its size. Volume and net flow "
                "together separate 'busy' from 'one-sided'."
            ),
        ),
        MetricSpec(
            name="borrow_rate",
            kind="base",
            unit="fraction (annualised)",
            scale=SCALE_RATE,
            windowed=False,
            description=(
                "Aave V3 getReserveData().currentVariableBorrowRate, ray (1e27) -> "
                "decimal."
            ),
            rationale=(
                "Leverage cost, and a second, structurally different venue: a "
                "DEX-only view would miss a credit shock that shows up in rates first."
            ),
        ),
        MetricSpec(
            name="liquidity_change",
            kind="derived",
            unit="fraction",
            scale=SCALE_RATIO,
            windowed=True,
            description="liquidity_depth(end) / liquidity_depth(end - W) - 1.",
            rationale=(
                "Depth level is regime-dependent; its change is the event. Liquidity "
                "leaving is the classic precondition for a price gap."
            ),
        ),
        MetricSpec(
            name="net_flow_z",
            kind="derived",
            unit="z-score",
            scale=SCALE_RATIO,
            windowed=True,
            description=(
                "z-score of the latest window's net flow against the preceding "
                "non-overlapping windows."
            ),
            rationale=(
                "Normalises flow by its own recent scale, so a threshold means the "
                "same thing in a quiet and a busy market."
            ),
        ),
        MetricSpec(
            name="volume_z",
            kind="derived",
            unit="z-score",
            scale=SCALE_RATIO,
            windowed=True,
            description=(
                "z-score of the latest window's volume against the preceding "
                "non-overlapping windows."
            ),
            rationale=(
                "Same normalisation for attention; volume z and flow z disagreeing "
                "is itself informative."
            ),
        ),
    ]
}

BASE_METRICS: tuple[str, ...] = tuple(
    m.name for m in METRIC_SPECS.values() if m.kind == "base"
)
DERIVED_METRICS: tuple[str, ...] = tuple(
    m.name for m in METRIC_SPECS.values() if m.kind == "derived"
)


def spec(name: str) -> MetricSpec:
    try:
        return METRIC_SPECS[name]
    except KeyError:
        raise KeyError(
            f"unknown metric {name!r}; {METRICS_VERSION} defines {sorted(METRIC_SPECS)}"
        ) from None


__all__ = [
    "BASE_METRICS",
    "DERIVED_METRICS",
    "METRICS_VERSION",
    "METRIC_SPECS",
    "SAMPLE_INTERVAL_BLOCKS",
    "SCALE_PRICE",
    "SCALE_RATE",
    "SCALE_RATIO",
    "SCALE_USD",
    "WINDOWS",
    "Kind",
    "MetricSpec",
    "spec",
]
