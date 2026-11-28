"""Statistics: hit rate, day-clustered bootstrap, and the deflated Sharpe ratio.

Everything here is deterministic given a seed. That is not politeness: the report
quotes confidence intervals, and an interval that moves between two runs of the
same script is not a measurement.

Three choices are stated once and used everywhere:

**HOLD is not a miss.** Abstentions are reported as an abstention rate. Counting
them as misses would let a model improve its score by never trading, and counting
them as hits would do the opposite.

**The bootstrap resamples days, not signals.** Signals from the same day share
market conditions and are correlated, so resampling individual signals would
produce an interval that is too narrow — the standard way small financial samples
get over-interpreted (plan.md §D.2).

**The Sharpe ratio is per-signal and not annualised.** With ~100 signals, an
annualisation factor would be arbitrary; the DSR formula only needs consistency.
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Final

__all__ = [
    "SQRT2",
    "bootstrap_mean_ci",
    "cohens_h",
    "deflated_sharpe_ratio",
    "effect_size",
    "expected_max_sharpe",
    "hit_rate",
    "mean_forward_return",
    "normal_cdf",
    "normal_ppf",
    "sharpe_ratio",
]

SQRT2: Final[float] = math.sqrt(2.0)
_EULER_GAMMA: Final[float] = 0.5772156649015329


# ------------------------------------------------------------------- normality


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def normal_ppf(p: float) -> float:
    """Inverse standard normal CDF (Acklam's rational approximation).

    Implemented here rather than pulling in SciPy: the only use is the expected
    maximum of N draws, and a 30-line routine with a known error bound is easier to
    audit than a new dependency.
    """
    if not 0.0 < p < 1.0:
        raise ValueError(f"p must be in (0, 1), got {p}")
    a = (
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    )
    b = (
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    )
    c = (
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    )
    d = (
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    )
    plow, phigh = 0.02425, 1 - 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1
        )
    if p > phigh:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1
        )
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (
        ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1
    )


# -------------------------------------------------------------------- summary


def hit_rate(hits: Sequence[bool]) -> float:
    """Fraction of directional calls that were right. ``nan`` if there are none."""
    if not hits:
        return float("nan")
    return sum(1 for hit in hits if hit) / len(hits)


def mean_forward_return(returns: Iterable[Decimal]) -> Decimal:
    values = list(returns)
    if not values:
        return Decimal(0)
    return sum(values, Decimal(0)) / Decimal(len(values))


def cohens_h(treatment_rate: float, control_rate: float) -> float:
    """Cohen's h for two proportions: ``2 asin(sqrt(p1)) - 2 asin(sqrt(p2))``.

    The effect size the reviewers asked for. Unlike a raw percentage-point gap it
    is on a stable scale, so a 10-point gap near 50% and near 95% are not reported
    as if they were the same evidence. Sign follows ``treatment - control``.
    """
    if not (0.0 <= treatment_rate <= 1.0 and 0.0 <= control_rate <= 1.0):
        raise ValueError("rates must be in [0, 1]")
    return 2 * math.asin(math.sqrt(treatment_rate)) - 2 * math.asin(
        math.sqrt(control_rate)
    )


def effect_size(
    treatment_hits: Sequence[bool],
    control_hits: Sequence[bool],
    *,
    treatment_clusters: Sequence[int] | None = None,
    control_clusters: Sequence[int] | None = None,
    n_resamples: int = 10_000,
    seed: int = 0,
) -> dict:
    """Hit-rate difference with Cohen's h and a day-clustered interval.

    ``treatment_clusters`` / ``control_clusters`` are the day labels; when both are
    supplied the 95% interval comes from the same independently-resampled bootstrap
    used for the IS−OOS gap. Without them the interval is ``None`` — an interval
    that resampled signals would be too narrow, and printing one would be worse than
    printing none.
    """
    if not treatment_hits or not control_hits:
        raise ValueError("effect_size needs at least one directional call per arm")
    treatment = hit_rate(treatment_hits)
    control = hit_rate(control_hits)
    interval: list[float] | None = None
    if (
        treatment_clusters is not None
        and control_clusters is not None
        and len(treatment_clusters) == len(treatment_hits)
        and len(control_clusters) == len(control_hits)
    ):
        # Lazy import: eval.leakage imports this module, so a module-level import
        # would be circular.
        from eval.leakage import bootstrap_difference_ci

        low, high = bootstrap_difference_ci(
            [1.0 if hit else 0.0 for hit in treatment_hits],
            list(treatment_clusters),
            [1.0 if hit else 0.0 for hit in control_hits],
            list(control_clusters),
            n_resamples=n_resamples,
            seed=seed,
        )
        interval = [low, high]
    return {
        "treatment_rate": treatment,
        "control_rate": control,
        "delta": treatment - control,
        "cohens_h": cohens_h(treatment, control),
        "delta_ci95": interval,
        "n_treatment": len(treatment_hits),
        "n_control": len(control_hits),
        "note": (
            "positive delta means the treatment hit rate is higher; intervals are "
            "day-clustered when clusters are supplied"
        ),
    }


def sharpe_ratio(returns: Sequence[float]) -> float:
    """Mean over standard deviation (ddof=1). ``0.0`` when variance is degenerate."""
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / len(returns)
    variance = sum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
    if variance <= 0:
        return 0.0
    return mean / math.sqrt(variance)


# ------------------------------------------------------------------ bootstrap


def bootstrap_mean_ci(
    values: Sequence[float],
    clusters: Sequence[int],
    *,
    n_resamples: int = 10_000,
    alpha: float = 0.05,
    seed: int = 0,
) -> tuple[float, float]:
    """Percentile CI for the mean, resampling whole clusters (days) with replacement.

    ``values[i]`` belongs to cluster ``clusters[i]``. Every signal of a sampled day
    enters together, which is what carries the within-day correlation into the
    interval. Returns ``(low, high)``; a degenerate input returns the point value.
    """
    if len(values) != len(clusters):
        raise ValueError("values and clusters must be the same length")
    if not values:
        return (float("nan"), float("nan"))
    if n_resamples <= 0:
        raise ValueError("n_resamples must be positive")

    grouped: dict[int, list[float]] = {}
    for value, cluster in zip(values, clusters, strict=True):
        grouped.setdefault(int(cluster), []).append(float(value))
    days = sorted(grouped)
    if len(days) < 2:
        point = sum(values) / len(values)
        return (point, point)

    rng = random.Random(seed)
    means = []
    for _ in range(n_resamples):
        total = 0.0
        count = 0
        for _ in range(len(days)):
            day = days[rng.randrange(len(days))]
            bucket = grouped[day]
            total += sum(bucket)
            count += len(bucket)
        means.append(total / count)
    means.sort()
    low_index = max(0, int(math.floor((alpha / 2) * n_resamples)) - 1)
    high_index = min(n_resamples - 1, int(math.ceil((1 - alpha / 2) * n_resamples)) - 1)
    return (means[low_index], means[high_index])


# ----------------------------------------------------------------------- DSR


def expected_max_sharpe(n_trials: int, *, var_sr: float = 1.0) -> float:
    """Expected maximum Sharpe over ``N`` independent trials (Bailey & López de Prado).

        SR0 = sqrt(var_sr) * ((1 - g) * Z^-1(1 - 1/N) + g * Z^-1(1 - 1/(N e)))

    ``var_sr`` is the variance of the Sharpe estimates across trials. It is *not*
    observable here (we do not run hundreds of variants), so the caller must state
    it; the default of 1.0 is the conservative choice and is written into the
    report next to every DSR number.
    """
    if n_trials < 1:
        raise ValueError("n_trials must be >= 1")
    if n_trials == 1:
        return 0.0
    return math.sqrt(var_sr) * (
        (1 - _EULER_GAMMA) * normal_ppf(1 - 1 / n_trials)
        + _EULER_GAMMA * normal_ppf(1 - 1 / (n_trials * math.e))
    )


def deflated_sharpe_ratio(
    sr: float,
    n_trials: int,
    *,
    var_sr: float = 1.0,
    skew: float = 0.0,
    kurt: float = 3.0,
) -> float:
    """Probability that the observed Sharpe survives ``n_trials`` of selection.

    Uses plan.md §D.4's formula with the standard ``SR0`` above:

        DSR = Phi( (SR - SR0) * sqrt(N - 1) /
                   sqrt(1 - skew*SR + (kurt - 1)/4 * SR^2) )

    ``kurt`` is the *non-excess* kurtosis (3 for a normal). Reported as a
    probability, never as a p-value: the project makes no significance claim.
    """
    if n_trials < 2:
        raise ValueError("n_trials must be >= 2 for a deflation to mean anything")
    sr0 = expected_max_sharpe(n_trials, var_sr=var_sr)
    denominator_sq = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    if denominator_sq <= 0:
        raise ValueError("degenerate denominator: check skew/kurt inputs")
    z = (sr - sr0) * math.sqrt(n_trials - 1) / math.sqrt(denominator_sq)
    return normal_cdf(z)
