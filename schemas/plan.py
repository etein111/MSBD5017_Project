"""SignalPlan DSL v1.0 — the only thing the LLM is allowed to emit.

Why a DSL at all: the LLM must not compute numbers. It chooses *which* features,
*which* transforms and *which* thresholds; `execute()` turns that choice into a
signal deterministically. This is what makes L2 (pipeline replay) possible —
a third party re-runs `execute(plan, metrics)` and must get the same bytes.

Hard constraints enforced here (plan.md §C.4), so that a schema-invalid plan is
rejected before it can reach the executor or the chain:

* ``window_blocks`` / ``periods`` are non-negative and look **backwards only** —
  the DSL has no syntax for a forward window, therefore "reference data after
  ``created_at_block``" is unrepresentable rather than merely discouraged;
* operator whitelist, closed set;
* complexity budget ``features <= 8``, ``transforms <= 12``, ``conditions <= 6``;
* transforms and conditions may only reference ids defined earlier (a DAG with
  a fixed topological order), so no cycles and no forward references;
* ``reasoning_text`` is excluded from every hash.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .canon import sha256_payload

SCHEMA_VERSION = "signal-plan/1.1"

MAX_FEATURES = 8
MAX_TRANSFORMS = 12
MAX_CONDITIONS = 6
MAX_WINDOW_BLOCKS = 2_000_000

#: Closed operator set. Adding one is a schema-version bump because the verifier
#: must implement the same semantics (L2 replay) — this is a two-implementation
#: contract, not a convenience list.
TRANSFORM_OPS = Literal[
    "mean", "std", "zscore", "pct_change", "diff",
    "rolling_max", "rolling_min", "rank", "ratio",
]

#: Which argument shape each operator takes. This table is now *documentation*:
#: the same split is enforced structurally by the discriminated union below.
OPS_REQUIRING_WINDOW = {"mean", "std", "zscore", "rolling_max", "rolling_min", "rank"}
OPS_REQUIRING_PERIODS = {"pct_change", "diff"}
OPS_TWO_OPERAND = {"ratio"}

COMPARATORS = Literal[">", ">=", "<", "<=", "==", "!="]

FeatureId = Annotated[str, Field(pattern=r"^f[0-9]{1,2}$")]
TransformId = Annotated[str, Field(pattern=r"^t[0-9]{1,2}$")]

#: A condition's right-hand side is either a reference to a defined node or a
#: decimal literal carried as a string.
ID_PATTERN = re.compile(r"^[ft][0-9]{1,2}$")
DECIMAL_PATTERN = re.compile(r"^-?[0-9]+(\.[0-9]+)?$")


#: ``(str, Enum)`` rather than ``StrEnum`` on purpose: ``str(Direction.BUY)``
#: stays ``"Direction.BUY"``, which downstream code and older callers rely on.
class Direction(str, Enum):  # noqa: UP042
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class BlockRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    chain_id: int = Field(..., ge=1)
    block_number: int = Field(..., ge=0)
    block_hash: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")


class Feature(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: FeatureId
    metric: str = Field(..., min_length=1)
    window_blocks: int = Field(..., ge=0, le=2_000_000)


class _TransformBase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: TransformId
    input: str = Field(..., min_length=2)


class WindowTransform(_TransformBase):
    """Lookback sibling: the operator consumes a trailing window."""

    op: Literal["mean", "std", "zscore", "rolling_max", "rolling_min", "rank"]
    window: int = Field(..., ge=0, le=MAX_WINDOW_BLOCKS)


class PeriodTransform(_TransformBase):
    """Lag sibling: the operator compares against ``periods`` blocks ago."""

    op: Literal["pct_change", "diff"]
    periods: int = Field(..., ge=0, le=MAX_WINDOW_BLOCKS)


class RatioTransform(BaseModel):
    """Two-operand sibling: no window at all — two node references."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: TransformId
    op: Literal["ratio"]
    numerator: str = Field(..., min_length=2)
    denominator: str = Field(..., min_length=2)


#: **Deliberate Gate 0 revision (v1.0 → v1.1).**
#:
#: v1.0 had one flat ``Transform`` with optional ``window`` and ``periods``, and
#: enforced "op X requires window Y" in a *Python* validator. A0 showed why that
#: is not good enough: guided decoding guarantees the JSON matches the schema, so
#: the model happily emitted ``{"op": "ratio", "window": 3600}`` — structurally
#: valid, semantically wrong — and 35% of plans were rejected after generation.
#:
#: Encoding the constraint as a discriminated union on ``op`` moves it *into the
#: grammar*, where invalid combinations become unrepresentable rather than
#: merely rejected. This is the one place where "fix the schema, not the prompt"
#: actually works, because the constraint is structural.
Transform = Annotated[
    WindowTransform | PeriodTransform | RatioTransform,
    Field(discriminator="op"),
]


class Condition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    lhs: str = Field(..., min_length=2)
    op: COMPARATORS
    rhs: int | str = Field(
        ...,
        description=(
            "integer, decimal literal as a string (e.g. \"1.5\"), "
            "or a feature/transform id"
        ),
    )

    @field_validator("rhs", mode="after")
    @classmethod
    def _canonicalise_rhs(cls, value: int | str) -> int | str:
        """Make a threshold hashable and canonical.

        Thresholds cannot be JSON floats: JCS cannot represent them reproducibly
        and ``canon._walk`` refuses them (see ``docs/impl_log.md``, finding F2).
        They arrive as decimal *strings* and are normalised here so that
        ``"1.50"``, ``"1.5"`` and ``"15e-1"`` all hash identically. A string that
        matches neither the id pattern nor a decimal literal is rejected.
        """
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if not isinstance(value, str):
            raise ValueError(f"rhs must be int or str, got {type(value).__name__}")
        if ID_PATTERN.match(value):
            return value
        try:
            number = Decimal(value)
        except InvalidOperation as exc:  # noqa: F841
            raise ValueError(
                f"rhs {value!r} is neither an id (f1/t1) nor a decimal literal"
            ) from None
        if not number.is_finite():
            raise ValueError(f"rhs {value!r} is not finite")
        if number == 0:
            return "0"
        return format(number.normalize(), "f")


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    direction: Direction


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    type: Literal["threshold"] = "threshold"
    conditions: list[Condition] = Field(..., min_length=1, max_length=MAX_CONDITIONS)
    combine: Literal["all", "any"] = "all"
    action: Action


class SignalPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["signal-plan/1.1"] = SCHEMA_VERSION
    plan_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    created_at_block: BlockRef
    asset: str = Field(..., min_length=1, max_length=16)
    horizon_blocks: int = Field(..., gt=0, le=2_000_000)
    features: list[Feature] = Field(..., min_length=1, max_length=MAX_FEATURES)
    transforms: list[Transform] = Field(default_factory=list, max_length=MAX_TRANSFORMS)
    rule: Rule
    reasoning_text: str = Field(default="", description="excluded from every hash")

    # ------------------------------------------------------------- structural

    @model_validator(mode="after")
    def _check_dag(self) -> SignalPlan:
        seen: set[str] = set()
        for feature in self.features:
            if feature.id in seen:
                raise ValueError(f"duplicate id {feature.id}")
            seen.add(feature.id)

        for transform in self.transforms:
            if transform.id in seen:
                raise ValueError(f"duplicate id {transform.id}")
            refs = (
                (transform.numerator, transform.denominator)
                if isinstance(transform, RatioTransform)
                else (transform.input,)
            )
            for ref in refs:
                if ref not in seen:
                    raise ValueError(
                        f"transform {transform.id} references {ref!r}, "
                        f"which is not defined earlier (forward reference or typo)"
                    )
            seen.add(transform.id)

        for index, condition in enumerate(self.rule.conditions):
            if condition.lhs not in seen:
                raise ValueError(f"condition[{index}].lhs {condition.lhs!r} is not a defined id")
            if isinstance(condition.rhs, str) and ID_PATTERN.match(condition.rhs):
                if condition.rhs not in seen:
                    raise ValueError(
                        f"condition[{index}].rhs {condition.rhs!r} is not a defined id"
                    )
            elif isinstance(condition.rhs, str) and not DECIMAL_PATTERN.match(condition.rhs):
                raise ValueError(f"condition[{index}].rhs {condition.rhs!r} is not a decimal")
        return self

    # ---------------------------------------------------------------- hashing

    def hashed_payload(self) -> dict[str, Any]:
        """Load-bearing content of the plan.

        Excluded: ``plan_id`` (random uuid — would make identical decisions hash
        differently) and ``reasoning_text`` (prose; plan.md §C.4).
        Included: ``created_at_block`` — the PIT binding *must* be inside the
        hash, otherwise a committer could rewrite the block reference without
        breaking ``plan_hash``.
        """
        return {
            "schema_version": self.schema_version,
            "created_at_block": self.created_at_block.model_dump(mode="json"),
            "asset": self.asset,
            "horizon_blocks": self.horizon_blocks,
            "features": [f.model_dump(mode="json") for f in self.features],
            "transforms": [t.model_dump(mode="json") for t in self.transforms],
            "rule": self.rule.model_dump(mode="json"),
        }

    def plan_hash(self) -> str:
        return sha256_payload(self.hashed_payload())

    def content_hash(self) -> str:
        """Decision-content digest: identical strategies collapse to one value.

        Used for trial-count deflation (DSR). ``created_at_block`` included, so
        this is *not* strategy-invariant either — but it excludes ``plan_id``
        and ``reasoning_text``. If the analysis needs a block-invariant key,
        drop ``created_at_block`` here and bump the schema version.
        """
        payload = self.hashed_payload()
        payload.pop("created_at_block")
        return sha256_payload(payload)

    def complexity(self) -> dict[str, int]:
        return {
            "features": len(self.features),
            "transforms": len(self.transforms),
            "conditions": len(self.rule.conditions),
            "budget": MAX_FEATURES + MAX_TRANSFORMS + MAX_CONDITIONS,
        }
