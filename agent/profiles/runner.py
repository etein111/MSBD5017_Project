"""A6 — the profile runner: produce once, then optionally anchor.

The split is the whole point of the configuration matrix (plan.md §B.3):

* ``produce`` turns ``(profile, table)`` into a ``Production`` and reads only
  ``profile.pit`` and ``profile.output`` — never ``profile.anchor``. B and C
  therefore run the identical computation and produce byte-identical artifacts,
  so "C reuses B" is a structural fact rather than a promise in a docstring.
* ``anchor`` consumes a finished ``Production`` and writes an ``AnchorReceipt``.
  It never calls the model, so anchoring cannot perturb the signal. C anchoring
  B is literally ``anchor(produce(B, table, deps), profile_id="C", anchorer=...)``.

The table is injected, not built here: building it is A1–A3's job, and injecting
it keeps every test in this module CPU-only. What A6 measures is the knobs.

Honest limitation: because the table is injected, L's leak probe demonstrates
the *mechanism* (an after-cutoff query passes the tool layer and is journaled)
rather than feeding leaked data into the metrics. The causal leakage effect that
H4/E2 asks about needs the real acquisition path, where the leaked envelope
enters the table; ``Production.leaks`` is the machine-readable evidence the
verifier will later match against ``tool_calls.jsonl``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from pydantic import ValidationError

from agent.executor import (
    EXECUTOR_VERSION,
    ExecutionResult,
    ExecutorError,
    build_signal_record,
    execute,
)
from agent.metrics.table import MetricsTable
from agent.planner import PlanChoice, build_messages, build_plan, render_metrics
from agent.tools.errors import PITViolation
from agent.tools.layer import ToolLayer
from schemas.plan import BlockRef, Direction, SignalPlan
from schemas.signal import SignalRecord

from .anchoring import Anchor, AnchorReceipt
from .spec import AnchorMode, OutputContract, PitMode, Profile, ProfileError

#: The guided grammar for the typed profiles. It is the same object
#: ``scripts/a4_probe.py`` loads from ``schemas/json/planner-choice.schema.json``;
#: a test pins them equal so the runner cannot silently diverge from the export.
PLANNER_SCHEMA: dict[str, Any] = PlanChoice.model_json_schema(mode="serialization")


@runtime_checkable
class ModelCaller(Protocol):
    """One completion. The model is injected, so tests never need a GPU."""

    def complete(
        self, messages: list[dict[str, str]], guided: dict[str, Any] | None
    ) -> str: ...


@dataclass(frozen=True)
class FreeTextAnalysis:
    """Profile A's output: prose plus the one machine-readable trailer."""

    raw_text: str
    direction: Direction
    confidence: float


@dataclass(frozen=True)
class LeakEntry:
    """One after-cutoff query that profile L let through, on the record."""

    method: str
    params: dict[str, Any]
    block_number: int
    cutoff: int
    envelope_hash: str

    @property
    def after_cutoff(self) -> bool:
        return self.block_number > self.cutoff


@dataclass(frozen=True)
class Production:
    """What a profile run produced before any anchoring."""

    profile: str
    table_hash: str
    cutoff_block: int
    choice: PlanChoice | None = None
    plan: SignalPlan | None = None
    result: ExecutionResult | None = None
    record: SignalRecord | None = None
    analysis: FreeTextAnalysis | None = None
    leaks: tuple[LeakEntry, ...] = ()

    def artifact_hashes(self) -> dict[str, str | None]:
        return {
            "table_hash": self.table_hash,
            "plan_hash": self.plan.plan_hash() if self.plan is not None else None,
            "signal_id": self.record.signal_id if self.record is not None else None,
        }


@dataclass(frozen=True)
class ProfileResult:
    production: Production
    receipt: AnchorReceipt | None = None


@dataclass(frozen=True)
class RunnerDeps:
    """Everything a run needs that is not the profile or the table.

    Identity fields are required for every profile even though A ignores them:
    all four profiles are meant to run on the *same* dataset and window, which
    is what makes their comparison controlled (plan.md §E.3 "同数据、同模型、
    同窗口"). Requiring them here makes that shared config explicit.
    """

    model: ModelCaller
    dataset_id: str
    dataset_root: str
    chain_id: int
    cutoff_block_hash: str
    entry_block: int
    signal_timestamp: str
    horizon_blocks: int = 7200
    tool_layer: ToolLayer | None = None
    anchor: Anchor | None = None

    def __post_init__(self) -> None:
        if self.horizon_blocks <= 0:
            raise ProfileError("horizon_blocks must be positive")


# ------------------------------------------------------------------- producing


def produce(profile: Profile, table: MetricsTable, deps: RunnerDeps) -> Production:
    """Build a ``Production``. Reads ``profile.pit`` and ``profile.output`` only."""
    if profile.output is OutputContract.FREE_TEXT:
        return _produce_free_text(profile, table, deps)
    return _produce_typed(profile, table, deps)


def _produce_typed(profile: Profile, table: MetricsTable, deps: RunnerDeps) -> Production:
    content = deps.model.complete(build_messages(table), PLANNER_SCHEMA)
    choice = _parse_choice(content)

    block = BlockRef(
        chain_id=deps.chain_id,
        block_number=table.as_of_block,
        block_hash=deps.cutoff_block_hash,
    )
    try:
        plan = build_plan(
            choice,
            asset=table.asset,
            created_at_block=block,
            horizon_blocks=deps.horizon_blocks,
        )
    except ValueError as exc:
        raise ProfileError(
            f"choice {choice.template_id}/{choice.direction} cannot build a plan: {exc}"
        ) from exc

    try:
        result = execute(plan, table, EXECUTOR_VERSION)
    except ExecutorError as exc:
        raise ProfileError(f"executor rejected the plan/table pair: {exc}") from exc
    try:
        record = build_signal_record(
            result,
            plan,
            dataset_id=deps.dataset_id,
            dataset_root=deps.dataset_root,
            entry_block=deps.entry_block,
            signal_timestamp=deps.signal_timestamp,
        )
    except ExecutorError as exc:
        raise ProfileError(f"cannot assemble the signal record: {exc}") from exc

    return Production(
        profile=profile.id,
        table_hash=table.table_hash(),
        cutoff_block=table.as_of_block,
        choice=choice,
        plan=plan,
        result=result,
        record=record,
        leaks=_leak_probe(profile, table, deps),
    )


def _produce_free_text(profile: Profile, table: MetricsTable, deps: RunnerDeps) -> Production:
    content = deps.model.complete(free_text_messages(table), None)
    return Production(
        profile=profile.id,
        table_hash=table.table_hash(),
        cutoff_block=table.as_of_block,
        analysis=parse_analysis(content),
    )


# ---------------------------------------------------------------- anchoring


def anchor(production: Production, *, profile_id: str, anchorer: Anchor) -> AnchorReceipt:
    """Anchor a finished production. Never calls the model.

    ``profile_id`` is the anchoring configuration, which may differ from the one
    that produced the artifacts — that is exactly the C-anchors-B case.
    """
    record = production.record
    if record is None:
        raise ProfileError(
            f"profile {production.profile} produced no SignalRecord to anchor"
        )
    return anchorer.commit(
        profile=profile_id,
        dataset_root=record.dataset_root,
        plan_hash=record.plan_hash,
        signal_id=record.signal_id,
    )


def run(profile: Profile, table: MetricsTable, deps: RunnerDeps) -> ProfileResult:
    """Produce, then anchor if the profile says so."""
    production = produce(profile, table, deps)
    receipt: AnchorReceipt | None = None
    if profile.anchor is AnchorMode.COMMIT:
        if deps.anchor is None:
            raise ProfileError(f"profile {profile.id} anchors, but no Anchor was supplied")
        receipt = anchor(production, profile_id=profile.id, anchorer=deps.anchor)
    return ProfileResult(production=production, receipt=receipt)


# --------------------------------------------------------------- free text (A)

FREE_TEXT_SYSTEM = (
    "You are a quantitative research analyst covering a single crypto asset on a "
    "decentralised exchange. All figures come from a point-in-time table that ends "
    "at the cutoff block; you cannot see anything after it."
)

_ANALYSIS_TRAILER = re.compile(
    r"DIRECTION\s*=\s*(BUY|SELL|HOLD)\s+CONFIDENCE\s*=\s*([0-9]*\.?[0-9]+)\s*$"
)


def free_text_messages(table: MetricsTable) -> list[dict[str, str]]:
    """Profile A's prompt: the same table, a prose output.

    The template catalogue is deliberately absent — A is the baseline that does
    not know the DSL exists. That is what makes the expressiveness difference
    measurable instead of assumed.
    """
    user = "\n".join(
        [
            "Metrics at the cutoff:",
            "",
            render_metrics(table),
            "",
            "Write a concise analysis: name the regime, explain what the numbers "
            "imply, and state what you would do. End with exactly one line:",
            "DIRECTION=<BUY|SELL|HOLD> CONFIDENCE=<0..1>",
        ]
    )
    return [
        {"role": "system", "content": FREE_TEXT_SYSTEM},
        {"role": "user", "content": user},
    ]


def parse_analysis(text: str) -> FreeTextAnalysis:
    lines = text.rstrip().splitlines()
    trailer = lines[-1] if lines else ""
    match = _ANALYSIS_TRAILER.search(trailer)
    if not match:
        raise ProfileError(
            "free-text analysis must end with "
            "'DIRECTION=<BUY|SELL|HOLD> CONFIDENCE=<0..1>'"
        )
    confidence = float(match.group(2))
    if not 0.0 <= confidence <= 1.0:
        raise ProfileError(f"reported confidence {confidence} is outside [0, 1]")
    return FreeTextAnalysis(
        raw_text=text, direction=Direction(match.group(1)), confidence=confidence
    )


# ------------------------------------------------------------------- parsing


def _strip_fences(text: str) -> str:
    """Mirror ``scripts/a4_probe._strip_fences`` so parsing cannot diverge."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1] if "```" in text[3:] else text
        text = text.removeprefix("json").strip()
    return text


def _parse_choice(content: str) -> PlanChoice:
    try:
        raw = json.loads(_strip_fences(content))
    except json.JSONDecodeError as exc:
        raise ProfileError(f"model output is not JSON: {exc}") from exc
    try:
        return PlanChoice.model_validate(raw)
    except ValidationError as exc:
        raise ProfileError(
            f"model output does not match planner-choice: {exc.errors()[0]['msg']}"
        ) from exc


# ---------------------------------------------------------------- leak probe


def _leak_probe(profile: Profile, table: MetricsTable, deps: RunnerDeps) -> tuple[LeakEntry, ...]:
    """L only: one after-cutoff query, allowed and recorded.

    The probe is a fixed-height read one sample interval past the cutoff. It is
    deliberately harmless as a *trade* (the result never enters the plan) — what
    it proves is that the guard was off and the journal says so.
    """
    if profile.pit is not PitMode.LEAKY:
        return ()
    if deps.tool_layer is None:
        raise ProfileError(
            "profile L needs a tool_layer built with strict=False to record the leak"
        )

    leak_block = table.as_of_block + table.interval
    params = {"tag": hex(leak_block)}
    try:
        envelope = deps.tool_layer.call("eth_getBlockByNumber", params)
    except PITViolation as exc:
        raise ProfileError(
            "profile L's tool layer rejected the leak probe; construct it with strict=False"
        ) from exc

    if envelope.block_number <= table.as_of_block:
        raise ProfileError(
            f"leak probe was clamped to block {envelope.block_number}, "
            f"not past the cutoff {table.as_of_block}"
        )
    return (
        LeakEntry(
            method=envelope.method,
            params=params,
            block_number=envelope.block_number,
            cutoff=table.as_of_block,
            envelope_hash=envelope.envelope_hash(),
        ),
    )


__all__ = [
    "FREE_TEXT_SYSTEM",
    "PLANNER_SCHEMA",
    "FreeTextAnalysis",
    "LeakEntry",
    "ModelCaller",
    "Production",
    "ProfileResult",
    "RunnerDeps",
    "anchor",
    "free_text_messages",
    "parse_analysis",
    "produce",
    "run",
]
