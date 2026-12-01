"""Run records, outcomes and the E1/E2/E3 aggregations."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from eval.cost import cost_summary, quality_delta
from eval.leakage import leakage_signature
from eval.outcomes import (
    JsonOracle,
    MappingOracle,
    forward_return,
    realized_direction,
    resolve_returns,
)
from eval.records import SCHEMA_VERSION, SignalOutcome, load_records, load_run_dir
from eval.replay import evaluate, render_table
from eval.verifiability import verifiability


def _record(**overrides) -> dict:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "run_id": "run-1",
        "config": "C",
        "window": "IS",
        "asset": "WETH",
        "cutoff_block": 100,
        "entry_block": 110,
        "horizon_blocks": 7_200,
        "direction": "BUY",
        "status": "OK",
        "forward_return": "0.010000",
        "verdict": "complete",
        "failure_code": "",
        "signal_id": "0x" + "11" * 32,
        "committed_at_block": 1_000,
        "cutoff_timestamp": 1_700_000_000,
        "commit_timestamp": 1_700_050_000,
        "gas_used": 120_000,
        "trial_index": 1,
    }
    payload.update(overrides)
    return payload


# ------------------------------------------------------------------ records


def test_record_round_trips() -> None:
    record = SignalOutcome.from_dict(_record())
    assert SignalOutcome.from_dict(record.to_dict()) == record
    assert record.hit is True
    assert record.day == 1_700_000_000 // 86_400


def test_record_rejects_an_unknown_config_or_window() -> None:
    with pytest.raises(ValueError, match="unknown config"):
        SignalOutcome.from_dict(_record(config="Z"))
    with pytest.raises(ValueError, match="unknown window"):
        SignalOutcome.from_dict(_record(window="2023Q4"))


def test_hold_is_an_abstention_not_a_miss() -> None:
    record = SignalOutcome.from_dict(_record(direction="HOLD"))
    assert record.hit is None
    assert record.directional is False


def test_load_run_dir_only_returns_configs_that_exist(tmp_path) -> None:
    for config in ("A", "B"):
        directory = tmp_path / config
        directory.mkdir()
        (directory / "000.json").write_text(json.dumps(_record(config=config)), encoding="utf-8")
    runs = load_run_dir(tmp_path)
    assert set(runs) == {"A", "B"}
    assert len(runs["A"]) == 1


def test_load_records_accepts_a_list_file(tmp_path) -> None:
    path = tmp_path / "records.json"
    path.write_text(json.dumps([_record(), _record(config="B")]), encoding="utf-8")
    assert len(load_records(path)) == 2


# ----------------------------------------------------------------- outcomes


def test_forward_return_and_realized_direction() -> None:
    oracle = MappingOracle({110: "100", 110 + 7_200: "110"})
    value = forward_return(oracle, entry_block=110, horizon_end_block=110 + 7_200)
    assert value == Decimal("0.1")
    assert realized_direction(value) == 1
    assert realized_direction(Decimal("-0.1")) == -1
    assert realized_direction(Decimal("0")) == 0


def test_forward_return_rejects_a_horizon_before_the_entry() -> None:
    oracle = MappingOracle({110: "100"})
    with pytest.raises(ValueError, match="must follow entry"):
        forward_return(oracle, entry_block=110, horizon_end_block=100)


def test_json_oracle_validates_its_schema(tmp_path) -> None:
    good = tmp_path / "good.json"
    good.write_text(
        json.dumps({"schema_version": "price-oracle/1.0", "prices": {"110": "100"}}),
        encoding="utf-8",
    )
    assert JsonOracle.load(good).price_at(110) == Decimal("100")

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema_version": "price-oracle/2.0", "prices": {}}), "utf-8")
    with pytest.raises(ValueError, match="unknown price-oracle schema"):
        JsonOracle.load(bad)


def test_missing_prices_are_reported_not_invented() -> None:
    records = [SignalOutcome.from_dict(_record(forward_return=None))]
    resolved, unresolved = resolve_returns(records, MappingOracle({}))
    assert resolved == []
    assert len(unresolved) == 1


# ------------------------------------------------------------ verifiability


def test_v_commit_is_zero_without_commitments() -> None:
    records = [
        SignalOutcome.from_dict(
            _record(config="A", signal_id="", committed_at_block=None, verdict="")
        )
    ]
    payload = verifiability(records, config="A")
    assert payload["v_commit"] == 0.0
    assert payload["v_complete"] == 0.0
    assert payload["v_posthoc"] is None
    assert "A8" in payload["posthoc_note"]


def test_v_complete_counts_only_full_verifications() -> None:
    records = [
        SignalOutcome.from_dict(_record(verdict="complete")),
        SignalOutcome.from_dict(_record(verdict="partial", failure_code="PIPELINE_REPLAY_FAILED")),
        SignalOutcome.from_dict(_record(verdict="failed", failure_code="HASH_MISMATCH")),
        SignalOutcome.from_dict(
            _record(committed_at_block=200, verdict="complete")
        ),  # committed before horizon end
    ]
    payload = verifiability(records, config="C")
    assert payload["signals"] == 4
    assert payload["committed"] == 4
    assert payload["v_commit"] == 1.0
    assert payload["v_partial"] == pytest.approx(0.75)
    assert payload["v_complete"] == pytest.approx(0.5)
    assert payload["failures"] == {"HASH_MISMATCH": 1, "PIPELINE_REPLAY_FAILED": 1}


def test_a_commit_after_the_horizon_does_not_count() -> None:
    late = SignalOutcome.from_dict(_record(committed_at_block=110 + 7_200 + 1))
    payload = verifiability([late], config="C")
    assert payload["v_commit"] == 0.0


# ---------------------------------------------------------------- leakage


def test_is_oos_gap_has_the_expected_sign() -> None:
    good_is = [
        SignalOutcome.from_dict(_record(window="IS", forward_return="0.01", direction="BUY"))
        for _ in range(8)
    ]
    bad_oos = [
        SignalOutcome.from_dict(_record(window="OOS", forward_return="-0.01", direction="BUY"))
        for _ in range(8)
    ]
    payload = leakage_signature(good_is + bad_oos, config="C", n_resamples=200)
    assert payload["is"]["hit_rate"] == pytest.approx(1.0)
    assert payload["oos"]["hit_rate"] == pytest.approx(0.0)
    assert payload["gap"]["hit_rate"] == pytest.approx(1.0)
    low, high = payload["gap"]["ci95"]
    assert low <= payload["gap"]["hit_rate"] <= high


def test_leakage_never_pools_the_two_windows() -> None:
    records = [
        SignalOutcome.from_dict(_record(window="IS")),
        SignalOutcome.from_dict(_record(window="OOS")),
    ]
    payload = leakage_signature(records, config="C", n_resamples=100)
    assert payload["is"]["signals"] == 1
    assert payload["oos"]["signals"] == 1


# ------------------------------------------------------------------- cost


def test_cost_summary_reports_blocks_as_the_primary_latency_unit() -> None:
    records = [SignalOutcome.from_dict(_record())]
    payload = cost_summary(records, config="C")
    assert payload["gas"]["per_signal_median"] == 120_000
    assert payload["latency"]["blocks_median"] == 900
    assert payload["latency"]["seconds_median"] == 50_000


def test_b_vs_c_expects_a_zero_quality_delta() -> None:
    base = [SignalOutcome.from_dict(_record(config="B"))]
    treatment = [SignalOutcome.from_dict(_record(config="C"))]
    payload = quality_delta(base, treatment, name="B vs C")
    assert payload["expected_delta"] == 0.0
    assert payload["delta"] == pytest.approx(0.0)
    assert "pure anchoring" in payload["verdict"]
    # C reuses B's artifacts: the pair is identical, so the honest interval is
    # [0, 0], not a two-sample bootstrap around a structural zero.
    assert payload["paired"] is True
    assert payload["delta_ci95"] == [0.0, 0.0]
    assert payload["cohens_h"] == 0.0


# ----------------------------------------------------------------- replay


def test_evaluate_writes_the_three_experiments(tmp_path) -> None:
    for config in ("A", "B", "C", "L"):
        directory = tmp_path / "runs" / config
        directory.mkdir(parents=True)
        record = _record(config=config)
        if config == "A":
            record.update(signal_id="", committed_at_block=None, verdict="")
        if config == "L":
            record.update(verdict="failed", failure_code="PIT_VIOLATION")
        (directory / "000.json").write_text(json.dumps(record), encoding="utf-8")

    report = evaluate(tmp_path / "runs", n_resamples=100, synthetic=True)
    assert set(report["configs"]) == {"A", "B", "C", "L"}
    assert report["synthetic"] is True
    assert [comparison["comparison"] for comparison in report["comparisons"]] == [
        "B vs C",
        "A vs B",
        "B vs L",
    ]
    table = render_table(report)
    assert "Synthetic" in table
    assert "V_complete" in table


def test_evaluate_refuses_an_empty_directory(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        evaluate(tmp_path)
