"""A4 — the planner (Track A).

The model picks a template, a direction and a threshold; ``build_plan`` turns
that into the canonical ``SignalPlan``. The plan schema is unchanged; only the
planner's own output schema (``planner-choice/1.0``) is new.
"""

from .build import build_plan
from .choice import SCHEMA_VERSION, PlanChoice, TemplateId, export
from .prompt import SYSTEM, build_messages, render_catalogue, render_metrics
from .templates import (
    TEMPLATE_IDS,
    TEMPLATES,
    TEMPLATES_VERSION,
    Template,
    catalogue_hash,
    parse_theta,
    template,
)

__all__ = [
    "SCHEMA_VERSION",
    "SYSTEM",
    "TEMPLATES",
    "TEMPLATES_VERSION",
    "TEMPLATE_IDS",
    "PlanChoice",
    "Template",
    "TemplateId",
    "build_messages",
    "build_plan",
    "catalogue_hash",
    "export",
    "parse_theta",
    "render_catalogue",
    "render_metrics",
    "template",
]
