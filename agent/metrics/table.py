"""``MetricsTable`` — the only data the executor is allowed to read.

The table is built once per (asset, cutoff) from decoded inputs, frozen, and
never mutated. Three properties matter and each has a reason:

**Determinism.** Same inputs ⇒ same integers ⇒ same ``table_hash()``, on any
machine. That is what lets the verifier replay ``execute(plan, metrics)``
without trusting our storage format.

**Integers only.** ``MetricsTable.value()`` and ``.series()`` return ``int``
(plan.md §G4). Every metric is stored at the fixed-point scale declared in
``definitions.py``; a float here would make replay depend on FP rounding, and a
float would also be refused by the hasher anyway.

**A single block axis.** Every series shares one tuple of sample blocks, so a
transform's window is a window on the *same* grid for every metric. Series are
oldest-first and end exactly at ``as_of_block`` — build a table whose last
sample is later than the cutoff and the PIT claim is gone, so that is rejected
rather than trimmed.

History requirement: a z-score compares the last window against ``z_count``
non-overlapping windows, so the table needs ``z_count * max(WINDOWS)`` blocks of
history before the first usable sample. Supplying less is a build error with the
shortfall named, not a silently shorter series.

An undefined derived value is a build error, not a zero. A z-score over windows
with no variation, or a liquidity ratio over a zero denominator, means the data
cannot support the number; plan.md §C.3 says such a signal is
``DATA_INCOMPLETE``. Writing 0 instead would put "exactly average" and "no
trading" in the same cell, and the executor could not tell them apart.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from schemas.canon import sha256_payload

from .base import (
    DataIncomplete,
    PoolSnapshot,
    PriceSeries,
    Swap,
    borrow_rate,
    dex_volume_usd,
    liquidity_depth_usd,
    net_flow_usd,
    price_momentum,
    spot_price,
    to_table_value,
)
from .definitions import (
    METRIC_SPECS,
    METRICS_VERSION,
    SAMPLE_INTERVAL_BLOCKS,
    WINDOWS,
    spec,
)
from .derived import liquidity_change, windowed_z

SCHEMA_VERSION = "metrics-table/1.0"

#: How many non-overlapping windows a z-score is computed against. Part of the
#: metric definition: changing it changes ``volume_z``/``net_flow_z`` values
#: under the same name, so it is frozen with ``metrics/1.0``.
Z_HISTORY_WINDOWS = 4

_WINDOW_SERIES: dict[str, tuple[int, ...]] = {
    name: tuple(WINDOWS) if m.windowed else (0,) for name, m in METRIC_SPECS.items()
}


@dataclass(frozen=True)
class Column:
    metric: str
    window_blocks: int
    scale: int
    unit: str


@dataclass(frozen=True)
class MetricsTable:
    """Frozen integer table. Implements ``agent.executor.MetricsTable``."""

    asset: str
    as_of_block: int
    sample_blocks: tuple[int, ...]
    interval: int
    values: Mapping[tuple[str, int], tuple[int, ...]] = field(repr=False)

    # ------------------------------------------------------------------ reads

    def series(self, metric: str, window_blocks: int = 0) -> tuple[int, ...]:
        return self.values[self._key(metric, window_blocks)]

    def value(self, metric: str, window_blocks: int = 0) -> int:
        series = self.series(metric, window_blocks)
        if not series:
            raise DataIncomplete(f"{metric} has no samples")
        return series[-1]

    def _key(self, metric: str, window_blocks: int) -> tuple[str, int]:
        metric_spec = spec(metric)
        if metric_spec.windowed:
            if window_blocks not in WINDOWS:
                raise KeyError(
                    f"{metric} is windowed; window_blocks must be one of {WINDOWS}, "
                    f"got {window_blocks}"
                )
            return (metric, window_blocks)
        # Unwindowed metrics ignore the window: ``spot_price`` at a 3600-block
        # feature is the same number as at 7200, and pretending otherwise would
        # invite a mismatch between plan and table.
        return (metric, 0)

    # ------------------------------------------------------------- structure

    @staticmethod
    def columns() -> tuple[Column, ...]:
        """Column order is part of the format: ``METRIC_SPECS`` order, then window."""
        out: list[Column] = []
        for metric_spec in METRIC_SPECS.values():
            for window in _WINDOW_SERIES[metric_spec.name]:
                out.append(
                    Column(
                        metric=metric_spec.name,
                        window_blocks=window,
                        scale=metric_spec.scale,
                        unit=metric_spec.unit,
                    )
                )
        return tuple(out)

    def payload(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "metrics_version": METRICS_VERSION,
            "asset": self.asset,
            "as_of_block": self.as_of_block,
            "sample_interval_blocks": self.interval,
            "sample_blocks": list(self.sample_blocks),
            "series": {
                f"{metric}|{window}": list(values)
                for (metric, window), values in sorted(self.values.items())
            },
        }

    def table_hash(self) -> str:
        return sha256_payload(self.payload())


# ---------------------------------------------------------------------- build


def build_table(
    *,
    asset: str,
    as_of_block: int,
    snapshots: Sequence[PoolSnapshot],
    swaps: Sequence[Swap],
    borrow_rates: Mapping[int, int],
    z_count: int = Z_HISTORY_WINDOWS,
) -> MetricsTable:
    """Build the frozen table for one asset at one cutoff.

    ``snapshots`` must sit on a contiguous ``SAMPLE_INTERVAL_BLOCKS`` grid whose
    last entry is exactly ``as_of_block``; ``borrow_rates`` maps every one of
    those blocks to an Aave ray value. Gaps are rejected instead of carried: a
    table with a hole would still hash and replay, which is precisely the
    failure mode PIT is meant to prevent.
    """
    snaps = sorted(snapshots, key=lambda s: s.block_number)
    if not snaps:
        raise ValueError("no snapshots")
    blocks = tuple(s.block_number for s in snaps)
    if len(set(blocks)) != len(blocks):
        raise ValueError("duplicate snapshot block")
    if blocks[-1] != as_of_block:
        raise ValueError(
            f"last snapshot is {blocks[-1]}, table cutoff is {as_of_block}: "
            "the table must end exactly at the cutoff"
        )
    for earlier, later in zip(blocks, blocks[1:], strict=False):
        if later - earlier != SAMPLE_INTERVAL_BLOCKS:
            raise ValueError(
                f"snapshot grid is not contiguous: {earlier} -> {later} "
                f"(expected step {SAMPLE_INTERVAL_BLOCKS})"
            )
    missing_rates = [b for b in blocks if b not in borrow_rates]
    if missing_rates:
        raise ValueError(f"borrow rate missing at blocks {missing_rates[:5]}")

    first_block = blocks[0]
    for swap in swaps:
        if swap.block_number > as_of_block:
            raise ValueError(f"swap at block {swap.block_number} is after the cutoff")

    if z_count < 2:
        raise ValueError("z_count must be >= 2")

    needed = z_count * max(WINDOWS)
    axis = tuple(b for b in blocks if b - first_block >= needed)
    if len(axis) < 2:
        raise DataIncomplete(
            f"need at least {needed + SAMPLE_INTERVAL_BLOCKS} blocks of history "
            f"({needed // SAMPLE_INTERVAL_BLOCKS + 1} samples) for {z_count} "
            f"z-score windows of {max(WINDOWS)}; got {blocks[-1] - first_block} blocks"
        )

    by_block = {s.block_number: s for s in snaps}
    depth = {s.block_number: liquidity_depth_usd(s) for s in snaps}
    prices = PriceSeries([(s.block_number, spot_price(s)) for s in snaps])

    # Deterministic summation order. Decimal addition rounds at PRECISION, so
    # the *order* of a long sum can change the last digit; sorting by a total
    # key makes the table independent of how the caller happened to list swaps.
    ordered_swaps = sorted(swaps, key=lambda s: (s.block_number, s.side, str(s.amount_base)))

    values: dict[tuple[str, int], tuple[int, ...]] = {}

    values[("spot_price", 0)] = tuple(
        to_table_value("spot_price", spot_price(by_block[b])) for b in axis
    )
    values[("liquidity_depth", 0)] = tuple(
        to_table_value("liquidity_depth", depth[b]) for b in axis
    )
    values[("borrow_rate", 0)] = tuple(
        to_table_value("borrow_rate", borrow_rate(borrow_rates[b])) for b in axis
    )

    for window in WINDOWS:
        values[("price_momentum", window)] = tuple(
            to_table_value(
                "price_momentum",
                price_momentum(prices, end_block=b, window_blocks=window),
            )
            for b in axis
        )
        values[("dex_volume_usd", window)] = tuple(
            to_table_value(
                "dex_volume_usd",
                dex_volume_usd(ordered_swaps, prices, end_block=b, window_blocks=window),
            )
            for b in axis
        )
        values[("net_flow_usd", window)] = tuple(
            to_table_value(
                "net_flow_usd",
                net_flow_usd(ordered_swaps, prices, end_block=b, window_blocks=window),
            )
            for b in axis
        )
        values[("liquidity_change", window)] = tuple(
            to_table_value(
                "liquidity_change", liquidity_change(depth[b], depth[b - window])
            )
            for b in axis
        )
        values[("volume_z", window)] = tuple(
            to_table_value(
                "volume_z",
                windowed_z(
                    ordered_swaps,
                    prices,
                    end_block=b,
                    window_blocks=window,
                    count=z_count,
                    signed=False,
                ),
            )
            for b in axis
        )
        values[("net_flow_z", window)] = tuple(
            to_table_value(
                "net_flow_z",
                windowed_z(
                    ordered_swaps,
                    prices,
                    end_block=b,
                    window_blocks=window,
                    count=z_count,
                    signed=True,
                ),
            )
            for b in axis
        )

    return MetricsTable(
        asset=asset,
        as_of_block=as_of_block,
        sample_blocks=axis,
        interval=SAMPLE_INTERVAL_BLOCKS,
        values=values,
    )


__all__ = [
    "SCHEMA_VERSION",
    "Z_HISTORY_WINDOWS",
    "Column",
    "MetricsTable",
    "build_table",
]
