"""E2 — the leakage signature, reported as a gap and *not* as causal evidence.

The in-sample minus out-of-sample gap is a *description*, not a proof. plan.md
§B.2 H3 and §D.2 are explicit: the gap can move for reasons that have nothing to do
with leakage (overfitting, a regime change, plain sampling noise), and with ~52
signals per window the interval on the gap is wide. The causal evidence in this
project comes from E4, where a leak is *injected* and the verifier's detection is
measured.

Two implementation choices that follow from that stance:

* every gap is reported with a **day-clustered bootstrap interval** and with the
  number of *effective* days, not just the number of signals;
* HOLD abstentions are excluded from the hit rate and reported separately, so a
  configuration cannot look better or worse by refusing to trade.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from eval.records import SignalOutcome
from eval.stats import bootstrap_mean_ci, hit_rate, mean_forward_return

__all__ = ["bootstrap_difference_ci", "leakage_signature"]


def leakage_signature(
    records: Sequence[SignalOutcome],
    *,
    config: str,
    n_resamples: int = 10_000,
    seed: int = 0,
) -> dict[str, Any]:
    in_sample = [record for record in records if record.window == "IS"]
    out_sample = [record for record in records if record.window == "OOS"]

    is_hits = _hit_vector(in_sample)
    oos_hits = _hit_vector(out_sample)
    is_rate = hit_rate(is_hits)
    oos_rate = hit_rate(oos_hits)
    gap = is_rate - oos_rate

    gap_low, gap_high = bootstrap_difference_ci(
        [1.0 if hit else 0.0 for hit in is_hits],
        [record.day for record in in_sample if record.hit is not None],
        [1.0 if hit else 0.0 for hit in oos_hits],
        [record.day for record in out_sample if record.hit is not None],
        n_resamples=n_resamples,
        seed=seed,
    )

    is_returns = [
        record.forward_return for record in in_sample if record.forward_return is not None
    ]
    oos_returns = [
        record.forward_return for record in out_sample if record.forward_return is not None
    ]

    return {
        "config": config,
        "is": _window_summary(in_sample, is_hits, is_returns, n_resamples, seed),
        "oos": _window_summary(out_sample, oos_hits, oos_returns, n_resamples, seed),
        "gap": {
            "hit_rate": gap,
            "ci95": [gap_low, gap_high],
            "note": "descriptive only; causal evidence comes from E4 (injected leakage)",
        },
    }


def _hit_vector(records: Sequence[SignalOutcome]) -> list[bool]:
    return [record.hit for record in records if record.hit is not None]


def _window_summary(
    records: Sequence[SignalOutcome],
    hits: Sequence[bool],
    returns: Sequence,
    n_resamples: int,
    seed: int,
) -> dict[str, Any]:
    low, high = bootstrap_mean_ci(
        [1.0 if hit else 0.0 for hit in hits],
        [record.day for record in records if record.hit is not None],
        n_resamples=n_resamples,
        seed=seed,
    )
    days = {record.day for record in records if record.hit is not None}
    return {
        "signals": len(records),
        "directional": len(hits),
        "abstentions": len(records) - len(hits),
        "effective_days": len(days),
        "hit_rate": hit_rate(hits),
        "hit_rate_ci95": [low, high],
        "mean_forward_return": str(mean_forward_return(returns)) if returns else None,
    }


def bootstrap_difference_ci(
    values_a: Sequence[float],
    clusters_a: Sequence[int],
    values_b: Sequence[float],
    clusters_b: Sequence[int],
    *,
    n_resamples: int = 10_000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile CI for ``mean(A) - mean(B)``, resampling days independently.

    The two windows are disjoint periods, so their day sets are resampled
    separately: a day from the IS window can never stand in for an OOS day.
    """
    import random

    if not values_a or not values_b:
        return (float("nan"), float("nan"))

    grouped_a = _group(values_a, clusters_a)
    grouped_b = _group(values_b, clusters_b)
    days_a = sorted(grouped_a)
    days_b = sorted(grouped_b)
    if len(days_a) < 2 or len(days_b) < 2:
        return (
            _mean(values_a) - _mean(values_b),
            _mean(values_a) - _mean(values_b),
        )

    rng = random.Random(seed)
    diffs = []
    for _ in range(n_resamples):
        sample_a = _resample(grouped_a, days_a, rng)
        sample_b = _resample(grouped_b, days_b, rng)
        diffs.append(sample_a - sample_b)
    diffs.sort()
    low_index = max(0, int(alpha / 2 * n_resamples) - 1)
    high_index = min(n_resamples - 1, int((1 - alpha / 2) * n_resamples) - 1)
    return (diffs[low_index], diffs[high_index])


def _group(values: Sequence[float], clusters: Sequence[int]) -> dict[int, list[float]]:
    if len(values) != len(clusters):
        raise ValueError("values and clusters must be the same length")
    grouped: dict[int, list[float]] = {}
    for value, cluster in zip(values, clusters, strict=True):
        grouped.setdefault(int(cluster), []).append(float(value))
    return grouped


def _resample(grouped: dict[int, list[float]], days: Sequence[int], rng) -> float:
    total = 0.0
    count = 0
    for _ in range(len(days)):
        bucket = grouped[days[rng.randrange(len(days))]]
        total += sum(bucket)
        count += len(bucket)
    return total / count


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)
