"""The template catalogue — the planner's entire hypothesis space.

plan.md §C.4 narrows A4 to "choose among 6–8 preset templates and fill in the
thresholds". This module is that set, and it is deliberately small and frozen:

* the **structure** of a plan is not model output — only the choice of template,
  the direction, and one threshold are;
* therefore ``plan_hash`` lands in an enumerable space, which is what makes the
  trial count defensible (DSR needs N) and lets a third party enumerate what the
  agent *could* have chosen;
* the catalogue is hashed (``catalogue_hash``) and recorded with every run, so a
  template edit is visible instead of silently changing what a past plan means.

Each template states its **BUY** conditions. SELL is the mirror: every
comparator flips and every right-hand side is negated. That is not the logical
negation of the conjunction — it is the opposite-side strategy, which is the
thing an evaluator will actually compare against.

Placeholders: ``$theta`` is the model-filled threshold; ``$neg_theta`` is its
negation. Constants are literal decimal strings or ints (never floats — F2).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from schemas.canon import sha256_payload

TEMPLATES_VERSION = "planner-templates/1.0"


@dataclass(frozen=True)
class FeatureSpec:
    metric: str
    window: int


@dataclass(frozen=True)
class TransformSpec:
    op: str
    input: str
    window: int | None = None
    periods: int | None = None

    def to_dict(self, transform_id: str) -> dict:
        node: dict = {"id": transform_id, "op": self.op, "input": self.input}
        if self.window is not None:
            node["window"] = self.window
        if self.periods is not None:
            node["periods"] = self.periods
        return node


@dataclass(frozen=True)
class ConditionSpec:
    lhs: str
    op: str
    rhs: str | int  # "$theta", "$neg_theta", or a constant


@dataclass(frozen=True)
class Template:
    id: str
    title: str
    description: str
    features: tuple[FeatureSpec, ...]
    transforms: tuple[TransformSpec, ...]
    conditions: tuple[ConditionSpec, ...]
    theta_min: str
    theta_max: str
    theta_default: str
    theta_unit: str
    combine: str = "all"

    def theta_range(self) -> tuple[Decimal, Decimal]:
        return Decimal(self.theta_min), Decimal(self.theta_max)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "features": [{"metric": f.metric, "window": f.window} for f in self.features],
            "transforms": [t.to_dict(f"t{i + 1}") for i, t in enumerate(self.transforms)],
            "conditions": [{"lhs": c.lhs, "op": c.op, "rhs": c.rhs} for c in self.conditions],
            "theta": {
                "min": self.theta_min,
                "max": self.theta_max,
                "default": self.theta_default,
                "unit": self.theta_unit,
            },
            "combine": self.combine,
        }


TEMPLATES: tuple[Template, ...] = (
    Template(
        id="flow_pressure",
        title="Flow pressure",
        description=(
            "Buy when the last 12h of net taker flow is unusual relative to its own "
            "recent 24h windows; sell on the mirror."
        ),
        features=(FeatureSpec("net_flow_usd", 3600),),
        transforms=(TransformSpec("zscore", "f1", window=7200),),
        conditions=(ConditionSpec("t1", ">", "$theta"),),
        theta_min="0.5",
        theta_max="3.0",
        theta_default="1.5",
        theta_unit="z-score",
    ),
    Template(
        id="volume_spike",
        title="Volume spike",
        description=(
            "Buy when 12h volume is a statistical outlier against recent 24h "
            "windows; sell on the mirror. Direction of price is not part of the "
            "trigger."
        ),
        features=(FeatureSpec("dex_volume_usd", 3600),),
        transforms=(TransformSpec("zscore", "f1", window=7200),),
        conditions=(ConditionSpec("t1", ">", "$theta"),),
        theta_min="0.5",
        theta_max="3.0",
        theta_default="1.5",
        theta_unit="z-score",
    ),
    Template(
        id="trend_follow",
        title="Trend follow",
        description=(
            "Buy when 12h price momentum exceeds a threshold; sell when it is below the negation."
        ),
        features=(FeatureSpec("price_momentum", 3600),),
        transforms=(),
        conditions=(ConditionSpec("f1", ">", "$theta"),),
        theta_min="0.002",
        theta_max="0.05",
        theta_default="0.01",
        theta_unit="fraction (0.01 = 1%)",
    ),
    Template(
        id="mean_reversion",
        title="Mean reversion",
        description="Buy after a 24h drop larger than the threshold; sell after the mirrored rise.",
        features=(FeatureSpec("price_momentum", 7200),),
        transforms=(),
        conditions=(ConditionSpec("f1", "<", "$neg_theta"),),
        theta_min="0.002",
        theta_max="0.05",
        theta_default="0.01",
        theta_unit="fraction (0.01 = 1%)",
    ),
    Template(
        id="liquidity_shock",
        title="Liquidity shock",
        description=(
            "Buy when 12h liquidity fell by more than the threshold while volume is "
            "elevated (z > 1); the mirror sells when liquidity rose while volume is "
            "depressed."
        ),
        features=(
            FeatureSpec("liquidity_change", 3600),
            FeatureSpec("dex_volume_usd", 3600),
        ),
        transforms=(TransformSpec("zscore", "f2", window=7200),),
        conditions=(
            ConditionSpec("f1", "<", "$neg_theta"),
            ConditionSpec("t1", ">", "1"),
        ),
        theta_min="0.05",
        theta_max="0.5",
        theta_default="0.1",
        theta_unit="fraction (0.1 = 10% liquidity drop)",
    ),
    Template(
        id="carry_regime",
        title="Carry regime",
        description=(
            "Buy when leverage is cheap (borrow rate below the threshold) and 12h "
            "momentum is positive; the mirror is expensive leverage with negative "
            "momentum."
        ),
        features=(FeatureSpec("borrow_rate", 0), FeatureSpec("price_momentum", 3600)),
        transforms=(),
        conditions=(ConditionSpec("f1", "<", "$theta"), ConditionSpec("f2", ">", "0")),
        theta_min="0.01",
        theta_max="0.15",
        theta_default="0.05",
        theta_unit="fraction, annualised (0.05 = 5% APR)",
    ),
    Template(
        id="confirmed_breakout",
        title="Confirmed breakout",
        description=(
            "Buy when 24h momentum exceeds the threshold and 24h volume is elevated "
            "(z > 1), so the move is not a thin-market artifact."
        ),
        features=(
            FeatureSpec("price_momentum", 7200),
            FeatureSpec("dex_volume_usd", 7200),
        ),
        transforms=(TransformSpec("zscore", "f2", window=7200),),
        conditions=(
            ConditionSpec("f1", ">", "$theta"),
            ConditionSpec("t1", ">", "1"),
        ),
        theta_min="0.005",
        theta_max="0.10",
        theta_default="0.02",
        theta_unit="fraction (0.02 = 2%)",
    ),
)

TEMPLATE_IDS: tuple[str, ...] = tuple(t.id for t in TEMPLATES)
_BY_ID = {t.id: t for t in TEMPLATES}

MIRRORED_OP = {">": "<", "<": ">", ">=": "<=", "<=": ">="}


def template(template_id: str) -> Template:
    try:
        return _BY_ID[template_id]
    except KeyError:
        raise KeyError(
            f"unknown template {template_id!r}; {TEMPLATES_VERSION} defines {list(TEMPLATE_IDS)}"
        ) from None


def catalogue_hash() -> str:
    return sha256_payload(
        {
            "templates_version": TEMPLATES_VERSION,
            "templates": [t.to_dict() for t in TEMPLATES],
        }
    )


def parse_theta(template_id: str, raw: str) -> str:
    """Validate and canonicalise a model-supplied threshold.

    Returns a canonical decimal string — the same normalisation ``Condition``
    applies — so ``"1.50"`` and ``"1.5"`` cannot produce different plan hashes
    for the same decision.
    """
    spec = template(template_id)
    try:
        value = Decimal(raw)
    except (InvalidOperation, TypeError):
        raise ValueError(f"theta {raw!r} is not a decimal") from None
    if not value.is_finite():
        raise ValueError(f"theta {raw!r} is not finite")
    low, high = spec.theta_range()
    if not (low <= value <= high):
        raise ValueError(
            f"theta {raw!r} outside [{spec.theta_min}, {spec.theta_max}] for {template_id}"
        )
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


__all__ = [
    "MIRRORED_OP",
    "TEMPLATES",
    "TEMPLATES_VERSION",
    "TEMPLATE_IDS",
    "ConditionSpec",
    "FeatureSpec",
    "Template",
    "TransformSpec",
    "catalogue_hash",
    "parse_theta",
    "template",
]
