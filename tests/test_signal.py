"""SignalRecord — the id must be re-derivable, and trading on unseen data impossible."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from schemas import SignalRecord
from schemas.canon import signal_id

PLAN_HASH = "0x" + "11" * 32
DATASET_ROOT = "0x" + "22" * 32
CUTOFF = 23_100_000


def _record(**overrides) -> dict:
    base = {
        "schema_version": "signal/1.0",
        "signal_id": signal_id(
            plan_hash=PLAN_HASH,
            dataset_root_hash=DATASET_ROOT,
            asset="ETH",
            direction="BUY",
            entry_block=CUTOFF,
        ),
        "asset": "ETH",
        "direction": "BUY",
        "horizon_blocks": 7200,
        "confidence": 0.62,
        "evidence": [
            {"feature": "net_flow_z", "value": 1.82},
            {"feature": "liquidity_change_1h", "value": -0.031},
        ],
        "dataset_id": "ds-eth-2025-07-01",
        "cutoff_block": CUTOFF,
        "entry_block": CUTOFF,
        "signal_timestamp": "2026-11-08T00:00:00Z",
        "plan_hash": PLAN_HASH,
        "dataset_root": DATASET_ROOT,
        "executor_version": "executor/1.0",
    }
    base.update(overrides)
    return base


def test_valid_record_derives_its_id() -> None:
    record = SignalRecord.model_validate(_record())
    assert record.expected_signal_id() == record.signal_id


def test_tampered_signal_id_rejected() -> None:
    with pytest.raises(ValidationError, match="signal_id mismatch"):
        SignalRecord.model_validate(_record(signal_id="0x" + "ff" * 32))


@pytest.mark.parametrize(
    "field,value",
    [
        ("direction", "SELL"),
        ("entry_block", CUTOFF + 1),
        ("plan_hash", "0x" + "12" * 32),
        ("dataset_root", "0x" + "23" * 32),
    ],
)
def test_changing_a_hashed_field_without_recomputing_id_is_rejected(field: str, value) -> None:
    with pytest.raises(ValidationError, match="signal_id mismatch"):
        SignalRecord.model_validate(_record(**{field: value}))


def test_entry_before_cutoff_rejected() -> None:
    with pytest.raises(ValidationError, match="entry_block"):
        SignalRecord.model_validate(_record(entry_block=CUTOFF - 1))


def test_confidence_out_of_range_rejected() -> None:
    with pytest.raises(ValidationError):
        SignalRecord.model_validate(_record(confidence=1.5))


def test_evidence_does_not_affect_id() -> None:
    a = SignalRecord.model_validate(_record())
    b = SignalRecord.model_validate(_record(evidence=[{"feature": "other", "value": 9.9}]))
    assert a.signal_id == b.signal_id


def test_onchain_fields_are_the_committed_subset() -> None:
    record = SignalRecord.model_validate(_record())
    fields = record.onchain_fields()
    assert set(fields) == {
        "signal_id",
        "plan_hash",
        "dataset_root",
        "asset",
        "direction",
        "entry_block",
        "horizon_blocks",
    }
    assert "confidence" not in fields
    assert "evidence" not in fields


def test_extra_field_rejected() -> None:
    broken = copy.deepcopy(_record())
    broken["pnl"] = 42
    with pytest.raises(ValidationError):
        SignalRecord.model_validate(broken)
