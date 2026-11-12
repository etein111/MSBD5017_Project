"""The prompt: everything the model is allowed to see, and nothing else.

Composition rules, each with a reason:

* **Numbers only from the metrics table** — the table was built under the PIT
  guard and ends exactly at the cutoff, so the prompt cannot contain anything
  the agent was not allowed to know.
* **No floats in the rendered text** — every value is a fixed-point integer
  converted back at its declared scale; a ``1e-05`` in the prompt is a hint that
  something bypassed the table.
* **The catalogue is rendered from the same objects that build the plan**, so a
  prompt can never describe a template the code cannot construct.
* **Deterministic ordering** — dict/set iteration is not stable enough for
  reproducible prompt hashes.

The model is asked for a template id, a direction and one threshold. It is not
asked to compute anything: all arithmetic is in the table and the executor.
"""

from __future__ import annotations

from agent.metrics import METRIC_SPECS, from_fixed
from agent.metrics.table import MetricsTable

from .templates import TEMPLATES

#: Bumped 1.0 -> 1.1 for the regime-v2 prompt (A6 ablation, impl_log §5.7):
#: the model first names the regime, then picks the matching template, and theta
#: is pinned inside each template's allowed range even in a quiet market.
PROMPT_VERSION = "planner-prompt/1.1"

SYSTEM = (
    "You are a quantitative research agent trading a single crypto asset on a "
    "decentralised exchange. You do not compute numbers; you choose one strategy "
    "template, one direction and one threshold. All figures come from a "
    "point-in-time table that ends at the cutoff block; you cannot see anything "
    "after it. First diagnose the regime, then choose the template whose trigger "
    "matches it. The threshold must stay inside the template's listed allowed "
    "range, even when the signal is weak. Answer with JSON only."
)


def render_metrics(table: MetricsTable) -> str:
    lines = [
        f"asset: {table.asset}",
        f"cutoff_block: {table.as_of_block}",
        f"sample_interval_blocks: {table.interval}",
        "",
        "metric | window_blocks | value",
    ]
    for column in table.columns():
        if not column.window_blocks and METRIC_SPECS[column.metric].windowed:
            continue
        value = table.value(column.metric, column.window_blocks)
        lines.append(
            f"{column.metric} | {column.window_blocks} | {_fmt(value, column.scale)} {column.unit}"
        )
    return "\n".join(lines)


def render_catalogue() -> str:
    blocks = []
    for spec in TEMPLATES:
        buy = "; ".join(f"{c.lhs} {c.op} {c.rhs}" for c in spec.conditions)
        blocks.append(
            "\n".join(
                [
                    f"- {spec.id}: {spec.title}",
                    f"  {spec.description}",
                    f"  buy_when: {buy}",
                    f"  theta: {spec.theta_unit}, allowed [{spec.theta_min}, {spec.theta_max}], "
                    f"default {spec.theta_default}",
                ]
            )
        )
    return "\n".join(blocks)


def build_messages(table: MetricsTable) -> list[dict[str, str]]:
    user = "\n".join(
        [
            "Metrics at the cutoff:",
            "",
            render_metrics(table),
            "",
            "Templates:",
            "",
            render_catalogue(),
            "",
            "SELL uses the mirrored condition of the template; provide theta for the "
            "BUY side and it will be negated for SELL.",
            "",
            "In reasoning_text, first name the current regime in one phrase "
            "(bullish / bearish / quiet), then say why the chosen template fits it.",
            "",
            "A quiet or sideways market does not force a tiny threshold: choose a "
            "theta inside the template's allowed range. If nothing is clearly "
            "bullish or bearish, a conservative valid theta that keeps the trigger "
            "dormant is fine.",
            "",
            'Respond with JSON: {"template_id": ..., "direction": "BUY"|"SELL", '
            '"theta": "<decimal>", "reasoning_text": "<one or two sentences>"}',
        ]
    )
    return [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
    ]


def _fmt(value: int, scale: int) -> str:
    human = from_fixed(value, scale)
    decimals = min(scale, 6)
    return f"{human:.{decimals}f}"


__all__ = ["PROMPT_VERSION", "SYSTEM", "build_messages", "render_catalogue", "render_metrics"]
