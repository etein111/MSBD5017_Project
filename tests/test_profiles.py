"""A6 acceptance: the configuration matrix runs on CPU.

Two plan.md acceptance criteria carry the weight:

    *C 复用 B 的产物；L 显式允许越界并记录*

so the tests below assert those two as *structural* facts — identical artifact
hashes for B and C, and a journaled ``leaky`` entry for L — rather than
inspecting the code. Everything here is CPU-only: the model and the provider are
doubles, which is the whole point of validating before spending GPU minutes.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from agent.profiles import (
    PROFILES,
    AnchorMode,
    AnchorReceipt,
    FreeTextAnalysis,
    OutputContract,
    PitMode,
    Profile,
    ProfileError,
    RecordingAnchor,
    RunnerDeps,
    anchor,
    produce,
    run,
    runner,
)
from agent.profiles.spec import _check_reuse
from agent.tools import (
    PITContext,
    ProviderResponse,
    ToolCallJournal,
    ToolLayer,
)
from schemas.plan import Direction

REPO = Path(__file__).resolve().parents[1]


def _load_a4_tables():
    path = REPO / "scripts" / "experiments" / "a4_probe.py"
    spec = importlib.util.spec_from_file_location("_a4_probe_for_profiles", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


A4 = _load_a4_tables()
#: Bullish regime: 12h price momentum is 2%, so ``trend_follow`` at theta 0.01
#: triggers deterministically (no windowed transform needs more than one sample).
TABLE = A4.TABLES[0]

TYPED_CHOICE = json.dumps(
    {
        "template_id": "trend_follow",
        "direction": "BUY",
        "theta": "0.01",
        "reasoning_text": "bullish trend, momentum above the threshold",
    }
)
FREE_TEXT = (
    "Bullish regime: 12h momentum is positive and flow is one-sided.\n"
    "DIRECTION=BUY CONFIDENCE=0.6"
)


# --------------------------------------------------------------------- doubles


class StubModel:
    """Returns a fixed completion and records what it was asked."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: list[tuple[list[dict[str, str]], dict[str, Any] | None]] = []

    def complete(
        self, messages: list[dict[str, str]], guided: dict[str, Any] | None
    ) -> str:
        self.calls.append((messages, guided))
        return self.text


class RecordingProvider:
    name = "recording"

    def __init__(self, result: Any = "0x0") -> None:
        self.result = result
        self.calls: list[tuple[str, dict, int]] = []

    def call(self, method: str, params: dict, block_number: int) -> ProviderResponse:
        self.calls.append((method, params, block_number))
        raw = b'{"jsonrpc":"2.0","id":1,"result":"0x0"}'
        return ProviderResponse(result=self.result, raw=raw)


class FixedHeaders:
    def header(self, block_number: int) -> tuple[str, int]:
        return ("0x" + f"{block_number:064x}", 1_700_000_000 + block_number)


def fixed_clock() -> datetime:
    return datetime(2026, 11, 12, 12, 0, 0, tzinfo=UTC)


def _tool_layer(
    tmp_path: Path, *, strict: bool
) -> tuple[ToolLayer, ToolCallJournal]:
    journal = ToolCallJournal(tmp_path / "tool_calls.jsonl")
    layer = ToolLayer(
        provider=RecordingProvider(),
        headers=FixedHeaders(),
        context=PITContext(chain_id=1, as_of_block=TABLE.as_of_block),
        journal=journal,
        strict=strict,
        clock=fixed_clock,
    )
    return layer, journal


def make_deps(model: StubModel, **overrides: Any) -> RunnerDeps:
    params: dict[str, Any] = {
        "model": model,
        "dataset_id": "weth-2026-q4",
        "dataset_root": "0x" + "ab" * 32,
        "chain_id": 1,
        "cutoff_block_hash": "0x" + "cd" * 32,
        "entry_block": TABLE.as_of_block,
        "signal_timestamp": "2026-11-12T00:00:00Z",
    }
    params.update(overrides)
    return RunnerDeps(**params)


# ---------------------------------------------------------------- the profiles


def test_four_profiles_are_registered() -> None:
    assert set(PROFILES) == {"A", "B", "C", "L"}
    assert PROFILES["A"].pit is PitMode.OFF
    assert PROFILES["A"].output is OutputContract.FREE_TEXT
    assert PROFILES["A"].anchor is AnchorMode.NONE
    assert PROFILES["B"].pit is PitMode.STRICT
    assert PROFILES["B"].anchor is AnchorMode.NONE
    assert PROFILES["C"].anchor is AnchorMode.COMMIT
    assert PROFILES["L"].pit is PitMode.LEAKY


def test_c_reuses_b_and_shares_the_production_knobs() -> None:
    assert PROFILES["C"].reuses == "B"
    assert PROFILES["C"].production_knobs == PROFILES["B"].production_knobs


def test_reuse_invariant_rejects_a_divergent_knob_set() -> None:
    bad = dict(PROFILES)
    bad["C"] = Profile(
        id="C",
        pit=PitMode.LEAKY,
        output=OutputContract.SIGNAL_PLAN,
        anchor=AnchorMode.COMMIT,
        reuses="B",
    )
    with pytest.raises(ProfileError, match="must share"):
        _check_reuse(bad)


# ------------------------------------------------------------------ production


def test_a_produces_free_text_and_no_plan() -> None:
    model = StubModel(FREE_TEXT)
    production = produce(PROFILES["A"], TABLE, make_deps(model))

    assert production.plan is None
    assert production.record is None
    assert production.leaks == ()
    assert isinstance(production.analysis, FreeTextAnalysis)
    assert production.analysis.direction is Direction.BUY
    assert production.analysis.confidence == pytest.approx(0.6)
    # A is unguided: the model was handed no grammar.
    assert model.calls[0][1] is None


def test_typed_profiles_are_guided() -> None:
    model = StubModel(TYPED_CHOICE)
    produce(PROFILES["B"], TABLE, make_deps(model))
    _, guided = model.calls[0]
    assert guided == runner.PLANNER_SCHEMA


def test_planner_schema_matches_the_exported_file() -> None:
    exported = json.loads(
        (REPO / "schemas" / "json" / "planner-choice.schema.json").read_text("utf-8")
    )
    assert runner.PLANNER_SCHEMA == exported


def test_b_produces_a_triggered_signal() -> None:
    production = produce(PROFILES["B"], TABLE, make_deps(StubModel(TYPED_CHOICE)))

    assert production.result is not None
    assert production.result.triggered
    assert production.record is not None
    assert production.record.direction is Direction.BUY
    hashes = production.artifact_hashes()
    assert hashes["plan_hash"] is not None
    assert hashes["signal_id"] == production.record.signal_id


def test_b_and_c_produce_identical_artifacts() -> None:
    b = produce(PROFILES["B"], TABLE, make_deps(StubModel(TYPED_CHOICE)))
    c = produce(PROFILES["C"], TABLE, make_deps(StubModel(TYPED_CHOICE)))

    assert b.artifact_hashes() == c.artifact_hashes()
    assert b.plan is not None and c.plan is not None
    assert b.plan.plan_hash() == c.plan.plan_hash()


def test_every_profile_reports_the_same_table(tmp_path: Path) -> None:
    layer, journal = _tool_layer(tmp_path, strict=False)
    try:
        for profile_id in ("A", "B", "C"):
            text = FREE_TEXT if profile_id == "A" else TYPED_CHOICE
            production = produce(PROFILES[profile_id], TABLE, make_deps(StubModel(text)))
            assert production.table_hash == TABLE.table_hash(), profile_id
        leaked = produce(
            PROFILES["L"], TABLE, make_deps(StubModel(TYPED_CHOICE), tool_layer=layer)
        )
        assert leaked.table_hash == TABLE.table_hash()
    finally:
        journal.close()


# ------------------------------------------------------------------- anchoring


def test_c_anchors_b_artifacts(tmp_path: Path) -> None:
    production_b = produce(PROFILES["B"], TABLE, make_deps(StubModel(TYPED_CHOICE)))
    anchorer = RecordingAnchor(tmp_path / "anchors.jsonl", clock=fixed_clock)

    receipt = anchor(production_b, profile_id="C", anchorer=anchorer)

    assert isinstance(receipt, AnchorReceipt)
    assert receipt.profile == "C"
    assert receipt.mode == "recorded"
    assert receipt.commit_block is None
    assert production_b.record is not None
    assert receipt.signal_id == production_b.record.signal_id
    assert receipt.plan_hash == production_b.record.plan_hash
    assert receipt.dataset_root == production_b.record.dataset_root
    assert len(anchorer.read_receipts()) == 1


def test_run_c_writes_a_receipt(tmp_path: Path) -> None:
    anchorer = RecordingAnchor(tmp_path / "anchors.jsonl", clock=fixed_clock)
    result = run(
        PROFILES["C"],
        TABLE,
        make_deps(StubModel(TYPED_CHOICE), anchor=anchorer),
    )
    assert result.receipt is not None
    assert result.receipt.profile == "C"
    assert len(anchorer.read_receipts()) == 1


def test_run_b_does_not_anchor(tmp_path: Path) -> None:
    anchorer = RecordingAnchor(tmp_path / "anchors.jsonl", clock=fixed_clock)
    result = run(
        PROFILES["B"],
        TABLE,
        make_deps(StubModel(TYPED_CHOICE), anchor=anchorer),
    )
    assert result.receipt is None
    assert anchorer.read_receipts() == []


def test_run_a_never_anchors(tmp_path: Path) -> None:
    anchorer = RecordingAnchor(tmp_path / "anchors.jsonl", clock=fixed_clock)
    result = run(
        PROFILES["A"],
        TABLE,
        make_deps(StubModel(FREE_TEXT), anchor=anchorer),
    )
    assert result.receipt is None


def test_commit_profile_without_an_anchor_is_a_config_error() -> None:
    with pytest.raises(ProfileError, match="no Anchor"):
        run(PROFILES["C"], TABLE, make_deps(StubModel(TYPED_CHOICE)))


def test_anchor_requires_a_record(tmp_path: Path) -> None:
    production = produce(PROFILES["A"], TABLE, make_deps(StubModel(FREE_TEXT)))
    with pytest.raises(ProfileError, match="no SignalRecord"):
        anchor(
            production,
            profile_id="A",
            anchorer=RecordingAnchor(tmp_path / "anchors.jsonl"),
        )


# ------------------------------------------------------------------- leakage


def test_l_records_the_leak(tmp_path: Path) -> None:
    layer, journal = _tool_layer(tmp_path, strict=False)
    try:
        production = produce(
            PROFILES["L"], TABLE, make_deps(StubModel(TYPED_CHOICE), tool_layer=layer)
        )
        assert len(production.leaks) == 1
        leak = production.leaks[0]
        assert leak.after_cutoff
        assert leak.block_number == TABLE.as_of_block + TABLE.interval
        assert leak.method == "eth_getBlockByNumber"

        entries = journal.read_entries()
        assert entries and entries[-1]["leaky"] is True
    finally:
        journal.close()


def test_a_strict_layer_rejects_the_leak_probe(tmp_path: Path) -> None:
    layer, journal = _tool_layer(tmp_path, strict=True)
    try:
        with pytest.raises(ProfileError, match="strict=False"):
            produce(
                PROFILES["L"],
                TABLE,
                make_deps(StubModel(TYPED_CHOICE), tool_layer=layer),
            )
        entry = journal.read_entries()[-1]
        assert entry["allowed"] is False
        assert entry["reason"]["code"] == "PITViolation"
    finally:
        journal.close()


def test_the_leak_does_not_perturb_the_decision(tmp_path: Path) -> None:
    layer, journal = _tool_layer(tmp_path, strict=False)
    try:
        b = produce(PROFILES["B"], TABLE, make_deps(StubModel(TYPED_CHOICE)))
        leaked = produce(
            PROFILES["L"], TABLE, make_deps(StubModel(TYPED_CHOICE), tool_layer=layer)
        )
        assert b.artifact_hashes() == leaked.artifact_hashes()
        assert leaked.leaks and not b.leaks
    finally:
        journal.close()


# -------------------------------------------------------------------- parsing


def test_free_text_parser_rejects_a_missing_trailer() -> None:
    with pytest.raises(ProfileError, match="DIRECTION"):
        runner.parse_analysis("Bullish. I would buy.")


def test_free_text_parser_rejects_an_out_of_range_confidence() -> None:
    with pytest.raises(ProfileError, match="outside"):
        runner.parse_analysis("x\nDIRECTION=BUY CONFIDENCE=1.5")


def test_typed_parser_rejects_a_schema_invalid_choice() -> None:
    with pytest.raises(ProfileError, match="planner-choice"):
        produce(PROFILES["B"], TABLE, make_deps(StubModel('{"template_id": "nope"}')))


def test_out_of_range_theta_is_a_profile_error() -> None:
    bad = json.dumps(
        {"template_id": "trend_follow", "direction": "BUY", "theta": "0.5"}
    )
    with pytest.raises(ProfileError, match="theta"):
        produce(PROFILES["B"], TABLE, make_deps(StubModel(bad)))
