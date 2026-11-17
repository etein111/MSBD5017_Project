"""E4 on a real bundle: the same positive control, without a generator.

The synthetic ladder in ``test_eval_injection`` proves the code path. These tests
prove the *real* path — the one whose numbers may enter the report: take a
committed bundle, append an envelope that was actually read past the cutoff,
rebuild the manifest/signal/commitment so nothing but the timeline is wrong, and
check that L1 is the level that catches it.
"""

from __future__ import annotations

import json

from eval.injection import run_real_injection
from verifier.demo import CUTOFF_BLOCK, build
from verifier.errors import FailureCode


def _records(tmp_path, scenario):
    """Write the run/commit records in the layout the real runner uses."""
    run_id = "run-test"
    run_dir = tmp_path / "runs" / "C"
    commit_dir = tmp_path / "runs" / "commits" / "C"
    run_dir.mkdir(parents=True)
    commit_dir.mkdir(parents=True)
    (run_dir / f"{run_id}.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "config": "C",
                "window": "IS",
                "asset": "WETH",
                "committed_at_block": scenario.commitment.committed_at_block,
                "commit_timestamp": scenario.commitment.committed_at_timestamp,
                "trial_index": 1,
            }
        ),
        encoding="utf-8",
    )
    commitment = scenario.commitment
    (commit_dir / f"{run_id}.json").write_text(
        json.dumps(
            {
                "commit": {
                    "code_hash": commitment.code_hash,
                    "data_chain_id": commitment.data_chain_id,
                    "data_cutoff_block": commitment.data_cutoff_block,
                    "data_cutoff_block_hash": commitment.data_cutoff_block_hash,
                    "dataset_root": commitment.dataset_root,
                    "entry_block": commitment.entry_block,
                    "horizon_end_block": commitment.horizon_end_block,
                    "manifest_uri": commitment.manifest_uri,
                    "plan_hash": commitment.plan_hash,
                    "signal_hash": commitment.signal_hash,
                    "signal_id": commitment.signal_id,
                }
            }
        ),
        encoding="utf-8",
    )
    return run_dir / f"{run_id}.json"


def test_a_real_after_cutoff_read_is_caught_and_the_control_is_clean(tmp_path) -> None:
    clean = build(tmp_path / "clean")
    # A parent dataset that knows a real read one hour past the cutoff.
    leaked_parent = build(tmp_path / "parent", leak_block=CUTOFF_BLOCK + 3_600)
    record = _records(tmp_path, clean)

    payload = run_real_injection(
        tmp_path / "clean" / "bundle",
        leaked_parent.root / "bundle",
        record=record,
        deltas=(0, 3_600),
    )

    assert payload["synthetic"] is False
    assert payload["detection_rate"] == 1.0
    assert payload["false_positive_rate"] == 0.0

    control, leak = payload["cases"]
    assert control["delta_blocks"] == 0
    assert control["verdict"] == "complete"
    assert control["false_positive"] is False
    assert leak["caught"] is True
    assert leak["failure_code"] == FailureCode.PIT_VIOLATION.value
    assert leak["leaked_block"] == CUTOFF_BLOCK + 3_600
    # The leak is the *only* defect: the manifest root and the signal were
    # rebuilt around it, so the report must fail on L1 timing, not on integrity.
    assert "after" in leak["detail"] or "PIT_VIOLATION" in leak["detail"]
