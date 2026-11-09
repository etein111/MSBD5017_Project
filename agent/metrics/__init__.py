"""A2 — the metric set (Track A).

Import surface: definitions (what a number means), base (how it is measured),
derived (what is computed from measurements). A3 builds the table on top.
"""

from .base import (
    DataIncomplete,
    PoolSnapshot,
    PriceSeries,
    Swap,
    borrow_rate,
    dex_volume_usd,
    from_fixed,
    liquidity_depth_usd,
    net_flow_usd,
    price_momentum,
    spot_price,
    to_fixed,
    to_table_value,
)
from .definitions import (
    BASE_METRICS,
    DERIVED_METRICS,
    METRIC_SPECS,
    METRICS_VERSION,
    SAMPLE_INTERVAL_BLOCKS,
    WINDOWS,
    MetricSpec,
    spec,
)
from .derived import liquidity_change, rolling_window_sums, windowed_z, zscore
from .table import Column, MetricsTable, build_table

__all__ = [
    "BASE_METRICS",
    "DERIVED_METRICS",
    "METRICS_VERSION",
    "METRIC_SPECS",
    "SAMPLE_INTERVAL_BLOCKS",
    "WINDOWS",
    "DataIncomplete",
    "MetricSpec",
    "PoolSnapshot",
    "PriceSeries",
    "Column",
    "MetricsTable",
    "Swap",
    "borrow_rate",
    "build_table",
    "dex_volume_usd",
    "from_fixed",
    "liquidity_change",
    "liquidity_depth_usd",
    "net_flow_usd",
    "price_momentum",
    "rolling_window_sums",
    "spec",
    "spot_price",
    "to_fixed",
    "to_table_value",
    "windowed_z",
    "zscore",
]
