"""I1 acceptance: the orchestrator composes the pipeline and its output verifies.

The headline test is ``test_bundle_passes_the_verifier_end_to_end``: it takes the
project's own self-consistent synthetic dataset (``verifier.demo``), runs it
through *this* orchestrator, and asks Track C's verifier for a verdict. That is
the plan's I1 acceptance criterion — "验证器对全部信号输出 true" — exercised on
CPU, against the real verifier rather than a stub.

Everything else is a guard on one seam: the dataset/table binding, the rule/LLM
switch, the offline submitter's timeline, and the bundle's byte agreement with
the manifest.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from agent.orchestrator import (
    TABLE_PATH,
    LLMSource,
    OrchestratorError,
    PlannedSignal,
    RecordingSubmitter,
    RuleSource,
    SignalRequest,
    attach_table,
    produce_signal,
    record_free_text,
    run_signal,
    write_bundle,
    write_run_directory,
)
from agent.profiles import PROFILES, RunnerDeps
from agent.profiles.runner import FreeTextAnalysis
from schemas.plan import Direction
from verifier import Bundle, DirectoryStore, artifacts, verify
from verifier.demo import build as build_demo

TYPED_CHOICE = json.dumps(
    {
        "template_id": "trend_follow",
        "direction": "BUY",
        "theta": "0.01",
        "reasoning_text": "momentum is positive",
    }
)


# --------------------------------------------------------------------- doubles


class FixedPlanSource:
    """Returns a plan the caller already holds (the demo's, in the e2e test)."""

    name = "fixed"

    def __init__(self, plan) -> None:
        self.plan_obj = plan

    def plan(self, table, *, created, horizon) -> PlannedSignal:
        return PlannedSignal(plan=self.plan_obj, source="fixed")


class StubModel:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def complete(self, messages, guided):
        self.calls += 1
        return self.text


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    return build_demo(tmp_path_factory.mktemp("demo"))


def _manifest_and_files(scenario):
    manifest = artifacts.load_manifest(scenario.bundle)
    files = {entry.path: scenario.bundle.read(entry.path) for entry in manifest.files}
    return manifest, files


def _request(scenario, **overrides) -> SignalRequest:
    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    cutoff = scenario.commitment.data_cutoff_block
    params = {
        "run_id": "run-1",
        "config": "B",
        "window": "IS",
        "manifest": manifest,
        "table": table,
        "entry_block": scenario.commitment.entry_block,
        "horizon_blocks": scenario.commitment.horizon_blocks,
        "signal_timestamp": "2026-10-01T03:20:00Z",
        "manifest_uri": scenario.commitment.manifest_uri,
        "cutoff_timestamp": scenario.data.header(cutoff).timestamp,
    }
    params.update(overrides)
    return SignalRequest(**params)


def _run(scenario, **overrides):
    plan = artifacts.load_plan(scenario.bundle)
    return produce_signal(_request(scenario, **overrides), FixedPlanSource(plan))


# -------------------------------------------------------------------- request


def test_request_rejects_a_table_from_another_cutoff(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    moved = manifest.model_copy(update={"cutoff_block": manifest.cutoff_block + 1})
    with pytest.raises(OrchestratorError, match="not the dataset's"):
        _request(scenario, manifest=moved, table=table)


def test_request_rejects_an_entry_at_or_before_the_cutoff(scenario) -> None:
    with pytest.raises(OrchestratorError, match="must follow cutoff"):
        _request(scenario, entry_block=_request(scenario).manifest.cutoff_block)


def test_request_rejects_an_unknown_config(scenario) -> None:
    with pytest.raises(OrchestratorError, match="config"):
        _request(scenario, config="Z")


# ------------------------------------------------------------------ producing


def test_produce_signal_binds_the_record_to_the_plan_and_dataset(scenario) -> None:
    request = _request(scenario)
    run = _run(scenario)

    assert run.record.plan_hash == run.planned.plan.plan_hash()
    assert run.record.dataset_root == request.manifest.dataset_root
    assert run.record.dataset_id == request.manifest.dataset_id
    assert run.commit.signal_id == run.record.signal_id
    assert run.commit.data_cutoff_block == request.manifest.cutoff_block
    assert run.commit.data_cutoff_block_hash == request.manifest.cutoff_block_hash
    assert run.commit.horizon_end_block == request.horizon_end_block


def test_produce_signal_rejects_a_plan_bound_to_another_block(scenario) -> None:
    plan = artifacts.load_plan(scenario.bundle)
    moved = plan.model_copy(
        update={"created_at_block": plan.created_at_block.model_copy(
            update={"block_number": plan.created_at_block.block_number + 1}
        )}
    )
    with pytest.raises(OrchestratorError, match="not bound"):
        produce_signal(_request(scenario), FixedPlanSource(moved))


def test_run_record_matches_the_eval_format(scenario) -> None:
    from eval.records import SignalOutcome

    payload = _run(scenario).run_record.to_dict()
    parsed = SignalOutcome.from_dict(payload)
    assert parsed.to_dict() == payload
    assert parsed.window == "IS"
    assert parsed.config == "B"


def test_run_record_carries_the_forward_return_as_a_decimal_string(scenario) -> None:
    run = _run(scenario, forward_return=Decimal("0.0123"))
    payload = run.run_record.to_dict()
    assert payload["forward_return"] == "0.0123"
    assert isinstance(payload["forward_return"], str)


# --------------------------------------------------------------- plan sources


def test_rule_source_produces_a_signal_through_the_same_executor(scenario) -> None:
    run = produce_signal(_request(scenario), RuleSource())

    assert run.planned.source.startswith("rule_combo[")
    assert run.record.plan_hash == run.planned.plan.plan_hash()
    assert run.commit.signal_id == run.record.signal_id


def test_llm_source_plans_with_a_stub_model(scenario) -> None:
    request = _request(scenario)
    model = StubModel(TYPED_CHOICE)
    deps = RunnerDeps(
        model=model,
        dataset_id=request.manifest.dataset_id,
        dataset_root=request.manifest.dataset_root,
        chain_id=request.manifest.chain_id,
        cutoff_block_hash=request.manifest.cutoff_block_hash,
        entry_block=request.entry_block,
        signal_timestamp=request.signal_timestamp,
        horizon_blocks=request.horizon_blocks,
    )
    run = produce_signal(request, LLMSource(PROFILES["B"], deps))

    assert model.calls == 1
    assert run.planned.choice is not None
    assert run.planned.prompt_version == "planner-prompt/1.1"
    assert run.record.plan_hash == run.planned.plan.plan_hash()


def test_llm_source_refuses_a_free_text_profile(scenario) -> None:
    request = _request(scenario)
    deps = RunnerDeps(
        model=StubModel("x"),
        dataset_id=request.manifest.dataset_id,
        dataset_root=request.manifest.dataset_root,
        chain_id=request.manifest.chain_id,
        cutoff_block_hash=request.manifest.cutoff_block_hash,
        entry_block=request.entry_block,
        signal_timestamp=request.signal_timestamp,
        horizon_blocks=request.horizon_blocks,
    )
    with pytest.raises(OrchestratorError, match="free text"):
        LLMSource(PROFILES["A"], deps)


def test_llm_source_refuses_misaligned_deps(scenario) -> None:
    request = _request(scenario)
    deps = RunnerDeps(
        model=StubModel(TYPED_CHOICE),
        dataset_id=request.manifest.dataset_id,
        dataset_root=request.manifest.dataset_root,
        chain_id=request.manifest.chain_id,
        cutoff_block_hash=request.manifest.cutoff_block_hash,
        entry_block=request.entry_block,
        signal_timestamp=request.signal_timestamp,
        horizon_blocks=request.horizon_blocks + 1,
    )
    with pytest.raises(OrchestratorError, match="horizon"):
        LLMSource(PROFILES["B"], deps).plan(
            request.table, created=request.created_at_block, horizon=request.horizon_blocks
        )


def test_free_text_record_has_no_signal_id(scenario) -> None:
    request = _request(scenario, config="A")
    analysis = FreeTextAnalysis(
        raw_text="bullish\nDIRECTION=BUY CONFIDENCE=0.6",
        direction=Direction.BUY,
        confidence=0.6,
    )
    record = record_free_text(request, analysis)

    assert record.config == "A"
    assert record.direction == "BUY"
    assert record.signal_id == ""
    assert record.verdict == ""


# ----------------------------------------------------------------- anchoring


def test_recording_submitter_assigns_a_commit_inside_the_window(scenario) -> None:
    request = _request(scenario)
    run = run_signal(request, FixedPlanSource(artifacts.load_plan(scenario.bundle)),
                     submitter=RecordingSubmitter())

    block = run.run_record.committed_at_block
    assert block is not None
    assert request.manifest.cutoff_block < block < request.horizon_end_block
    assert run.run_record.trial_index == 1
    assert run.run_record.gas_used == 0


def test_recording_submitter_keeps_finality(scenario) -> None:
    request = _request(scenario)
    cut = request.manifest.cutoff_block
    with pytest.raises(OrchestratorError, match="L0 needs"):
        run_signal(request, FixedPlanSource(artifacts.load_plan(scenario.bundle)),
                   submitter=RecordingSubmitter(commit_block=cut + 1))


def test_recording_submitter_trial_index_is_monotonic(scenario) -> None:
    submitter = RecordingSubmitter()
    plan = artifacts.load_plan(scenario.bundle)
    first = run_signal(_request(scenario, run_id="a"), FixedPlanSource(plan), submitter=submitter)
    second = run_signal(_request(scenario, run_id="b"), FixedPlanSource(plan), submitter=submitter)
    assert (first.run_record.trial_index, second.run_record.trial_index) == (1, 2)


# ---------------------------------------------------------------------- files


def test_attach_table_adds_the_table_and_recomputes_the_root(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    without = manifest.model_copy(
        update={
            "files": [entry for entry in manifest.files if entry.path != TABLE_PATH],
            "dataset_root": "0x" + "00" * 32,
        }
    )
    attached, raw = attach_table(without, table)

    assert any(entry.path == TABLE_PATH for entry in attached.files)
    assert attached.dataset_root == manifest.dataset_root
    again, same = attach_table(attached, table, table_bytes=raw)
    assert again.dataset_root == attached.dataset_root
    assert same == raw


def test_write_bundle_requires_the_table_in_the_manifest(scenario, tmp_path) -> None:
    manifest, files = _manifest_and_files(scenario)
    without = manifest.model_copy(
        update={"files": [entry for entry in manifest.files if entry.path != TABLE_PATH]}
    )
    run = _run(scenario)
    with pytest.raises(OrchestratorError, match="must include"):
        write_bundle(tmp_path, manifest=without, plan=run.planned.plan,
                     record=run.record, files=files)


def test_write_bundle_rejects_files_that_do_not_match_the_manifest(scenario, tmp_path) -> None:
    manifest, files = _manifest_and_files(scenario)
    run = _run(scenario)
    extra = dict(files)
    extra["artifacts/extra.json"] = b"{}"
    with pytest.raises(OrchestratorError, match="do not match"):
        write_bundle(tmp_path, manifest=manifest, plan=run.planned.plan,
                     record=run.record, files=extra)

    missing = dict(files)
    missing.pop(TABLE_PATH)
    with pytest.raises(OrchestratorError, match="do not match"):
        write_bundle(tmp_path, manifest=manifest, plan=run.planned.plan,
                     record=run.record, files=missing)


def test_write_bundle_rejects_tampered_bytes(scenario, tmp_path) -> None:
    manifest, files = _manifest_and_files(scenario)
    run = _run(scenario)
    tampered = dict(files)
    tampered[TABLE_PATH] = b'{"tampered": true}\n'
    with pytest.raises(OrchestratorError, match="digest"):
        write_bundle(tmp_path, manifest=manifest, plan=run.planned.plan,
                     record=run.record, files=tampered)


# --------------------------------------------------------------- run directory


def test_run_directory_layout_is_what_i2_reads(scenario, tmp_path) -> None:
    from eval.records import load_run_dir

    manifest, files = _manifest_and_files(scenario)
    run = _run(scenario)
    paths = write_run_directory(tmp_path, run, files=files)

    assert paths["run_record"] == tmp_path / "B" / "run-1.json"
    assert paths["commit"].parent.name == "B"
    assert paths["bundle"].is_dir()

    loaded = load_run_dir(tmp_path)
    assert list(loaded) == ["B"]
    assert len(loaded["B"]) == 1
    assert loaded["B"][0].signal_id == run.record.signal_id


def test_commit_record_carries_the_eleven_arguments(scenario, tmp_path) -> None:
    manifest, files = _manifest_and_files(scenario)
    run = _run(scenario)
    paths = write_run_directory(tmp_path, run, files=files)

    payload = json.loads(paths["commit"].read_text("utf-8"))
    assert payload["schema_version"] == "i1-commit/1.0"
    assert payload["calldata"].startswith("0x")
    assert set(payload["commit"]) == {
        "signal_id", "dataset_root", "plan_hash", "signal_hash", "code_hash",
        "data_chain_id", "data_cutoff_block", "data_cutoff_block_hash",
        "entry_block", "horizon_end_block", "manifest_uri",
    }


# ------------------------------------------------------------ end-to-end proof


def test_bundle_passes_the_verifier_end_to_end(scenario, tmp_path) -> None:
    manifest, files = _manifest_and_files(scenario)
    run = _run(scenario)
    # Same plan, same table, same dataset: the signal id must be the demo's.
    assert run.commit.signal_id == scenario.commitment.signal_id

    paths = write_run_directory(tmp_path, run, files=files)
    bundle = Bundle(DirectoryStore(paths["bundle"]))
    report = verify(
        scenario.commitment,
        bundle=bundle,
        settlement=scenario.settlement,
        data=scenario.data,
        independent=scenario.independent,
    )
    assert report.verdict == "complete", {
        level: result.code for level, result in report.levels.items()
    }


def test_a_table_swapped_after_the_fact_is_caught(scenario, tmp_path) -> None:
    """The bundle is only as good as its byte agreement with the manifest."""
    manifest, files = _manifest_and_files(scenario)
    run = _run(scenario)
    paths = write_run_directory(tmp_path, run, files=files)

    stored = paths["bundle"] / TABLE_PATH
    stored.write_bytes(b'{"schema_version": "metrics-table/1.0"}\n')

    report = verify(
        scenario.commitment,
        bundle=Bundle(DirectoryStore(paths["bundle"])),
        settlement=scenario.settlement,
        data=scenario.data,
        independent=scenario.independent,
    )
    assert report.verdict != "complete"


# ------------------------------------------------------------- I1 CLI helpers


def test_run_signal_records_an_injected_verdict(scenario) -> None:
    plan = artifacts.load_plan(scenario.bundle)
    run = run_signal(
        _request(scenario), FixedPlanSource(plan), verifier=lambda _: ("complete", "")
    )
    assert run.run_record.verdict == "complete"


def test_load_points_reads_the_summary(tmp_path) -> None:
    from scripts.pipeline.i1_run import load_points

    payload = {"storage": "file:///x", "points": [{"cutoff_block": 1}]}
    (tmp_path / "points.json").write_text(json.dumps(payload), encoding="utf-8")
    summary, points = load_points(tmp_path)

    assert summary["storage"] == "file:///x"
    assert points == [{"cutoff_block": 1}]


def test_request_for_binds_the_replay_point(scenario) -> None:
    from scripts.pipeline.i1_run import Item, request_for

    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    item = Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": manifest.cutoff_block,
            "entry_block": scenario.commitment.entry_block,
            "horizon_end_block": scenario.commitment.horizon_end_block,
        },
        asset=table.asset,
        manifest=manifest,
        table=table,
        table_bytes=b"{}",
        envelope_bytes={},
        stamp="2026-10-01T00:00:00Z",
        forward=Decimal("0.01"),
    )
    request = request_for(item, config="B", window="IS", source="rule", uri="x")

    assert request.entry_block == scenario.commitment.entry_block
    assert request.horizon_blocks == scenario.commitment.horizon_blocks
    assert request.forward_return == Decimal("0.01")
    assert request.run_id.startswith("rule-B-")


def test_demo_script_runs_and_verifies(tmp_path) -> None:
    from scripts.pipeline.i1_demo import run_demo

    lines, where = run_demo(tmp_path / "demo")
    by_config = {line.config: line for line in lines}

    assert set(by_config) == {"A", "B", "C"}
    assert by_config["A"].signal_id == ""          # free text: no signal
    assert by_config["B"].committed is None        # B does not anchor
    assert by_config["C"].verdict == "complete"    # C anchors and verifies
    assert (where["root"] / "C" / "demo-C.json").is_file()


def test_verifier_accepts_the_published_digest_convention(scenario, tmp_path) -> None:
    """Track B commits the envelope's canonical hash, not the file's bytes.

    The published B7 datasets are built that way, so a verifier that only hashed
    file bytes would report HASH_MISMATCH on every real dataset.
    """
    from dataclasses import replace as dataclass_replace

    from schemas.canon import dataset_root
    from schemas.envelope import DataEnvelope as Envelope

    manifest, files = _manifest_and_files(scenario)
    entries = []
    for entry in manifest.files:
        digest = (
            Envelope.model_validate_json(files[entry.path]).envelope_hash()
            if entry.path.startswith("envelopes/")
            else entry.sha256
        )
        entries.append(entry.model_copy(update={"sha256": digest}))
    rebuilt = manifest.model_copy(
        update={
            "files": entries,
            "dataset_root": dataset_root(item.model_dump(mode="json") for item in entries),
        }
    )

    run = produce_signal(
        _request(scenario, manifest=rebuilt),
        FixedPlanSource(artifacts.load_plan(scenario.bundle)),
    )
    paths = write_run_directory(tmp_path, run, files=files)
    commitment = dataclass_replace(
        scenario.commitment,
        dataset_root=run.commit.dataset_root,
        plan_hash=run.commit.plan_hash,
        signal_hash=run.commit.signal_hash,
        signal_id=run.commit.signal_id,
    )
    report = verify(
        commitment,
        bundle=Bundle(DirectoryStore(paths["bundle"])),
        settlement=scenario.settlement,
        data=scenario.data,
        independent=scenario.independent,
    )
    assert report.verdict == "complete", {
        level: result.code for level, result in report.levels.items()
    }


def test_recording_submitter_persists_trials_and_timestamp(scenario, tmp_path) -> None:
    counter = tmp_path / "trials.json"
    submitter = RecordingSubmitter(counter_path=counter, timestamp=lambda b: 1_000 + b)
    commit = _run(scenario).commit

    first = submitter.submit(commit)
    second = submitter.submit(commit)
    assert (first["trial_index"], second["trial_index"]) == (1, 2)
    assert first["timestamp"] == 1_000 + first["block"]

    resumed = RecordingSubmitter(counter_path=counter)
    assert resumed.submit(commit)["trial_index"] == 3
    assert resumed.submit(commit)["timestamp"] is None


class _FixedRecordSource:
    """A source that hands back a caller-supplied record (used to test binding)."""

    name = "fixed-record"

    def __init__(self, plan, record) -> None:
        self.plan_obj = plan
        self.record = record

    def plan(self, table, *, created, horizon) -> PlannedSignal:
        return PlannedSignal(plan=self.plan_obj, source=self.name, record=self.record)


def test_produce_signal_rejects_a_record_with_a_different_entry(scenario) -> None:
    run = _run(scenario)
    moved = run.record.model_copy(update={"entry_block": run.record.entry_block + 1})
    with pytest.raises(OrchestratorError, match="entry"):
        produce_signal(
            _request(scenario),
            _FixedRecordSource(artifacts.load_plan(scenario.bundle), moved),
        )


def test_check_window_rejects_a_mislabelled_dataset(scenario) -> None:
    from scripts.datasets.backfill import WINDOWS
    from scripts.pipeline.i1_replay_from_dataset import check_window

    start, end = WINDOWS["is"]
    manifest = artifacts.load_manifest(scenario.bundle).model_copy(
        update={"start_block": start, "end_block": end}
    )
    with pytest.raises(SystemExit, match="IS window"):
        check_window(manifest, "oos")
    check_window(manifest, "is")
