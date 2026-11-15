"""B10: leak-proof baselines (plan.md §D.3), run through the same ``execute()``.

Every baseline is a ``SignalPlan`` (or a BUY/SELL pair of plans) evaluated by
the deterministic executor against the same ``MetricsTable`` the agent sees.
Nothing here reads data: the only inputs are the plan's cutoff ``BlockRef`` and
the table, so a baseline cannot see past the cutoff any more than the agent can.

Two-sided baselines are a pair of one-sided plans. The BUY plan is evaluated
first; if it does not trigger, the SELL plan is; if neither does, the BUY
plan's HOLD result stands. The returned plan is the one whose result is
returned, so ``build_signal_record`` binds the record to the plan that decided.

Rule-based baseline: see ``rule_combo``. Its parameters are selected on IS by
``scripts/select_rule_combo.py``, recorded with the full trial list, and frozen
before it runs on OOS.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass

from agent.executor import ExecutionResult, MetricsTable, execute
from schemas.plan import (
    Action,
    BlockRef,
    Condition,
    Direction,
    Feature,
    Rule,
    SignalPlan,
    WindowTransform,
)

BASELINES_VERSION = "baselines/1.0"
RANDOM_SEED = "msbd5017-b10"


@dataclass(frozen=True)
class BaselineDecision:
    baseline: str
    plan: SignalPlan
    result: ExecutionResult


def _plan(
    name: str, asset: str, created: BlockRef, horizon: int, features, transforms, conditions,
    direction: Direction,
) -> SignalPlan:
    return SignalPlan(
        # A stable id so a baseline plan is byte-identical across reruns.
        plan_id=str(_uuid(f"{BASELINES_VERSION}/{name}/{direction.value}/{asset}/"
                          f"{created.block_number}")),
        created_at_block=created,
        asset=asset,
        horizon_blocks=horizon,
        features=features,
        transforms=transforms,
        rule=Rule(conditions=conditions, combine="all", action=Action(direction=direction)),
        reasoning_text=f"{BASELINES_VERSION} {name}",
    )


def _uuid(text: str) -> str:
    digest = hashlib.sha256(text.encode()).hexdigest()
    return f"{digest[:8]}-{digest[8:12]}-4{digest[13:16]}-8{digest[17:20]}-{digest[20:32]}"


_PRICE = [Feature(id="f1", metric="spot_price", window_blocks=0)]
_ALWAYS = [Condition(lhs="f1", op=">", rhs=0)]


def always_long(asset: str, created: BlockRef, horizon: int) -> list[SignalPlan]:
    """BUY at every cutoff; the condition only requires a sampled price."""
    return [_plan("always_long", asset, created, horizon, _PRICE, [], _ALWAYS, Direction.BUY)]


def random_direction(asset: str, created: BlockRef, horizon: int) -> list[SignalPlan]:
    """A fixed-seed coin flip per (asset, cutoff block), executed as an always-true plan."""
    key = f"{RANDOM_SEED}/{asset}/{created.block_number}".encode()
    direction = Direction.BUY if hashlib.sha256(key).digest()[0] < 128 else Direction.SELL
    return [_plan("random", asset, created, horizon, _PRICE, [], _ALWAYS, direction)]


def ma_cross(asset: str, created: BlockRef, horizon: int) -> list[SignalPlan]:
    """3600-block MA of spot price above (BUY) or below (SELL) its 7200-block MA."""
    transforms = [
        WindowTransform(id="t1", op="mean", input="f1", window=3600),
        WindowTransform(id="t2", op="mean", input="f1", window=7200),
    ]
    return [
        _plan("ma_cross", asset, created, horizon, _PRICE, transforms,
              [Condition(lhs="t1", op=op, rhs="t2")], direction)
        for op, direction in ((">", Direction.BUY), ("<", Direction.SELL))
    ]


def net_flow_momentum(asset: str, created: BlockRef, horizon: int) -> list[SignalPlan]:
    """12h net-flow z-score above 1 (BUY) or below -1 (SELL)."""
    features = [Feature(id="f1", metric="net_flow_z", window_blocks=3600)]
    return [
        _plan("net_flow_momentum", asset, created, horizon, features, [],
              [Condition(lhs="f1", op=op, rhs=rhs)], direction)
        for op, rhs, direction in ((">", 1, Direction.BUY), ("<", -1, Direction.SELL))
    ]


def liquidity_momentum(asset: str, created: BlockRef, horizon: int) -> list[SignalPlan]:
    """Sign of the 12h change in active-band liquidity depth."""
    features = [Feature(id="f1", metric="liquidity_change", window_blocks=3600)]
    return [
        _plan("liquidity_momentum", asset, created, horizon, features, [],
              [Condition(lhs="f1", op=op, rhs=0)], direction)
        for op, direction in ((">", Direction.BUY), ("<", Direction.SELL))
    ]


BASELINES: dict[str, Callable[[str, BlockRef, int], list[SignalPlan]]] = {
    "always_long": always_long,
    "random": random_direction,
    "ma_cross": ma_cross,
    "net_flow_momentum": net_flow_momentum,
    "liquidity_momentum": liquidity_momentum,
}


def decide(
    name: str, table: MetricsTable, created: BlockRef, horizon: int, version: str
) -> BaselineDecision:
    """Run baseline ``name`` at ``created`` through ``execute``."""
    if created.block_number != table.as_of_block:
        raise ValueError("baseline cutoff must equal the table cutoff")
    return decide_plans(name, BASELINES[name](table.asset, created, horizon), table, version)


def decide_plans(
    name: str, plans: list[SignalPlan], table: MetricsTable, version: str
) -> BaselineDecision:
    """Evaluate one-sided plans in order; the first that acts (or fails) decides."""
    first = None
    for plan in plans:
        if plan.created_at_block.block_number != table.as_of_block:
            raise ValueError("baseline cutoff must equal the table cutoff")
        result = execute(plan, table, version)
        if first is None:
            first = BaselineDecision(name, plan, result)
        if result.status != "OK" or result.direction is not Direction.HOLD:
            return BaselineDecision(name, plan, result)
    return first


__all__ = ["BASELINES", "BASELINES_VERSION", "BaselineDecision", "decide", "decide_plans"]
