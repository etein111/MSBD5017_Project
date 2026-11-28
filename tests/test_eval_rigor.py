"""Effect size (Cohen's h) and market-regime stratification.

Both exist because the reviewers asked for them, and both are easy to do
dishonestly: a percentage-point gap without a scale, or a stratum defined by the
model's own template. These tests pin the arithmetic and the "market, not model"
rule.
"""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from eval.records import SignalOutcome
from eval.regime import REGIMES, classify_market, regime_summary
from eval.stats import cohens_h, effect_size


def _record(
    run_id: str,
    *,
    window: str = "IS",
    direction: str = "BUY",
    forward: str | None = "0.01",
) -> SignalOutcome:
    return SignalOutcome(
        run_id=run_id,
        config="B",
        window=window,
        asset="WETH",
        cutoff_block=18_000_000,
        entry_block=18_000_100,
        horizon_blocks=7_200,
        direction=direction,
        status="OK",
        forward_return=None if forward is None else Decimal(forward),
    )


# ---------------------------------------------------------------- effect size


def test_cohens_h_is_zero_for_equal_rates_and_signed_for_a_difference() -> None:
    assert cohens_h(0.5, 0.5) == 0.0
    assert cohens_h(0.6, 0.4) > 0
    assert cohens_h(0.4, 0.6) < 0
    assert cohens_h(1.0, 0.0) == pytest.approx(math.pi)


def test_effect_size_reports_delta_h_and_counts() -> None:
    result = effect_size(
        [True, True, False, False],
        [True, False, False, False],
    )
    assert result["treatment_rate"] == 0.5
    assert result["control_rate"] == 0.25
    assert result["delta"] == pytest.approx(0.25)
    assert result["cohens_h"] == pytest.approx(cohens_h(0.5, 0.25))
    assert result["delta_ci95"] is None
    assert result["n_treatment"] == 4 and result["n_control"] == 4


def test_effect_size_uses_a_day_clustered_interval_when_given_days() -> None:
    result = effect_size(
        [True, True, False, False],
        [True, False, False, False],
        treatment_clusters=[1, 1, 2, 2],
        control_clusters=[1, 2, 2, 3],
        n_resamples=500,
    )
    low, high = result["delta_ci95"]
    assert low <= high
    assert math.isfinite(low) and math.isfinite(high)


def test_effect_size_refuses_empty_arms() -> None:
    with pytest.raises(ValueError):
        effect_size([], [True])


# -------------------------------------------------------------------- regime


def test_classify_market_uses_magnitude_of_momentum() -> None:
    assert classify_market(-0.6, 0.001) == "quiet"
    assert classify_market(-0.6, 0.01) == "normal"
    assert classify_market(0.0, 0.01) == "normal"
    assert classify_market(1.2, 0.0) == "volatile"
    assert classify_market(0.0, -0.03) == "volatile"  # a fall is volatile too


def test_regime_summary_stratifies_by_label_and_keeps_the_unclassified() -> None:
    records = [
        _record("r1", direction="BUY", forward="0.01"),  # hit
        _record("r2", direction="BUY", forward="-0.01"),  # miss
        _record("r3", window="OOS", direction="SELL", forward="-0.02"),  # hit
        _record("r4", window="OOS", direction="HOLD", forward="0.02"),  # abstention
        _record("r5", window="OOS", direction="BUY", forward="0.01"),  # no label
    ]
    labels = {"r1": "quiet", "r2": "quiet", "r3": "normal", "r4": "volatile"}

    summary = regime_summary(records, labels)

    assert set(summary["regimes"]) == set(REGIMES)
    quiet = summary["regimes"]["quiet"]["IS"]
    assert quiet["signals"] == 2
    assert quiet["directional"] == 2
    assert quiet["hit_rate"] == 0.5
    normal = summary["regimes"]["normal"]["OOS"]
    assert normal["hit_rate"] == 1.0
    volatile = summary["regimes"]["volatile"]["OOS"]
    assert volatile["directional"] == 0
    assert volatile["abstentions"] == 1
    assert summary["unclassified"] == 1


def test_regime_summary_accepts_a_callable_label() -> None:
    records = [_record("r1"), _record("r2")]
    summary = regime_summary(records, lambda record: "normal")
    assert summary["regimes"]["normal"]["IS"]["signals"] == 2
    assert summary["unclassified"] == 0
