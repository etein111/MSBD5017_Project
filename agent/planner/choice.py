"""What the model is allowed to emit: a template choice, not a plan.

``SignalPlan`` stays the canonical artifact — but it is **constructed
deterministically** from ``PlanChoice`` plus the cutoff block. That split buys
three things:

* the guided grammar is tiny (one enum, one enum, one decimal string), so the
  structural failure rate A0 measured on the full DSL cannot reappear;
* two runs that make the same choice produce the same ``plan_hash``;
* the model cannot invent a metric, an operator or a window that the metrics
  table does not have — every one of those is fixed by the template.

``theta`` is a *string* on purpose (F2): a JSON float would be refused by the
hasher, and a decimal literal would let the grammar emit ``1.5000000000000001``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .templates import TEMPLATE_IDS

SCHEMA_VERSION = "planner-choice/1.0"

TemplateId = Literal[*TEMPLATE_IDS]  # type: ignore[misc]


class PlanChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["planner-choice/1.0"] = SCHEMA_VERSION
    template_id: TemplateId
    direction: Literal["BUY", "SELL"]
    # Digits are bounded in the grammar itself. An open-ended [0-9]+ let Qwen
    # expand 0.02 into its exact binary expansion and repeat a digit run until
    # max_tokens cut the JSON (job 765534); bounding the fractional digits makes
    # that path unrepresentable rather than merely unlikely.
    theta: str = Field(
        ...,
        pattern=r"^-?[0-9]{1,4}(\.[0-9]{1,9})?$",
        description=(
            "threshold in the template's unit, at most 9 fractional digits; "
            "checked against its range after generation"
        ),
    )
    reasoning_text: str = Field(default="", max_length=800)


def export(outdir: Path) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / "planner-choice.schema.json"
    schema = PlanChoice.model_json_schema(mode="serialization")
    path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


__all__ = ["SCHEMA_VERSION", "PlanChoice", "TemplateId", "export"]
