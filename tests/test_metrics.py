"""A2 acceptance: six base metrics, derived quantities, fixed-point conversion.

plan.md §E.3 asks for two things per metric: a unit test, and **a hand-computed
reference at a known block**. The fixtures below are built so that every expected
value can be checked with a calculator and no library:

* ETH/USDC at $400 — ``sqrtPriceX96 = 50000 * 2**96`` because
  ``P_raw = 2.5e9 = 50000^2``;
* WBTC/USDC at $62,500 — ``sqrtPriceX96 = 25 * 2**96`` because ``P_raw = 625``.

If a number here ever disagrees with the code, the code is wrong.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from agent.metrics import (
    BASE_METRICS,
    DERIVED_METRICS,
    METRIC_SPECS,
    METRICS_VERSION,
    DataIncomplete,
    PoolSnapshot,
    PriceSeries,
    Swap,
    borrow_rate,
    dex_volume_usd,
    from_fixed,
    liquidity_change,
    liquidity_depth_usd,
    net_flow_usd,
    price_momentum,
    rolling_window_sums,
    spec,
    spot_price,
    to_fixed,
    to_table_value,
    windowed_z,
    zscore,
)

Q96 = 1 << 96

#: ETH/USDC 0.05%: token0 = USDC (6 decimals), token1 = WETH (18). The base
#: asset (WETH) is token1, so the quote is token0.
ETH_USDC = PoolSnapshot(
    block_number=21_000_000,
    sqrt_price_x96=50_000 * Q96,
    liquidity=10**18,
    decimals0=6,
    decimals1=18,
    base_is_token0=False,
)

#: WBTC/USDC 0.3%: token0 = WBTC (8), token1 = USDC (6). Base is token0.
WBTC_USDC = PoolSnapshot(
    block_number=21_000_000,
    sqrt_price_x96=25 * Q96,
    liquidity=10**18,
    decimals0=8,
    decimals1=6,
    base_is_token0=True,
)


# ------------------------------------------------------------------ definitions


def test_metric_set_is_the_one_the_plan_names():
    assert BASE_METRICS == (
        "spot_price",
        "price_momentum",
        "dex_volume_usd",
        "liquidity_depth",
        "net_flow_usd",
        "borrow_rate",
    )
    assert DERIVED_METRICS == ("liquidity_change", "net_flow_z", "volume_z")
    assert METRICS_VERSION == "metrics/1.0"


def test_every_metric_declares_a_scale_and_a_reason():
    for name, metric in METRIC_SPECS.items():
        assert metric.name == name
        assert metric.scale >= 0
        assert metric.rationale, f"{name} has no economic rationale"
        assert metric.description, f"{name} has no description"


def test_unknown_metric_is_a_loud_error():
    with pytest.raises(KeyError, match="unknown metric"):
        spec("moon_phase")


# ------------------------------------------------------------------ spot_price


def test_spot_price_eth_usdc_hand_computed():
    """$400: P_raw = 2.5e9, human ratio = 2.5e9 * 1e(6-18) = 0.0025, inverse = 400."""
    assert spot_price(ETH_USDC) == Decimal(400)


def test_spot_price_wbtc_usdc_hand_computed():
    """$62,500: P_raw = 625, human ratio = 625 * 1e(8-6) = 62,500."""
    assert spot_price(WBTC_USDC) == Decimal(62500)


def test_spot_price_rejects_a_zero_price():
    with pytest.raises(ValueError):
        PoolSnapshot(
            block_number=1,
            sqrt_price_x96=0,
            liquidity=1,
            decimals0=6,
            decimals1=18,
            base_is_token0=True,
        )


# -------------------------------------------------------------- liquidity depth


def test_liquidity_depth_quote_is_token0():
    """2L/sqrt(P) / 10^d0 = 2e18/5e4/1e6 = 4e7 USD."""
    assert liquidity_depth_usd(ETH_USDC) == Decimal(40_000_000)


def test_liquidity_depth_quote_is_token1():
    """2L*sqrt(P_raw) / 10^d1 = 2e18*25/1e6 = 5e13 USD.

    The large number is the point: ``L`` is in raw units, so a liquidity of
    1e18 in this pool is far deeper than a real WBTC/USDC pool. The test checks
    the formula, not the plausibility of the fixture.
    """
    assert liquidity_depth_usd(WBTC_USDC) == Decimal(50_000_000_000_000)


def test_liquidity_depth_is_linear_in_liquidity():
    doubled = PoolSnapshot(
        block_number=WBTC_USDC.block_number,
        sqrt_price_x96=WBTC_USDC.sqrt_price_x96,
        liquidity=2 * WBTC_USDC.liquidity,
        decimals0=8,
        decimals1=6,
        base_is_token0=True,
    )
    assert liquidity_depth_usd(doubled) == 2 * liquidity_depth_usd(WBTC_USDC)


# --------------------------------------------------------------------- series


def _series():
    # Deliberately coarse: blocks 0/200 at $100/$120, plus 300 at $130.
    return PriceSeries([(0, Decimal(100)), (200, Decimal(120)), (300, Decimal(130))])


def test_price_series_looks_back_never_interpolates():
    prices = _series()
    assert prices.price_at(150) == Decimal(100)  # last sample at or before 150
    assert prices.price_at(200) == Decimal(120)


def test_price_series_before_first_sample_is_incomplete():
    with pytest.raises(DataIncomplete):
        _series().price_at(-1)


def test_price_series_rejects_bad_input():
    with pytest.raises(ValueError):
        PriceSeries([])
    with pytest.raises(ValueError):
        PriceSeries([(1, Decimal(1)), (1, Decimal(2))])
    with pytest.raises(ValueError):
        PriceSeries([(1, Decimal(0))])


def test_price_momentum_hand_computed():
    """120/100 - 1 = 0.2 exactly."""
    assert price_momentum(_series(), end_block=200, window_blocks=200) == Decimal("0.2")


def test_price_momentum_requires_a_positive_window():
    with pytest.raises(ValueError):
        price_momentum(_series(), end_block=200, window_blocks=0)


# ------------------------------------------------------------ volume and flow


def _swaps():
    return [
        Swap(block_number=100, side="buy", amount_base=Decimal("1")),
        Swap(block_number=150, side="sell", amount_base=Decimal("0.5")),
        Swap(block_number=250, side="buy", amount_base=Decimal("2")),
    ]


def test_volume_hand_computed():
    """(1*100) + (0.5*100) + (2*120) = 390 over (0, 300]."""
    assert dex_volume_usd(
        _swaps(), _series(), end_block=300, window_blocks=300
    ) == Decimal(390)


def test_net_flow_is_signed_hand_computed():
    """(+1*100) + (-0.5*100) + (+2*120) = 290."""
    assert net_flow_usd(_swaps(), _series(), end_block=300, window_blocks=300) == Decimal(290)


def test_window_is_half_open_on_the_left():
    """A swap exactly at ``end - W`` belongs to the previous window, not this one."""
    swaps = [Swap(block_number=100, side="buy", amount_base=Decimal(1))]
    assert dex_volume_usd(swaps, _series(), end_block=200, window_blocks=100) == 0
    assert dex_volume_usd(swaps, _series(), end_block=100, window_blocks=100) == Decimal(100)


def test_swap_is_valued_at_its_own_block_not_the_window_end():
    """End-price valuation would give 2*130 = 260 here; the convention forbids it."""
    swaps = [Swap(block_number=250, side="buy", amount_base=Decimal("2"))]
    assert dex_volume_usd(swaps, _series(), end_block=300, window_blocks=100) == Decimal(240)


def test_empty_window_is_zero_not_incomplete():
    assert dex_volume_usd([], _series(), end_block=300, window_blocks=100) == 0


def test_swap_before_any_price_sample_is_incomplete():
    swaps = [Swap(block_number=-5, side="buy", amount_base=Decimal(1))]
    with pytest.raises(DataIncomplete):
        dex_volume_usd(swaps, _series(), end_block=0, window_blocks=10)


# ------------------------------------------------------------------ borrow rate


def test_borrow_rate_ray_to_fraction_hand_computed():
    """5% APR = 5e25 ray."""
    assert borrow_rate(50_000_000_000_000_000_000_000_000) == Decimal("0.05")
    assert borrow_rate(0) == 0


def test_borrow_rate_rejects_negative():
    with pytest.raises(ValueError):
        borrow_rate(-1)


# --------------------------------------------------------------------- derived


def test_liquidity_change_hand_computed():
    assert liquidity_change(Decimal(120), Decimal(100)) == Decimal("0.2")


def test_liquidity_change_undefined_at_zero():
    with pytest.raises(DataIncomplete):
        liquidity_change(Decimal(120), Decimal(0))


def test_zscore_hand_computed():
    """[1, 3]: mean 2, population std 1, last element -> z = 1."""
    assert zscore([Decimal(1), Decimal(3)]) == 1


def test_zscore_needs_two_points_and_variation():
    with pytest.raises(DataIncomplete):
        zscore([Decimal(5)])
    with pytest.raises(DataIncomplete):
        zscore([Decimal(2), Decimal(2)])


def test_rolling_window_sums_are_oldest_first_and_disjoint():
    """Two 200-block windows ending at 100 and 300: volumes 100 and 290."""
    sums = rolling_window_sums(
        _swaps(), _series(), end_block=300, window_blocks=200, count=2, signed=False
    )
    assert sums == [Decimal(100), Decimal(290)]


def test_windowed_z_matches_hand_computation():
    """[100, 290]: mean 195, std 95, last -> z = 1."""
    assert (
        windowed_z(
            _swaps(), _series(), end_block=300, window_blocks=200, count=2, signed=False
        )
        == 1
    )


def test_windowed_z_net_flow_hand_computed():
    """[100, 190]: mean 145, std 45, last -> z = 1."""
    assert (
        windowed_z(_swaps(), _series(), end_block=300, window_blocks=200, count=2, signed=True)
        == 1
    )


# ---------------------------------------------------------------- fixed point


def test_to_fixed_rounds_half_to_even():
    assert to_fixed(Decimal("0.5"), 0) == 0
    assert to_fixed(Decimal("1.5"), 0) == 2
    assert to_fixed(Decimal("2.5"), 0) == 2
    assert to_fixed(Decimal("-0.5"), 0) == 0
    assert to_fixed(Decimal("-1.5"), 0) == -2


def test_to_fixed_scales_each_metric():
    assert to_fixed(Decimal("400.1234567"), 6) == 400_123_457
    assert to_table_value("spot_price", Decimal("400")) == 400_000_000
    assert to_table_value("dex_volume_usd", Decimal("390")) == 39_000
    assert to_table_value("borrow_rate", Decimal("0.05")) == 50_000_000


def test_fixed_point_round_trips_at_declared_scale():
    for name, metric in METRIC_SPECS.items():
        assert from_fixed(to_table_value(name, Decimal("0.5")), metric.scale) == Decimal("0.5")
        quantum = Decimal(1) / Decimal(10) ** metric.scale
        assert from_fixed(to_table_value(name, quantum), metric.scale) == quantum


def test_metrics_are_deterministic_across_calls():
    first = spot_price(ETH_USDC)
    second = spot_price(ETH_USDC)
    assert first == second
    assert str(first) == str(second)
