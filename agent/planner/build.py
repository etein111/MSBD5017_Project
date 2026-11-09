"""Turn a ``PlanChoice`` into the canonical ``SignalPlan`` — deterministically.

Everything in the resulting plan except ``plan_id`` and ``reasoning_text`` is a
function of the choice, the cutoff block and the template catalogue. That is the
point: the model's free text cannot leak into ``plan_hash``, and replaying the
same choice at the same block reproduces the same plan bytes.
"""

from __future__ import annotations

from decimal import Decimal

from schemas.plan import Action, BlockRef, Condition, Direction, Feature, Rule, SignalPlan

from .choice import PlanChoice
from .templates import MIRRORED_OP, ConditionSpec, parse_theta, template


def build_plan(
    choice: PlanChoice,
    *,
    asset: str,
    created_at_block: BlockRef,
    horizon_blocks: int,
) -> SignalPlan:
    spec = template(choice.template_id)
    theta = Decimal(parse_theta(choice.template_id, choice.theta))
    mirror = choice.direction == "SELL"

    features = [
        Feature(id=f"f{index + 1}", metric=item.metric, window_blocks=item.window)
        for index, item in enumerate(spec.features)
    ]
    transforms = [item.to_dict(f"t{index + 1}") for index, item in enumerate(spec.transforms)]
    conditions = [
        Condition(lhs=c.lhs, op=MIRRORED_OP[c.op] if mirror else c.op, rhs=_rhs(c, theta, mirror))
        for c in spec.conditions
    ]

    return SignalPlan(
        created_at_block=created_at_block,
        asset=asset,
        horizon_blocks=horizon_blocks,
        features=features,
        transforms=transforms,
        rule=Rule(
            conditions=conditions,
            combine=spec.combine,
            action=Action(direction=Direction(choice.direction)),
        ),
        reasoning_text=choice.reasoning_text,
    )


def _rhs(condition: ConditionSpec, theta: Decimal, mirror: bool) -> int | str:
    """Resolve ``$theta`` / ``$neg_theta`` / a constant, then mirror if needed.

    Mirroring negates the right-hand side as well as flipping the comparator, so
    ``> 1`` becomes ``< -1`` — the opposite side of the same level, not merely
    "not greater than".
    """
    if condition.rhs == "$theta":
        value = theta
    elif condition.rhs == "$neg_theta":
        value = -theta
    else:
        value = Decimal(str(condition.rhs))
    if mirror:
        value = -value
    if value == value.to_integral_value():
        return int(value)
    return format(value.normalize(), "f")


__all__ = ["build_plan"]
