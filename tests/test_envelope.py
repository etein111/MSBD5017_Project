"""DataEnvelope — observation metadata must not leak into the identity."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from schemas import DataEnvelope


def test_envelope_hash_ignores_provider_and_fetch_time(envelope_dict: dict) -> None:
    a = DataEnvelope.model_validate(envelope_dict)
    other = copy.deepcopy(envelope_dict)
    other["provider"] = "publicnode"
    other["fetched_at"] = "2026-11-09T12:34:56Z"
    b = DataEnvelope.model_validate(other)
    assert a.envelope_hash() == b.envelope_hash()


@pytest.mark.parametrize(
    "field,value",
    [
        ("block_number", 23_100_001),
        ("block_hash", "0x" + "cd" * 32),
        ("block_timestamp", 1_760_000_001),
        ("method", "eth_getCode"),
        ("params", {"address": "0x" + "22" * 20}),
        ("response", "0x00"),
    ],
)
def test_envelope_hash_covers_chain_state(envelope_dict: dict, field: str, value) -> None:
    a = DataEnvelope.model_validate(envelope_dict)
    other = copy.deepcopy(envelope_dict)
    other[field] = value
    b = DataEnvelope.model_validate(other)
    assert a.envelope_hash() != b.envelope_hash()


def test_float_response_rejected(envelope_dict: dict) -> None:
    broken = copy.deepcopy(envelope_dict)
    broken["response"] = {"price": 1500.25}
    with pytest.raises(ValidationError, match="must stay exact"):
        DataEnvelope.model_validate(broken)


def test_float_in_params_rejected(envelope_dict: dict) -> None:
    broken = copy.deepcopy(envelope_dict)
    broken["params"] = {"x": 1.5}
    with pytest.raises(ValidationError):
        DataEnvelope.model_validate(broken)


def test_unpinnable_method_rejected(envelope_dict: dict) -> None:
    broken = copy.deepcopy(envelope_dict)
    broken["method"] = "eth_blockNumber"
    with pytest.raises(ValidationError):
        DataEnvelope.model_validate(broken)


def test_bad_block_hash_rejected(envelope_dict: dict) -> None:
    broken = copy.deepcopy(envelope_dict)
    broken["block_hash"] = "0x1234"
    with pytest.raises(ValidationError):
        DataEnvelope.model_validate(broken)


def test_envelope_is_immutable(envelope: DataEnvelope) -> None:
    with pytest.raises(ValidationError):
        envelope.block_number = 1  # type: ignore[misc]
