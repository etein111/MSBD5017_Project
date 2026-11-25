"""Render a ``SignalPlan`` as readable Python for review and backtesting.

This is the "write strategy code, don't place trades" extension: the agent's
output is already a typed plan, and this turns it into a short, auditable
snippet a human (or a DeFi bot) can read and run. The code is a faithful,
human-readable restatement of the plan — it is **not** the executor, which
stays the single source of numeric truth.

The renderer maps internal ids (``f1``, ``t1``) to metric names and block
windows to human durations, so a reviewer reads ``momentum(12h) > 2%`` rather
than ``f1 > 0.01``.
"""

from __future__ import annotations

from agent.metrics.definitions import METRIC_SPECS
from schemas.plan import (
    PeriodTransform,
    RatioTransform,
    SignalPlan,
    WindowTransform,
)

#: 12-second blocks -> human duration.
_BLOCK_SECONDS = 12
_DAY = 86_400


def _human(blocks: int) -> str:
    seconds = blocks * _BLOCK_SECONDS
    if seconds % _DAY == 0:
        return f"{seconds // _DAY}d"
    if seconds % 3_600 == 0:
        return f"{seconds // 3_600}h"
    return f"{blocks} blocks"


def _metric(name: str, window: int) -> str:
    spec = METRIC_SPECS.get(name)
    unit = spec.unit if spec else ""
    if spec is not None and not spec.windowed:
        return f"{name} ({unit})"
    return f"{name}[{_human(window)}] ({unit})"


def plan_to_code(plan: SignalPlan) -> str:
    """Faithful, readable Python restatement of a plan. For review, not execution."""
    asset = plan.asset
    block = plan.created_at_block.block_number
    horizon = _human(plan.horizon_blocks)
    direction = plan.rule.action.direction.value

    out: list[str] = []
    out.append(f"# {asset} · signal at block {block} · hold for {horizon}")
    out.append(f"# action: {direction}")

    # features
    for feature in plan.features:
        out.append(f"{feature.id} = metrics.{_metric(feature.metric, feature.window_blocks)}")

    # transforms
    for transform in plan.transforms:
        if isinstance(transform, WindowTransform):
            out.append(
                f"{transform.id} = {transform.op}({transform.input}, "
                f"window={_human(transform.window)})"
            )
        elif isinstance(transform, PeriodTransform):
            out.append(
                f"{transform.id} = {transform.op}({transform.input}, "
                f"periods={_human(transform.periods)})"
            )
        elif isinstance(transform, RatioTransform):
            out.append(
                f"{transform.id} = ratio({transform.numerator}, {transform.denominator})"
            )

    # conditions
    checks = [
        f"{condition.lhs} {condition.op} {condition.rhs}"
        for condition in plan.rule.conditions
    ]
    joiner = " and " if plan.rule.combine == "all" else " or "
    out.append(f"triggered = {joiner.join(checks)}")
    out.append(f"signal = '{direction}' if triggered else 'HOLD'")
    return "\n".join(out) + "\n"


__all__ = ["plan_to_code"]
