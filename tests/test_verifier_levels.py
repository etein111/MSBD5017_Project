"""The positive case, the four levels, and the pieces they depend on.

If this file is green and ``test_verifier_faults.py`` is green, the verifier
discriminates: it passes a correct bundle and fails every known-bad one for the
right reason.
"""

from __future__ import annotations

import json

import pytest

from agent.executor import EXECUTOR_VERSION, compute_code_hash
from schemas.canon import dataset_root
from verifier import artifacts
from verifier.demo import build
from verifier.errors import FailureCode, MissingArtifact
from verifier.store import Bundle, DirectoryStore, MemoryStore
from verifier.types import Commitment, level_result
from verifier.verify import VerifyConfig, verify


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    return build(tmp_path_factory.mktemp("demo"))


def _verify(scenario, **kwargs):
    return verify(
        kwargs.get("commitment", scenario.commitment),
        bundle=kwargs.get("bundle", scenario.bundle),
        settlement=kwargs.get("settlement", scenario.settlement),
        data=kwargs.get("data", scenario.data),
        independent=kwargs.get("independent", scenario.independent),
        config=kwargs.get("config"),
    )


def test_a_correct_bundle_passes_all_four_levels(scenario) -> None:
    report = _verify(scenario)
    assert report.verdict == "complete", report.to_dict()
    assert [report.passed(level) for level in ("L0", "L1", "L2", "L3")] == [True] * 4
    assert report.checkable is True
    assert report.failure_code is None


def test_the_report_says_it_is_synthetic(scenario) -> None:
    # The label lives in the bundle, and a verifier that reported these numbers
    # without it would be indistinguishable from one reporting real results.
    meta = json.loads(scenario.bundle.read("meta.json"))
    assert meta["synthetic"] is True
    assert meta["executor_version"] == EXECUTOR_VERSION


def test_l0_rejects_an_entry_block_at_the_cutoff(scenario) -> None:
    from dataclasses import replace

    from verifier.levels import check_temporal

    commitment = replace(scenario.commitment, entry_block=scenario.commitment.data_cutoff_block)
    result = check_temporal(
        commitment, settlement=scenario.settlement, data=scenario.data, manifest=None
    )
    assert result.code == FailureCode.BLOCK_ORDER_INVALID
    assert result.failed_check() is not None
    assert result.failed_check().name == "l0.block_order"


def test_l0_rejects_a_cutoff_hash_that_is_not_canonical(scenario) -> None:
    from dataclasses import replace

    from verifier.levels import check_temporal

    commitment = replace(scenario.commitment, data_cutoff_block_hash="0x" + "ee" * 32)
    result = check_temporal(
        commitment, settlement=scenario.settlement, data=scenario.data, manifest=None
    )
    assert result.code == FailureCode.HASH_MISMATCH
    assert result.failed_check().name == "l0.cutoff_block_hash"


def test_l0_rejects_a_horizon_outside_the_policy_bounds(scenario) -> None:
    from dataclasses import replace

    from verifier.levels import check_temporal

    commitment = replace(
        scenario.commitment,
        entry_block=scenario.commitment.horizon_end_block - 10,
    )
    result = check_temporal(
        commitment, settlement=scenario.settlement, data=scenario.data, manifest=None
    )
    assert result.code == FailureCode.BLOCK_ORDER_INVALID
    assert result.failed_check().name == "l0.horizon_bounds"


def test_l0_refuses_a_data_reader_for_the_wrong_chain(scenario) -> None:
    from verifier.levels import check_temporal

    with pytest.raises(ValueError, match="data chain"):
        check_temporal(
            scenario.commitment,
            settlement=scenario.settlement,
            data=scenario.settlement,  # Sepolia, not the data chain
            manifest=None,
        )


def test_l2_refuses_to_replay_with_a_different_executor(scenario) -> None:
    config = VerifyConfig(local_code_hash="0x" + "ab" * 32)
    report = _verify(scenario, config=config)
    assert report.failure_code == FailureCode.CODE_VERSION_UNKNOWN
    assert report.passed("L0") and report.passed("L1")
    assert not report.passed("L2")


def test_l2_replays_with_the_committed_executor_digest(scenario) -> None:
    config = VerifyConfig(local_code_hash=compute_code_hash(EXECUTOR_VERSION))
    report = _verify(scenario, config=config)
    assert report.verdict == "complete"
    assert report.code_hash_source.endswith(EXECUTOR_VERSION)


def test_manifest_root_and_files_are_checked_against_each_other(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    assert manifest.dataset_root == dataset_root(
        entry.model_dump(mode="json") for entry in manifest.files
    )
    # The table is inside the manifest, so its bytes are committed with the dataset.
    assert any(entry.path.endswith("metrics_table.json") for entry in manifest.files)


def test_a_tampered_table_is_caught_by_the_manifest_digest(tmp_path) -> None:
    """A changed number is an L1 problem, not a parse problem.

    The table sits inside ``dataset_root``, so editing one value must fail the file
    digest — the verifier must not be able to "successfully" replay a table whose
    bytes were changed after the commitment.
    """
    scenario = build(tmp_path)
    table_path = tmp_path / "bundle" / scenario.bundle.table_path
    payload = json.loads(table_path.read_text("utf-8"))
    payload["series"]["spot_price|0"][-1] += 1
    table_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    report = _verify(scenario)
    assert report.failure_code == FailureCode.HASH_MISMATCH
    assert report.first_failure.level == "L1"
    assert report.first_failure.failed_check().name == "l1.file_digests"


def test_the_table_round_trip_guard_rejects_an_altered_payload() -> None:
    """The stored form must reproduce itself, otherwise replay is not anchored.

    An unknown extra key survives ``json.loads`` but not the rebuild, so the digest
    of the reconstructed payload differs — which is exactly the case that would
    otherwise let a hand-edited table replay "successfully".
    """
    scenario_payload = {
        "schema_version": "metrics-table/1.0",
        "metrics_version": "metrics/1.0",
        "asset": "WETH",
        "as_of_block": 100,
        "sample_interval_blocks": 100,
        "sample_blocks": [100],
        "series": {"spot_price|0": [1]},
        "note": "a field the verifier does not know about",
    }
    with pytest.raises(artifacts.InvalidArtifact, match="round-trip"):
        artifacts.table_from_payload(scenario_payload)


def test_directory_store_refuses_to_escape_the_bundle(tmp_path) -> None:
    store = DirectoryStore(tmp_path)
    with pytest.raises(MissingArtifact):
        store.read("../outside.json")


def test_memory_store_is_a_bundle_too(tmp_path) -> None:
    scenario = build(tmp_path)
    files = {
        "manifest.json": scenario.bundle.read("manifest.json"),
        "artifacts/plan.json": scenario.bundle.read("artifacts/plan.json"),
        "artifacts/signal.json": scenario.bundle.read("artifacts/signal.json"),
        "artifacts/metrics_table.json": scenario.bundle.read("artifacts/metrics_table.json"),
    }
    manifest = json.loads(files["manifest.json"])
    for entry in manifest["files"]:
        files[entry["path"]] = scenario.bundle.read(entry["path"])

    report = verify(
        scenario.commitment,
        bundle=Bundle(MemoryStore(files)),
        settlement=scenario.settlement,
        data=scenario.data,
        independent=scenario.independent,
    )
    assert report.verdict == "complete"


def test_commitment_round_trips_through_json() -> None:
    commitment = Commitment(
        signal_id="0x" + "11" * 32,
        agent="0x" + "a1" * 20,
        dataset_root="0x" + "22" * 32,
        plan_hash="0x" + "33" * 32,
        signal_hash="0x" + "44" * 32,
        code_hash="0x" + "55" * 32,
        data_chain_id=1,
        data_cutoff_block=100,
        data_cutoff_block_hash="0x" + "66" * 32,
        entry_block=110,
        horizon_end_block=7_310,
        trial_index=1,
        manifest_uri="ipfs://x",
        committed_at_block=200,
        committed_at_timestamp=1_700_000_000,
    )
    assert Commitment.from_dict(commitment.to_dict()) == commitment
    assert commitment.horizon_blocks == 7_200


def test_a_level_without_a_failing_check_has_no_code() -> None:
    from verifier.types import Check

    result = level_result("L0", [Check("l0.ok", True)])
    assert result.ok and result.code is None
    with pytest.raises(ValueError, match="no failure code"):
        Check("l0.bad", False)
    with pytest.raises(ValueError, match="carries a failure code"):
        Check("l0.bad", True, FailureCode.HASH_MISMATCH)
