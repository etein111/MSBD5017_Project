"""Statistics: the functions the report's intervals and DSR numbers come from."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from eval.stats import (
    bootstrap_mean_ci,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    hit_rate,
    mean_forward_return,
    normal_cdf,
    normal_ppf,
    sharpe_ratio,
)


def test_normal_cdf_and_ppf_are_inverses() -> None:
    for p in (0.001, 0.025, 0.25, 0.5, 0.75, 0.975, 0.999):
        assert normal_cdf(normal_ppf(p)) == pytest.approx(p, abs=1e-6)


def test_normal_ppf_rejects_impossible_probabilities() -> None:
    for p in (0.0, 1.0, -0.1, 1.5):
        with pytest.raises(ValueError):
            normal_ppf(p)


def test_hit_rate_excludes_abstentions() -> None:
    assert hit_rate([True, False, True]) == pytest.approx(2 / 3)
    assert hit_rate([]) != hit_rate([])  # nan: no directional calls at all


def test_mean_forward_return_is_decimal_exact() -> None:
    assert mean_forward_return([Decimal("0.1"), Decimal("0.2")]) == Decimal("0.15")


def test_sharpe_ratio_is_zero_on_degenerate_input() -> None:
    assert sharpe_ratio([0.01]) == 0.0
    assert sharpe_ratio([0.01, 0.01, 0.01]) == 0.0


def test_bootstrap_is_deterministic_and_contains_the_point_estimate() -> None:
    values = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 1.0]
    days = [1, 1, 2, 2, 3, 3, 4, 4]
    first = bootstrap_mean_ci(values, days, n_resamples=500, seed=3)
    second = bootstrap_mean_ci(values, days, n_resamples=500, seed=3)
    assert first == second

    low, high = first
    point = sum(values) / len(values)
    assert low <= point <= high
    # A single cluster cannot be resampled, so the interval collapses to the mean.
    collapsed = bootstrap_mean_ci(values, [1] * len(values), n_resamples=100, seed=3)
    assert collapsed == (pytest.approx(point), pytest.approx(point))


def test_bootstrap_requires_matching_lengths() -> None:
    with pytest.raises(ValueError, match="same length"):
        bootstrap_mean_ci([1.0, 2.0], [1], n_resamples=10)


def test_expected_max_sharpe_grows_with_trials() -> None:
    assert expected_max_sharpe(1) == 0.0
    values = [expected_max_sharpe(n) for n in (2, 10, 100, 1_000)]
    assert values == sorted(values)
    assert all(value > 0 for value in values[1:])


def test_deflated_sharpe_ratio_falls_as_trials_multiply() -> None:
    sr = 1.5
    one = deflated_sharpe_ratio(sr, 2)
    many = deflated_sharpe_ratio(sr, 500)
    assert 0.0 <= many < one <= 1.0


def test_deflated_sharpe_ratio_needs_at_least_two_trials() -> None:
    with pytest.raises(ValueError, match="n_trials"):
        deflated_sharpe_ratio(1.0, 1)


def test_deflated_sharpe_ratio_is_a_probability_not_a_p_value() -> None:
    value = deflated_sharpe_ratio(0.5, 10, skew=-0.5, kurt=4.0)
    assert 0.0 <= value <= 1.0
    assert math.isfinite(value)
