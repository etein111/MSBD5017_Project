"""A5 acceptance: the executor body and the decision/record split.

Hand-computed values, not round trips: a test that only asserts ``execute``
returns something cannot catch a scale error or an off-by-one window. The
property tests then check the two things hand fixtures cannot: determinism under
repetition, and that no valid plan/table pair produces NaN, an exception or a
non-HOLD incomplete result.
"""

from __future__ import annotations

import json
import random
from decimal import Decimal

import pytest

from agent.executor import (
    ExecutionResult,
    ExecutorError,
    build_signal_record,
    execute,
)
from agent.metrics.derived import zscore
from schemas.plan import (
    Action,
    BlockRef,
    Condition,
    Direction,
    Feature,
    PeriodTransform,
    RatioTransform,
    Rule,
    SignalPlan,
    WindowTransform,
)

INTERVAL = 100
CUTOFF = 23_100_000
ROOT = "0x" + "cd" * 32
BLOCK = BlockRef(chain_id=1, block_number=CUTOFF, block_hash="0x" + "ab" * 32)


class StubTable:
    """Minimal conformer to the executor's MetricsTable protocol."""

    asset = "WETH"
    as_of_block = CUTOFF
    interval = INTERVAL

    def __init__(self, columns: dict[tuple[str, int], tuple[int, ...]]) -> None:
        self._columns = columns

    def series(self, metric: str, window_blocks: int) -> tuple[int, ...]:
        return self._columns[(metric, window_blocks)]

    def value(self, metric: str, window_blocks: int) -> int:
        return self._columns[(metric, window_blocks)][-1]


def make_plan(
    features: list[Feature],
    conditions: list[Condition],
    transforms: list | None = None,
    *,
    combine: str = "all",
    direction: str = "BUY",
    asset: str = "WETH",
    block: BlockRef = BLOCK,
) -> SignalPlan:
    return SignalPlan(
        created_at_block=block,
        asset=asset,
        horizon_blocks=7200,
        features=features,
        transforms=transforms or [],
        rule=Rule(
            conditions=conditions,
            combine=combine,
            action=Action(direction=Direction(direction)),
        ),
    )


def feature(fid: str, metric: str, window: int) -> Feature:
    return Feature(id=fid, metric=metric, window_blocks=window)


def condition(lhs: str, op: str, rhs) -> Condition:
    return Condition(lhs=lhs, op=op, rhs=rhs)


def table(columns: dict[tuple[str, int], tuple[int, ...]]) -> StubTable:
    return StubTable(columns)


# ------------------------------------------------------------------ direction


def test_condition_met_emits_the_plan_direction() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000,)})
    plan = make_plan([feature("f1", "price_momentum", 3600)], [condition("f1", ">", "0.01")])
    result = execute(plan, metrics, "executor/1.0")

    assert isinstance(result, ExecutionResult)
    assert (result.status, result.direction) == ("OK", Direction.BUY)
    assert result.plan_hash == plan.plan_hash()
    assert result.cutoff_block == CUTOFF
    assert result.confidence > 0
    assert result.evidence[0].value == pytest.approx(0.02)


def test_condition_not_met_emits_hold() -> None:
    metrics = table({("price_momentum", 3600): (5_000_000,)})
    plan = make_plan([feature("f1", "price_momentum", 3600)], [condition("f1", ">", "0.01")])
    result = execute(plan, metrics, "executor/1.0")
    assert (result.status, result.direction, result.confidence) == ("OK", Direction.HOLD, 0.0)


def test_selected_direction_is_emitted_on_trigger() -> None:
    metrics = table({("price_momentum", 3600): (-20_000_000,)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("f1", "<", "-0.01")],
        direction="SELL",
    )
    assert execute(plan, metrics, "executor/1.0").direction is Direction.SELL


def test_combine_all_and_any() -> None:
    metrics = table(
        {
            ("price_momentum", 3600): (20_000_000,),
            ("dex_volume_usd", 3600): (1_000,),  # $10.00
        }
    )
    conditions = [condition("f1", ">", "0.01"), condition("f2", ">", "100")]
    features = [
        feature("f1", "price_momentum", 3600),
        feature("f2", "dex_volume_usd", 3600),
    ]
    assert execute(make_plan(features, conditions), metrics, "v").direction is Direction.HOLD
    merged = execute(make_plan(features, conditions, combine="any"), metrics, "v")
    assert merged.direction is Direction.BUY


@pytest.mark.parametrize(
    ("op", "rhs", "expected"),
    [
        (">", "0.01", True),
        (">=", "0.02", True),
        ("<", "0.03", True),
        ("<=", "0.02", True),
        ("==", "0.02", True),
        ("!=", "0.02", False),
    ],
)
def test_every_comparator(op: str, rhs: str, expected: bool) -> None:
    metrics = table({("price_momentum", 3600): (20_000_000,)})
    plan = make_plan([feature("f1", "price_momentum", 3600)], [condition("f1", op, rhs)])
    assert (execute(plan, metrics, "v").direction is Direction.BUY) is expected


def test_rhs_can_be_another_node_and_an_integer() -> None:
    metrics = table(
        {
            ("price_momentum", 3600): (20_000_000,),
            ("price_momentum", 7200): (10_000_000,),
        }
    )
    features = [feature("f1", "price_momentum", 3600), feature("f2", "price_momentum", 7200)]
    assert execute(make_plan(features, [condition("f1", ">", "f2")]), metrics, "v").direction is (
        Direction.BUY
    )
    assert (
        execute(make_plan([features[0]], [condition("f1", ">", 1)]), metrics, "v").direction
        is Direction.HOLD
    )


def test_fixed_point_scale_is_applied_before_comparison() -> None:
    # spot_price is stored at scale 6: 2_000_000_000 -> $2000.
    metrics = table({("spot_price", 0): (2_000_000_000,)})
    plan = make_plan([feature("f1", "spot_price", 0)], [condition("f1", ">", "1999.99")])
    result = execute(plan, metrics, "v")
    assert result.direction is Direction.BUY
    assert result.evidence[0].value == pytest.approx(2000.0)
    assert result.evidence[0].unit == "quote per base (USD)"


# ------------------------------------------------------------------ transforms


def _momentum_series(*values: int) -> tuple[int, ...]:
    return tuple(values)


def test_window_mean_uses_the_trailing_samples() -> None:
    values = _momentum_series(10_000_000, 20_000_000, 30_000_000)
    metrics = table({("price_momentum", 3600): values})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", "==", "0.02")],
        [WindowTransform(id="t1", input="f1", op="mean", window=300)],
    )
    assert execute(plan, metrics, "v").direction is Direction.BUY


def test_window_zscore_matches_the_shared_derivation() -> None:
    values = (10_000_000, 20_000_000, 30_000_000)
    metrics = table({("price_momentum", 3600): values})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0")],
        [WindowTransform(id="t1", input="f1", op="zscore", window=300)],
    )
    from agent.executor.evaluate import _build_series  # noqa: PLC0415

    series, _ = _build_series(plan, metrics)
    expected = zscore(
        [Decimal(10) / Decimal(1000), Decimal(20) / Decimal(1000), Decimal(30) / Decimal(1000)]
    )
    assert series["t1"][-1] == expected
    assert execute(plan, metrics, "v").direction is Direction.BUY


def test_zero_variance_zscore_is_data_incomplete_not_zero() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000, 20_000_000, 20_000_000)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0")],
        [WindowTransform(id="t1", input="f1", op="zscore", window=300)],
    )
    result = execute(plan, metrics, "v")
    assert result.status == "DATA_INCOMPLETE"
    assert result.direction is Direction.HOLD
    assert "no value" in result.detail


def test_rolling_max_min_and_rank() -> None:
    values = (10_000_000, 30_000_000, 20_000_000)
    metrics = table({("price_momentum", 3600): values})
    features = [feature("f1", "price_momentum", 3600)]
    for op, rhs in (("rolling_max", "0.03"), ("rolling_min", "0.01"), ("rank", "0.6666")):
        transform = WindowTransform(id="t1", input="f1", op=op, window=300)
        plan = make_plan(features, [condition("t1", ">=", rhs)], [transform])
        assert execute(plan, metrics, "v").direction is Direction.BUY, op


def test_period_transform_pct_change_and_diff() -> None:
    values = (20_000_000, 40_000_000, 80_000_000)
    metrics = table({("price_momentum", 3600): values})
    features = [feature("f1", "price_momentum", 3600)]
    pct = make_plan(
        features,
        [condition("t1", "==", "1")],
        [PeriodTransform(id="t1", input="f1", op="pct_change", periods=100)],
    )
    assert execute(pct, metrics, "v").direction is Direction.BUY
    diff = make_plan(
        features,
        [condition("t1", "==", "0.04")],
        [PeriodTransform(id="t1", input="f1", op="diff", periods=100)],
    )
    assert execute(diff, metrics, "v").direction is Direction.BUY


def test_pct_change_over_zero_previous_is_incomplete() -> None:
    metrics = table({("price_momentum", 3600): (0, 20_000_000)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0")],
        [PeriodTransform(id="t1", input="f1", op="pct_change", periods=100)],
    )
    assert execute(plan, metrics, "v").status == "DATA_INCOMPLETE"


def test_period_beyond_history_is_incomplete() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000,)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0")],
        [PeriodTransform(id="t1", input="f1", op="diff", periods=100)],
    )
    assert execute(plan, metrics, "v").status == "DATA_INCOMPLETE"


def test_ratio_transform_and_zero_denominator() -> None:
    metrics = table(
        {
            ("price_momentum", 3600): (20_000_000,),
            ("price_momentum", 7200): (10_000_000,),
        }
    )
    features = [feature("f1", "price_momentum", 3600), feature("f2", "price_momentum", 7200)]
    plan = make_plan(
        features,
        [condition("t1", ">", "1.5")],
        [RatioTransform(id="t1", op="ratio", numerator="f1", denominator="f2")],
    )
    assert execute(plan, metrics, "v").direction is Direction.BUY

    zero = table(
        {
            ("price_momentum", 3600): (20_000_000,),
            ("price_momentum", 7200): (0,),
        }
    )
    incomplete = make_plan(
        features,
        [condition("t1", ">", "0")],
        [RatioTransform(id="t1", op="ratio", numerator="f1", denominator="f2")],
    )
    assert execute(incomplete, zero, "v").status == "DATA_INCOMPLETE"


def test_transform_can_chain_off_a_transform() -> None:
    values = (10_000_000, 20_000_000, 40_000_000)
    metrics = table({("price_momentum", 3600): values})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t2", "==", "1")],
        [
            WindowTransform(id="t1", input="f1", op="mean", window=200),
            PeriodTransform(id="t2", input="t1", op="pct_change", periods=100),
        ],
    )
    # t1 = (0.015, 0.03); one-sample pct change at the end = 0.03/0.015 - 1 = 1.
    result = execute(plan, metrics, "v")
    assert result.direction is Direction.BUY
    assert result.evidence[0].feature == "t2"


def test_window_must_be_a_multiple_of_the_interval() -> None:
    metrics = table({("price_momentum", 3600): (10_000_000, 20_000_000)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0")],
        [WindowTransform(id="t1", input="f1", op="mean", window=150)],
    )
    with pytest.raises(ExecutorError, match="not a multiple"):
        execute(plan, metrics, "v")


def test_window_longer_than_history_is_incomplete() -> None:
    metrics = table({("price_momentum", 3600): (10_000_000, 20_000_000)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0")],
        [WindowTransform(id="t1", input="f1", op="mean", window=300)],
    )
    assert execute(plan, metrics, "v").status == "DATA_INCOMPLETE"


# -------------------------------------------------------------- config errors


def test_asset_and_cutoff_must_match_the_table() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000,)})
    plan = make_plan([feature("f1", "price_momentum", 3600)], [condition("f1", ">", "0")])
    other_asset = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("f1", ">", "0")],
        asset="ETH",
    )
    with pytest.raises(ExecutorError, match="asset"):
        execute(other_asset, metrics, "v")
    other_block = BlockRef(chain_id=1, block_number=CUTOFF + 1, block_hash="0x" + "ab" * 32)
    moved = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("f1", ">", "0")],
        block=other_block,
    )
    with pytest.raises(ExecutorError, match="created at block"):
        execute(moved, metrics, "v")
    assert execute(plan, metrics, "v").status == "OK"


def test_unknown_metric_and_missing_column_are_config_errors() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000,)})
    with pytest.raises(ExecutorError, match="unknown metric"):
        execute(
            make_plan([feature("f1", "moon_phase", 0)], [condition("f1", ">", "0")]),
            metrics,
            "v",
        )
    with pytest.raises(ExecutorError, match="no column"):
        execute(
            make_plan([feature("f1", "price_momentum", 7200)], [condition("f1", ">", "0")]),
            metrics,
            "v",
        )


def test_empty_series_is_data_incomplete() -> None:
    metrics = table({("price_momentum", 3600): ()})
    plan = make_plan([feature("f1", "price_momentum", 3600)], [condition("f1", ">", "0")])
    assert execute(plan, metrics, "v").status == "DATA_INCOMPLETE"


# ---------------------------------------------------------------- determinism


def test_execution_is_repeatable_and_json_stable() -> None:
    metrics = table({("price_momentum", 3600): (10_000_000, 20_000_000, 30_000_000)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0.1")],
        [WindowTransform(id="t1", input="f1", op="zscore", window=300)],
    )
    first = execute(plan, metrics, "executor/1.0")
    second = execute(plan, metrics, "executor/1.0")
    assert first == second
    assert json.dumps(first.to_dict(), sort_keys=True) == json.dumps(
        second.to_dict(), sort_keys=True
    )


def test_property_valid_inputs_never_raise_or_produce_nan() -> None:
    rng = random.Random(20261109)
    for _ in range(200):
        length = rng.randint(1, 12)
        raw = tuple(rng.randint(-(10**9), 10**9) for _ in range(length))
        metrics = table({("price_momentum", 3600): raw})
        window = 100 * rng.randint(1, length + 1)
        plan = make_plan(
            [feature("f1", "price_momentum", 3600)],
            [condition("t1", ">", "0")],
            [WindowTransform(id="t1", input="f1", op="mean", window=window)],
        )
        result = execute(plan, metrics, "executor/1.0")
        assert result.status in ("OK", "DATA_INCOMPLETE")
        assert 0.0 <= result.confidence <= 1.0
        assert all(e.value == e.value for e in result.evidence)  # NaN is not equal to itself


# -------------------------------------------------------------------- record


def _record_for(result: ExecutionResult, plan: SignalPlan):
    return build_signal_record(
        result,
        plan,
        dataset_id="ds-weth-2025-07-01",
        dataset_root=ROOT,
        entry_block=result.cutoff_block,
        signal_timestamp="2025-07-01T00:00:00Z",
    )


def test_build_signal_record_derives_a_rederivable_id() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000,)})
    plan = make_plan([feature("f1", "price_momentum", 3600)], [condition("f1", ">", "0.01")])
    record = _record_for(execute(plan, metrics, "executor/1.0"), plan)
    assert record.expected_signal_id() == record.signal_id
    assert record.plan_hash == plan.plan_hash()
    assert record.executor_version == "executor/1.0"
    assert record.onchain_fields()["direction"] == "BUY"


def test_incomplete_result_still_yields_a_hold_record() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000, 20_000_000)})
    plan = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("t1", ">", "0")],
        [WindowTransform(id="t1", input="f1", op="zscore", window=200)],
    )
    result = execute(plan, metrics, "executor/1.0")
    assert result.status == "DATA_INCOMPLETE"
    assert _record_for(result, plan).direction is Direction.HOLD


def test_record_rejects_entry_before_cutoff_and_foreign_results() -> None:
    metrics = table({("price_momentum", 3600): (20_000_000,)})
    plan = make_plan([feature("f1", "price_momentum", 3600)], [condition("f1", ">", "0.01")])
    result = execute(plan, metrics, "executor/1.0")

    with pytest.raises(ValueError, match="entry_block"):
        build_signal_record(
            result,
            plan,
            dataset_id="ds",
            dataset_root=ROOT,
            entry_block=CUTOFF - 1,
            signal_timestamp="2025-07-01T00:00:00Z",
        )

    other = make_plan(
        [feature("f1", "price_momentum", 3600)],
        [condition("f1", ">", "0.02")],
    )
    with pytest.raises(ExecutorError, match="plan_hash"):
        build_signal_record(
            result,
            other,
            dataset_id="ds",
            dataset_root=ROOT,
            entry_block=CUTOFF,
            signal_timestamp="2025-07-01T00:00:00Z",
        )
