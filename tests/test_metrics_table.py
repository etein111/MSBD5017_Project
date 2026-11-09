"""A3 acceptance: the frozen ``MetricsTable``.

Things that must hold, and the test that says so:

* fixed columns and their order → ``test_columns_are_fixed``
* same inputs, same integers, same hash — including across input permutations
  → ``test_hash_is_independent_of_swap_input_order``
* integers only, never floats → ``test_payload_contains_no_floats``
* the table ends exactly at the cutoff and never past it → the validation tests
* a value can be recomputed by hand from the documented convention
  → ``test_volume_matches_a_hand_sum``
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from agent.metrics import (
    METRIC_SPECS,
    DataIncomplete,
    PoolSnapshot,
    Swap,
    build_table,
    to_table_value,
)
from agent.metrics.definitions import WINDOWS
from agent.metrics.table import Z_HISTORY_WINDOWS, MetricsTable

AS_OF = 30_000
STEP = 100
PRICE = 400  # USDC per WETH
SQRT_X96 = 50_000 * (1 << 96)


def _snapshots(first: int = 0, last: int = AS_OF) -> list[PoolSnapshot]:
    return [
        PoolSnapshot(
            block_number=block,
            sqrt_price_x96=SQRT_X96,
            liquidity=10**18,
            decimals0=6,
            decimals1=18,
            base_is_token0=False,
        )
        for block in range(first, last + 1, STEP)
    ]


def _swaps() -> list[Swap]:
    """One swap per sample, sized so both volume and net flow vary by window.

    Buys use one size cycle and sells another; a symmetric fixture (equal buy and
    sell sizes) would make net flow zero in every window and the z-score
    undefined — which is a real failure mode of the builder, but not the one this
    module is testing.
    """
    out = []
    for index, block in enumerate(range(0, AS_OF + 1, STEP)):
        if index % 2 == 0:
            out.append(Swap(block, "buy", Decimal(index % 7 + 1) / Decimal(100)))
        else:
            out.append(Swap(block, "sell", Decimal(index % 5 + 1) / Decimal(200)))
    return out


def _rates(blocks) -> dict[int, int]:
    # 5% APR in ray.
    return {block: 50_000_000_000_000_000_000_000_000 for block in blocks}


@pytest.fixture(scope="module")
def table() -> MetricsTable:
    snapshots = _snapshots()
    return build_table(
        asset="WETH",
        as_of_block=AS_OF,
        snapshots=snapshots,
        swaps=_swaps(),
        borrow_rates=_rates(s.block_number for s in snapshots),
        z_count=2,
    )


# ------------------------------------------------------------------- structure


def test_columns_are_fixed(table):
    columns = table.columns()
    windowed = [name for name, m in METRIC_SPECS.items() if m.windowed]
    unwindowed = [name for name, m in METRIC_SPECS.items() if not m.windowed]
    assert len(columns) == len(windowed) * len(WINDOWS) + len(unwindowed)

    # Order is METRIC_SPECS order, and each windowed metric repeats per window.
    expected = []
    for name, metric in METRIC_SPECS.items():
        windows = WINDOWS if metric.windowed else (0,)
        expected.extend((name, w) for w in windows)
    assert [(c.metric, c.window_blocks) for c in columns] == expected

    for column in columns:
        assert column.scale == METRIC_SPECS[column.metric].scale
        assert column.unit == METRIC_SPECS[column.metric].unit


def test_table_ends_exactly_at_the_cutoff(table):
    assert table.as_of_block == AS_OF
    assert table.sample_blocks[-1] == AS_OF
    assert table.interval == STEP
    for metric, window in table.values:
        assert len(table.series(metric, window)) == len(table.sample_blocks)


def test_table_satisfies_the_executor_surface(table):
    from agent.executor import MetricsTable as ExecutorMetricsTable

    assert isinstance(table, ExecutorMetricsTable)
    assert isinstance(table.asset, str)
    assert isinstance(table.as_of_block, int)
    assert isinstance(table.value("spot_price"), int)
    assert isinstance(table.series("dex_volume_usd", 3600), tuple)


# ------------------------------------------------------------------ exact values


def test_spot_price_is_exact(table):
    assert table.value("spot_price") == 400_000_000  # $400 at scale 1e-6
    assert set(table.series("spot_price")) == {400_000_000}


def test_liquidity_depth_is_exact(table):
    # 2L/sqrt(P) / 10^6 = 2e18/5e4/1e6 = 4e7 USD, at scale 1e-2.
    assert table.value("liquidity_depth") == 4_000_000_000


def test_borrow_rate_is_exact(table):
    assert table.value("borrow_rate") == 50_000_000  # 0.05 at scale 1e-9


def test_constant_price_gives_zero_momentum_and_liquidity_change(table):
    for window in WINDOWS:
        assert table.value("price_momentum", window) == 0
        assert table.value("liquidity_change", window) == 0


def test_volume_matches_a_hand_sum(table):
    """Recompute the last 7200-block volume from first principles."""
    window = 7200
    swaps = _swaps()
    expected = sum(
        (s.amount_base * PRICE for s in swaps if AS_OF - window < s.block_number <= AS_OF),
        Decimal(0),
    )
    assert expected > 0, "fixture must produce volume, not a vacuous zero"
    assert table.value("dex_volume_usd", window) == to_table_value("dex_volume_usd", expected)


def test_net_flow_is_volume_with_signs(table):
    window = 7200
    swaps = _swaps()
    signed = sum(
        (
            (s.amount_base if s.side == "buy" else -s.amount_base) * PRICE
            for s in swaps
            if AS_OF - window < s.block_number <= AS_OF
        ),
        Decimal(0),
    )
    assert table.value("net_flow_usd", window) == to_table_value("net_flow_usd", signed)


def test_unwindowed_metrics_ignore_the_window(table):
    assert table.value("spot_price", 3600) == table.value("spot_price", 0)
    assert table.series("liquidity_depth", 7200) == table.series("liquidity_depth", 0)


def test_windowed_metric_rejects_an_undeclared_window(table):
    with pytest.raises(KeyError, match="window_blocks"):
        table.series("dex_volume_usd", 5400)


def test_unknown_metric_is_rejected(table):
    with pytest.raises(KeyError, match="unknown metric"):
        table.value("moon_phase")


# ---------------------------------------------------------------- determinism


def test_rebuild_is_byte_identical(table):
    snapshots = _snapshots()
    again = build_table(
        asset="WETH",
        as_of_block=AS_OF,
        snapshots=snapshots,
        swaps=_swaps(),
        borrow_rates=_rates(s.block_number for s in snapshots),
        z_count=2,
    )
    assert again.table_hash() == table.table_hash()
    assert again.payload() == table.payload()


def test_hash_is_independent_of_swap_input_order(table):
    snapshots = _snapshots()
    shuffled = list(reversed(_swaps()))
    shuffled.append(shuffled.pop(5))
    again = build_table(
        asset="WETH",
        as_of_block=AS_OF,
        snapshots=snapshots,
        swaps=shuffled,
        borrow_rates=_rates(s.block_number for s in snapshots),
        z_count=2,
    )
    assert again.table_hash() == table.table_hash()


def test_hash_changes_when_a_value_changes(table):
    snapshots = _snapshots()
    swaps = _swaps()
    swaps[-1] = Swap(
        block_number=swaps[-1].block_number,
        side="buy",
        amount_base=swaps[-1].amount_base + Decimal("0.01"),
    )
    changed = build_table(
        asset="WETH",
        as_of_block=AS_OF,
        snapshots=snapshots,
        swaps=swaps,
        borrow_rates=_rates(s.block_number for s in snapshots),
        z_count=2,
    )
    assert changed.table_hash() != table.table_hash()


def test_hash_changes_when_the_cutoff_changes(table):
    # Same shape, different asset name: the hash must bind identity too.
    snapshots = _snapshots()
    other = build_table(
        asset="WBTC",
        as_of_block=AS_OF,
        snapshots=snapshots,
        swaps=_swaps(),
        borrow_rates=_rates(s.block_number for s in snapshots),
        z_count=2,
    )
    assert other.table_hash() != table.table_hash()


def test_payload_contains_no_floats(table):
    _assert_no_floats(table.payload())


def test_series_are_integers(table):
    for metric, window in table.values:
        values = table.series(metric, window)
        assert all(isinstance(v, int) and not isinstance(v, bool) for v in values)


# ----------------------------------------------------------------- validation


def test_table_must_end_at_the_cutoff():
    snapshots = _snapshots()[:-1]  # drops AS_OF
    with pytest.raises(ValueError, match="exactly at the cutoff"):
        build_table(
            asset="WETH",
            as_of_block=AS_OF,
            snapshots=snapshots,
            swaps=[],
            borrow_rates=_rates(s.block_number for s in snapshots),
        )


def test_grid_gap_is_rejected():
    snapshots = [s for s in _snapshots() if s.block_number != 15_000]
    with pytest.raises(ValueError, match="not contiguous"):
        build_table(
            asset="WETH",
            as_of_block=AS_OF,
            snapshots=snapshots,
            swaps=[],
            borrow_rates=_rates(s.block_number for s in snapshots),
        )


def test_duplicate_snapshot_is_rejected():
    snapshots = _snapshots()
    snapshots.insert(10, snapshots[10])
    with pytest.raises(ValueError, match="duplicate"):
        build_table(
            asset="WETH",
            as_of_block=AS_OF,
            snapshots=snapshots,
            swaps=[],
            borrow_rates=_rates(s.block_number for s in snapshots),
        )


def test_missing_borrow_rate_is_rejected():
    snapshots = _snapshots()
    rates = _rates(s.block_number for s in snapshots)
    del rates[15_000]
    with pytest.raises(ValueError, match="borrow rate missing"):
        build_table(
            asset="WETH",
            as_of_block=AS_OF,
            snapshots=snapshots,
            swaps=[],
            borrow_rates=rates,
        )


def test_swap_after_the_cutoff_is_rejected():
    snapshots = _snapshots()
    with pytest.raises(ValueError, match="after the cutoff"):
        build_table(
            asset="WETH",
            as_of_block=AS_OF,
            snapshots=snapshots,
            swaps=[Swap(block_number=AS_OF + 1, side="buy", amount_base=Decimal(1))],
            borrow_rates=_rates(s.block_number for s in snapshots),
        )


def test_insufficient_history_is_named_not_silently_short():
    snapshots = _snapshots(last=10_000)
    with pytest.raises(DataIncomplete, match="history"):
        build_table(
            asset="WETH",
            as_of_block=10_000,
            snapshots=snapshots,
            swaps=[],
            borrow_rates=_rates(s.block_number for s in snapshots),
            z_count=2,
        )


def test_z_count_below_two_is_rejected():
    snapshots = _snapshots()
    with pytest.raises(ValueError, match="z_count"):
        build_table(
            asset="WETH",
            as_of_block=AS_OF,
            snapshots=snapshots,
            swaps=[],
            borrow_rates=_rates(s.block_number for s in snapshots),
            z_count=1,
        )


def test_default_z_history_is_frozen_with_the_metric_version():
    assert Z_HISTORY_WINDOWS == 4


def _assert_no_floats(node) -> None:
    if isinstance(node, bool) or isinstance(node, (int, str)) or node is None:
        return
    if isinstance(node, float):
        raise AssertionError(f"float in payload: {node!r}")
    if isinstance(node, dict):
        for key, value in node.items():
            assert isinstance(key, str)
            _assert_no_floats(value)
        return
    if isinstance(node, (list, tuple)):
        for value in node:
            _assert_no_floats(value)
        return
    raise AssertionError(f"unexpected type {type(node).__name__}")
