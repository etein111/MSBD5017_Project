"""The pure body of ``execute``: plan + table -> decision.

Numeric semantics, stated once because the verifier must not invent its own:

* **Scale.** A feature's stored integer is divided by ``10**scale`` from
  ``METRIC_SPECS``; comparisons and transforms therefore happen in each
  metric's human unit. ``price_momentum`` is a fraction, ``dex_volume_usd`` is
  USD, and the fixed-point scale never leaks into a threshold.
* **Sampling.** A DSL window/period is measured in blocks; the table is sampled
  every ``interval`` blocks. A window must be a positive multiple of the
  interval, otherwise the sample count would be a rounded guess — rejected.
* **Windows are half-open** ``(end - W, end]``: ``W // interval`` samples,
  ending at the cutoff, matching ``metrics/1.0``.
* **Arithmetic** is ``Decimal`` at ``PRECISION`` with half-even rounding, the
  same context A2 uses. ``std``/``zscore`` use the population standard
  deviation (ddof=0). Undefined quantities (zero variance, zero denominator,
  too little history) are ``None`` and make the result ``DATA_INCOMPLETE`` —
  never zero, never a silent HOLD.
* **Precision is not a float.** Every intermediate is ``Decimal``; floats exist
  only in the report-facing ``confidence``/``evidence`` fields.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from agent.metrics.base import PRECISION
from agent.metrics.definitions import METRIC_SPECS
from agent.metrics.derived import DataIncomplete, zscore
from schemas.plan import (
    Direction,
    PeriodTransform,
    RatioTransform,
    SignalPlan,
    WindowTransform,
)
from schemas.signal import Evidence

from .protocols import MetricsTable
from .result import ExecutionResult, ExecutorError

_ID = re.compile(r"^[ft][0-9]{1,2}$")

_COMPARE = {
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}

_WINDOW_OPS = frozenset({"mean", "std", "zscore", "rolling_max", "rolling_min", "rank"})


def execute(plan: SignalPlan, metrics: MetricsTable, version: str) -> ExecutionResult:
    """Run ``plan`` against ``metrics``. Pure and deterministic."""
    if not version:
        raise ExecutorError("version must be a non-empty string")
    _check_binding(plan, metrics)

    with localcontext() as ctx:
        ctx.prec = PRECISION
        ctx.rounding = ROUND_HALF_EVEN
        series, units = _build_series(plan, metrics)
        return _evaluate(plan, metrics, series, units, version)


# ------------------------------------------------------------------- bindings


def _check_binding(plan: SignalPlan, metrics: MetricsTable) -> None:
    if plan.asset != metrics.asset:
        raise ExecutorError(f"plan asset {plan.asset!r} != table asset {metrics.asset!r}")
    if plan.created_at_block.block_number != metrics.as_of_block:
        raise ExecutorError(
            f"plan created at block {plan.created_at_block.block_number}, "
            f"table is as of {metrics.as_of_block}"
        )
    if metrics.interval <= 0:
        raise ExecutorError(f"metrics interval must be positive, got {metrics.interval}")


# --------------------------------------------------------------------- series


def _build_series(
    plan: SignalPlan, metrics: MetricsTable
) -> tuple[dict[str, tuple[Decimal | None, ...]], dict[str, str | None]]:
    series: dict[str, tuple[Decimal | None, ...]] = {}
    units: dict[str, str | None] = {}

    for feature in plan.features:
        spec = METRIC_SPECS.get(feature.metric)
        if spec is None:
            raise ExecutorError(f"unknown metric {feature.metric!r} in feature {feature.id}")
        try:
            raw = metrics.series(feature.metric, feature.window_blocks)
        except KeyError as exc:
            raise ExecutorError(
                f"metrics table has no column ({feature.metric}, {feature.window_blocks})"
            ) from exc
        scale = Decimal(10) ** spec.scale
        series[feature.id] = tuple(Decimal(int(value)) / scale for value in raw)
        units[feature.id] = spec.unit

    for transform in plan.transforms:
        if isinstance(transform, WindowTransform):
            series[transform.id] = _window_series(transform, metrics.interval, series)
        elif isinstance(transform, PeriodTransform):
            series[transform.id] = _period_series(transform, metrics.interval, series)
        else:
            series[transform.id] = _ratio_series(transform, series)
        units[transform.id] = None

    return series, units


def _window_series(
    transform: WindowTransform,
    interval: int,
    series: dict[str, tuple[Decimal | None, ...]],
) -> tuple[Decimal | None, ...]:
    if transform.op not in _WINDOW_OPS:  # pragma: no cover - schema guards this
        raise ExecutorError(f"unknown window op {transform.op!r}")
    samples = _samples(transform.window, interval, f"{transform.id}.window")
    source = series[transform.input]
    out: list[Decimal | None] = []
    for index in range(len(source)):
        start = index - samples + 1
        if start < 0:
            out.append(None)
            continue
        window = source[start : index + 1]
        if any(value is None for value in window):
            out.append(None)
            continue
        out.append(_apply_window_op(transform.op, window))
    return tuple(out)


def _apply_window_op(op: str, window: Sequence[Decimal | None]) -> Decimal | None:
    values = [value for value in window if value is not None]
    if len(values) != len(window):  # pragma: no cover - caller filters first
        return None
    if op == "mean":
        return sum(values, Decimal(0)) / Decimal(len(values))
    if op == "std":
        if len(values) < 2:
            return None
        mean = sum(values, Decimal(0)) / Decimal(len(values))
        variance = sum(((value - mean) ** 2 for value in values), Decimal(0)) / Decimal(len(values))
        if variance == 0:
            return None
        return variance.sqrt()
    if op == "zscore":
        try:
            return zscore(values)
        except DataIncomplete:
            return None
    if op == "rolling_max":
        return max(values)
    if op == "rolling_min":
        return min(values)
    if op == "rank":
        latest = values[-1]
        # Fraction of the window at or below the latest value, in (0, 1].
        return Decimal(sum(1 for value in values if value <= latest)) / Decimal(len(values))
    return None


def _period_series(
    transform: PeriodTransform,
    interval: int,
    series: dict[str, tuple[Decimal | None, ...]],
) -> tuple[Decimal | None, ...]:
    lag = _samples(transform.periods, interval, f"{transform.id}.periods")
    source = series[transform.input]
    out: list[Decimal | None] = []
    for index in range(len(source)):
        previous_index = index - lag
        if previous_index < 0:
            out.append(None)
            continue
        current, previous = source[index], source[previous_index]
        if current is None or previous is None:
            out.append(None)
            continue
        if transform.op == "diff":
            out.append(current - previous)
        elif previous == 0:
            out.append(None)
        else:
            out.append(current / previous - 1)
    return tuple(out)


def _ratio_series(
    transform: RatioTransform,
    series: dict[str, tuple[Decimal | None, ...]],
) -> tuple[Decimal | None, ...]:
    numerator = series[transform.numerator]
    denominator = series[transform.denominator]
    if len(numerator) != len(denominator):  # pragma: no cover - one block axis
        raise ExecutorError(f"{transform.id}: numerator/denominator series lengths differ")
    return tuple(
        None if top is None or bottom is None or bottom == 0 else top / bottom
        for top, bottom in zip(numerator, denominator, strict=True)
    )


def _samples(blocks: int, interval: int, label: str) -> int:
    if blocks <= 0:
        raise ExecutorError(f"{label} must be positive, got {blocks}")
    if blocks % interval:
        raise ExecutorError(f"{label} {blocks} is not a multiple of the sample interval {interval}")
    return blocks // interval


# ---------------------------------------------------------------- conditions


def _evaluate(
    plan: SignalPlan,
    metrics: MetricsTable,
    series: dict[str, tuple[Decimal | None, ...]],
    units: dict[str, str | None],
    version: str,
) -> ExecutionResult:
    common = {
        "asset": plan.asset,
        "horizon_blocks": plan.horizon_blocks,
        "cutoff_block": metrics.as_of_block,
        "plan_hash": plan.plan_hash(),
        "executor_version": version,
    }

    satisfied: list[bool] = []
    margins: list[Decimal] = []
    evidence: list[Evidence] = []
    seen: set[str] = set()

    for index, condition in enumerate(plan.rule.conditions):
        left = _node_value(condition.lhs, series)
        right = _rhs_value(condition.rhs, series)
        if left is None or right is None:
            missing = condition.lhs if left is None else str(condition.rhs)
            return ExecutionResult(
                status="DATA_INCOMPLETE",
                direction=Direction.HOLD,
                confidence=0.0,
                evidence=(),
                detail=f"condition[{index}] cannot be evaluated: {missing} has no value",
                **common,
            )
        satisfied.append(_COMPARE[condition.op](left, right))
        margins.append(min(Decimal(1), abs(left - right) / max(abs(right), Decimal(1))))
        if condition.lhs not in seen:
            seen.add(condition.lhs)
            evidence.append(
                Evidence(
                    feature=condition.lhs,
                    value=float(left),
                    unit=units.get(condition.lhs) if _ID.match(condition.lhs) else None,
                )
            )

    combine = all if plan.rule.combine == "all" else any
    triggered = combine(satisfied)
    confidence = float(sum(margins, Decimal(0)) / Decimal(len(margins))) if triggered else 0.0
    return ExecutionResult(
        status="OK",
        direction=plan.rule.action.direction if triggered else Direction.HOLD,
        confidence=confidence,
        evidence=tuple(evidence),
        **common,
    )


def _node_value(ref: str, series: dict[str, tuple[Decimal | None, ...]]) -> Decimal | None:
    values = series.get(ref)
    if values is None:
        raise ExecutorError(f"reference {ref!r} is not a defined feature/transform")
    return values[-1] if values else None


def _rhs_value(rhs: int | str, series: dict[str, tuple[Decimal | None, ...]]) -> Decimal | None:
    if isinstance(rhs, int):
        return Decimal(rhs)
    if _ID.match(rhs):
        return _node_value(rhs, series)
    return Decimal(rhs)


__all__ = ["execute"]
