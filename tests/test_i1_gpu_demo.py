"""The I1 GPU demo's plumbing, exercised on CPU.

The demo itself needs a B9 backfill and a vLLM server. What can and must be
tested here is everything around those two: the trace stream has the right
boundaries and is JSON-serialisable, the recorded chain answers every envelope
the dataset lists, and a full ``run_one`` leaves a traced run that Track C's
verifier still calls ``complete``.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from agent.orchestrator import TABLE_PATH, PlannedSignal, produce_signal
from schemas.envelope import DataEnvelope
from scripts.pipeline.i1_gpu_demo import (
    SETTLEMENT_CHAIN_ID,
    recorded_data_chain,
    recorded_settlement,
    run_one,
)
from scripts.pipeline.i1_run import Item
from verifier import artifacts
from verifier.demo import build as build_demo


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    return build_demo(tmp_path_factory.mktemp("demo"))


def _manifest_table_files(scenario):
    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    files = {entry.path: scenario.bundle.read(entry.path) for entry in manifest.files}
    return manifest, table, files


def _envelopes(scenario) -> tuple[DataEnvelope, ...]:
    manifest = artifacts.load_manifest(scenario.bundle)
    return tuple(
        DataEnvelope.model_validate_json(scenario.bundle.read(entry.path))
        for entry in manifest.files
        if entry.path.startswith("envelopes/")
    )


class _Fixed:
    name = "fixed"

    def __init__(self, plan) -> None:
        self.plan_obj = plan

    def plan(self, table, *, created, horizon) -> PlannedSignal:
        return PlannedSignal(plan=self.plan_obj, source="fixed")


def test_trace_records_every_pipeline_boundary(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    steps: list[str] = []

    from agent.orchestrator import SignalRequest

    request = SignalRequest(
        run_id="trace-1",
        config="B",
        window="IS",
        manifest=manifest,
        table=table,
        entry_block=scenario.commitment.entry_block,
        horizon_blocks=scenario.commitment.horizon_blocks,
        signal_timestamp="2026-10-01T00:00:00Z",
        manifest_uri="demo://x",
    )
    produce_signal(
        request,
        _Fixed(artifacts.load_plan(scenario.bundle)),
        trace=lambda step, payload: steps.append(step),
    )

    assert steps == ["request", "plan", "result", "record", "commit", "run_record"]


def test_trace_payloads_are_json_serialisable(scenario) -> None:
    from agent.orchestrator import SignalRequest

    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    captured: list[dict] = []

    request = SignalRequest(
        run_id="trace-2",
        config="B",
        window="IS",
        manifest=manifest,
        table=table,
        entry_block=scenario.commitment.entry_block,
        horizon_blocks=scenario.commitment.horizon_blocks,
        signal_timestamp="2026-10-01T00:00:00Z",
        manifest_uri="demo://x",
    )
    produce_signal(
        request,
        _Fixed(artifacts.load_plan(scenario.bundle)),
        trace=lambda step, payload: captured.append({"step": step, "payload": payload}),
    )
    json.dumps(captured, sort_keys=True, default=str)  # must not raise


def test_recorded_chain_answers_every_envelope(scenario) -> None:
    envelopes = _envelopes(scenario)
    chain = recorded_data_chain(envelopes)

    for envelope in envelopes:
        assert chain.call_at(envelope.method, envelope.params, envelope.block_number) == (
            envelope.response
        )
        assert chain.header(envelope.block_number).hash == envelope.block_hash


def test_recorded_settlement_is_consistent() -> None:
    cutoff, block, cutoff_ts = 23_100_000, 23_105_000, 1_790_006_400
    chain, commit_ts = recorded_settlement(block, cutoff, cutoff_ts)

    assert chain.chain_id == SETTLEMENT_CHAIN_ID
    assert commit_ts == cutoff_ts + 12 * (block - cutoff)
    assert chain.header(block).timestamp == commit_ts


def test_run_one_writes_a_traced_run_that_verifies(scenario, tmp_path) -> None:
    manifest, table, files = _manifest_table_files(scenario)
    envelopes = _envelopes(scenario)
    item = Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": manifest.cutoff_block,
            "entry_block": scenario.commitment.entry_block,
            "horizon_end_block": scenario.commitment.horizon_end_block,
        },
        asset=manifest.assets[0],
        manifest=manifest,
        table=table,
        table_bytes=files[TABLE_PATH],
        envelope_bytes={k: v for k, v in files.items() if k != TABLE_PATH},
        stamp="2026-10-01T00:00:00Z",
        forward=Decimal("0.01"),
        envelopes=envelopes,
    )

    run, root = run_one(
        item,
        out=tmp_path / "runs",
        config="C",
        window="IS",
        source_name="rule",
        model_url=None,
        model=None,
        manifest_uri="demo://x",
        data_rpc=None,
        independent_rpc=None,
        echo=False,
    )

    assert run.run_record.verdict == "complete"
    assert (root / "trace.jsonl").is_file()
    steps = [
        json.loads(line)["step"]
        for line in (root / "trace.jsonl").read_text("utf-8").splitlines()
    ]
    assert steps == [
        "dataset",
        "envelopes",
        "table",
        "request",
        "plan",
        "result",
        "record",
        "commit",
        "run_record",
        "submission",
        "bundle",
        "verification",
        "run_record_final",
        "artifacts",
    ]
    assert len(list((root / "steps").glob("*.json"))) == len(steps)
    bundle = tmp_path / "runs" / "bundles" / "C" / run.request.run_id
    assert (bundle / "artifacts" / "signal.json").is_file()
    assert (tmp_path / "runs" / "C" / f"{run.request.run_id}.json").is_file()


def test_run_one_b_arm_is_unanchored(scenario, tmp_path) -> None:
    manifest, table, files = _manifest_table_files(scenario)
    envelopes = _envelopes(scenario)
    item = Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": manifest.cutoff_block,
            "entry_block": scenario.commitment.entry_block,
            "horizon_end_block": scenario.commitment.horizon_end_block,
        },
        asset=manifest.assets[0],
        manifest=manifest,
        table=table,
        table_bytes=files[TABLE_PATH],
        envelope_bytes={k: v for k, v in files.items() if k != TABLE_PATH},
        stamp="2026-10-01T00:00:00Z",
        forward=Decimal("0.01"),
        envelopes=envelopes,
    )
    run, _ = run_one(
        item,
        out=tmp_path / "runs",
        config="B",
        window="IS",
        source_name="rule",
        model_url=None,
        model=None,
        manifest_uri="demo://x",
        data_rpc=None,
        independent_rpc=None,
        echo=False,
        trial_counter=tmp_path / "runs" / "trials.json",
    )
    assert run.run_record.committed_at_block is None
    assert run.run_record.commit_timestamp is None
    assert run.run_record.verdict == ""
    assert run.run_record.trial_index == 1  # the decision still counts as a trial


def test_load_parent_ignores_non_envelope_files(scenario, tmp_path) -> None:
    from scripts.pipeline.i1_replay_from_dataset import load_parent

    manifest, table, files = _manifest_table_files(scenario)
    dataset = tmp_path / "dataset"
    for path, raw in files.items():
        target = dataset / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    (dataset / "manifest.json").write_text(
        json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    parent, records = load_parent(dataset)
    assert parent.dataset_root == manifest.dataset_root
    assert len(records) == sum(
        1 for entry in manifest.files if entry.path.startswith("envelopes/")
    )
    assert all(record.path.startswith("envelopes/") for record in records)


def test_verify_run_requires_both_rpc_endpoints(scenario, tmp_path) -> None:
    from agent.orchestrator import OrchestratorError
    from scripts.pipeline.i1_gpu_demo import verify_run

    manifest, table, files = _manifest_table_files(scenario)
    envelopes = _envelopes(scenario)
    item = Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": manifest.cutoff_block,
            "entry_block": scenario.commitment.entry_block,
            "horizon_end_block": scenario.commitment.horizon_end_block,
        },
        asset=manifest.assets[0],
        manifest=manifest,
        table=table,
        table_bytes=files[TABLE_PATH],
        envelope_bytes={k: v for k, v in files.items() if k != TABLE_PATH},
        stamp="2026-10-01T00:00:00Z",
        forward=None,
        envelopes=envelopes,
    )
    run, _ = run_one(
        item,
        out=tmp_path / "runs",
        config="C",
        window="IS",
        source_name="rule",
        model_url=None,
        model=None,
        manifest_uri="demo://x",
        data_rpc=None,
        independent_rpc=None,
        echo=False,
    )
    with pytest.raises(OrchestratorError, match="both"):
        verify_run(
            run,
            tmp_path / "bundle",
            envelopes=envelopes,
            cutoff_timestamp=0,
            data_rpc="http://a",
            independent_rpc=None,
        )
