"""B10 rule-based baseline: a two-condition rule whose parameters are chosen on IS.

plan.md §D.3: "two conditions combined, parameters selected on IS, not re-tuned on
OOS; record the selection procedure and the trial count". The search space is
fixed here, before any result is seen, and every candidate counts as a trial:

* primary signal (one of four metric/window pairs), with three thresholds each;
* confirmation: 12h ``volume_z`` above 0 or above 1;
* mode: ``follow`` (BUY when the primary is above +theta, SELL below -theta) or
  ``fade`` (the opposite directions on the same conditions).

4 x 3 x 2 x 2 = 48 trials. Selection maximises the mean signed forward return on
IS among candidates with at least ``MIN_TRADES`` non-HOLD signals; ties break on
hit rate, then on the candidate id, so the choice is deterministic. The chosen
parameters are frozen in ``rule_combo_v1.json`` and only that rule runs on OOS.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from itertools import product
from pathlib import Path

from agent.baselines import _plan
from schemas.plan import BlockRef, Condition, Direction, Feature, SignalPlan

SEARCH_VERSION = "rule-combo-search/1"
MIN_TRADES = 15
FROZEN_PATH = Path(__file__).with_name("rule_combo_v1.json")

PRIMARIES: dict[tuple[str, int], tuple[str, ...]] = {
    ("price_momentum", 3600): ("0.005", "0.01", "0.02"),
    ("price_momentum", 7200): ("0.005", "0.01", "0.02"),
    ("net_flow_z", 3600): ("0.5", "1", "1.5"),
    ("liquidity_change", 3600): ("0.02", "0.05", "0.1"),
}
CONFIRMATIONS = ("0", "1")
MODES = ("follow", "fade")


@dataclass(frozen=True)
class RuleParams:
    metric: str
    window: int
    theta: str
    volume_z_min: str
    mode: str

    @property
    def candidate_id(self) -> str:
        return f"{self.metric}@{self.window}>{self.theta}|vz>{self.volume_z_min}|{self.mode}"

    def to_dict(self) -> dict:
        return {**asdict(self), "candidate_id": self.candidate_id}


def candidates() -> list[RuleParams]:
    """The full pre-registered search space, in a fixed order."""
    return [
        RuleParams(metric, window, theta, vz, mode)
        for ((metric, window), thetas), vz, mode in product(
            PRIMARIES.items(), CONFIRMATIONS, MODES
        )
        for theta in thetas
    ]


def plans(params: RuleParams, asset: str, created: BlockRef, horizon: int) -> list[SignalPlan]:
    """BUY-side and SELL-side plans for one candidate (evaluated in that order)."""
    features = [
        Feature(id="f1", metric=params.metric, window_blocks=params.window),
        Feature(id="f2", metric="volume_z", window_blocks=3600),
    ]
    theta = Decimal(params.theta)
    up = Condition(lhs="f1", op=">", rhs=format(theta, "f"))
    down = Condition(lhs="f1", op="<", rhs=format(-theta, "f"))
    confirm = Condition(lhs="f2", op=">", rhs=params.volume_z_min)
    buy_on, sell_on = (up, down) if params.mode == "follow" else (down, up)
    name = f"rule_combo[{params.candidate_id}]"
    return [
        _plan(name, asset, created, horizon, features, [], [buy_on, confirm], Direction.BUY),
        _plan(name, asset, created, horizon, features, [], [sell_on, confirm], Direction.SELL),
    ]


def score(signed_returns: list[Decimal | None]) -> dict:
    """Summary used for selection; ``None`` marks a HOLD."""
    traded = [r for r in signed_returns if r is not None]
    if not traded:
        return {"trades": 0, "hit_rate": None, "mean_signed_return": None}
    return {
        "trades": len(traded),
        "hit_rate": sum(r > 0 for r in traded) / len(traded),
        "mean_signed_return": sum(traded, Decimal(0)) / len(traded),
    }


def select(trials: list[tuple[RuleParams, dict]], min_trades: int = MIN_TRADES) -> RuleParams:
    eligible = [(p, s) for p, s in trials if s["trades"] >= min_trades]
    if not eligible:
        raise ValueError(f"no candidate reached {min_trades} trades")
    best = max(
        eligible,
        key=lambda item: (item[1]["mean_signed_return"], item[1]["hit_rate"],
                          # Reverse id order so the earliest id wins a full tie.
                          tuple(-ord(c) for c in item[0].candidate_id)),
    )
    return best[0]


def load_frozen(path: Path = FROZEN_PATH) -> RuleParams:
    data = json.loads(path.read_text())
    if data["search_version"] != SEARCH_VERSION:
        raise ValueError("frozen rule was selected with a different search space")
    chosen = data["selected"]
    return RuleParams(chosen["metric"], chosen["window"], chosen["theta"],
                      chosen["volume_z_min"], chosen["mode"])
