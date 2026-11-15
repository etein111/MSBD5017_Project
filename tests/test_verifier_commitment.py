"""The on-chain encoding: event signature, calldata, signal hash.

These are byte-level contracts. A test here fails only if the wire format moved,
which is exactly the kind of change that must never be silent.
"""

from __future__ import annotations

import pytest
from eth_abi import decode as abi_decode
from eth_utils import keccak

from schemas.canon import keccak256_hex, signal_id
from verifier.commitment import (
    COMMIT_SIGNAL_TYPES,
    SIGNAL_COMMITTED_SIGNATURE,
    SIGNAL_COMMITTED_TOPIC0,
    commit_signal_calldata,
    decode_commit_signal_log,
    derive_signal_id,
    encode_signal_id_args,
    signal_hash,
    signal_hash_payload,
)
from verifier.demo import DATA_CHAIN_ID, build


def test_event_signature_and_topic_are_derived_not_typed_twice() -> None:
    assert SIGNAL_COMMITTED_TOPIC0 == keccak256_hex(SIGNAL_COMMITTED_SIGNATURE.encode("ascii"))
    assert keccak(text=SIGNAL_COMMITTED_SIGNATURE).hex() == SIGNAL_COMMITTED_TOPIC0[2:]


def test_event_signature_is_the_one_in_the_contract() -> None:
    # If the Solidity event changes, this string must change with it; the indexer
    # filters on the digest, so a silent edit would make the ledger look empty.
    assert SIGNAL_COMMITTED_SIGNATURE == (
        "SignalCommitted(bytes32,address,bytes32,bytes32,bytes32,bytes32,uint64,uint64,"
        "bytes32,uint64,uint64,uint32,string)"
    )


def test_demo_log_decodes_to_the_commitment(tmp_path) -> None:
    scenario = build(tmp_path)
    log = scenario.settlement.to_dict()["logs"][0]
    decoded = decode_commit_signal_log(log)

    assert decoded["signal_id"] == scenario.commitment.signal_id
    assert decoded["agent"] == scenario.commitment.agent
    assert decoded["dataset_root"] == scenario.commitment.dataset_root
    assert decoded["plan_hash"] == scenario.commitment.plan_hash
    assert decoded["signal_hash"] == scenario.commitment.signal_hash
    assert decoded["code_hash"] == scenario.commitment.code_hash
    assert decoded["data_chain_id"] == DATA_CHAIN_ID
    assert decoded["data_cutoff_block"] == scenario.commitment.data_cutoff_block
    assert decoded["data_cutoff_block_hash"] == scenario.commitment.data_cutoff_block_hash
    assert decoded["entry_block"] == scenario.commitment.entry_block
    assert decoded["horizon_end_block"] == scenario.commitment.horizon_end_block
    assert decoded["trial_index"] == scenario.commitment.trial_index
    assert decoded["manifest_uri"] == scenario.commitment.manifest_uri


def test_decoding_rejects_a_foreign_topic() -> None:
    with pytest.raises(ValueError, match="not a SignalCommitted log"):
        decode_commit_signal_log(
            {"topics": ["0x" + "00" * 32, "0x" + "11" * 32, "0x" + "00" * 32], "data": "0x"}
        )


def test_calldata_is_selector_plus_decodable_arguments() -> None:
    calldata = commit_signal_calldata(
        signal_id="0x" + "11" * 32,
        dataset_root="0x" + "22" * 32,
        plan_hash="0x" + "33" * 32,
        signal_hash_value="0x" + "44" * 32,
        code_hash="0x" + "55" * 32,
        data_chain_id=1,
        data_cutoff_block=23_100_000,
        data_cutoff_block_hash="0x" + "66" * 32,
        entry_block=23_100_012,
        horizon_end_block=23_107_212,
        manifest_uri="ipfs://demo",
    )
    signature = (
        "commitSignal(bytes32,bytes32,bytes32,bytes32,bytes32,uint64,uint64,bytes32,"
        "uint64,uint64,string)"
    )
    assert calldata[:4] == keccak(text=signature)[:4]
    decoded = abi_decode(COMMIT_SIGNAL_TYPES, calldata[4:])
    assert decoded[0] == bytes.fromhex("11" * 32)
    assert decoded[5] == 1
    assert decoded[6] == 23_100_000
    assert decoded[10] == "ipfs://demo"


def test_signal_id_preimage_is_129_bytes_of_packed_encoding() -> None:
    args = encode_signal_id_args(
        plan_hash="0x" + "33" * 32,
        dataset_root="0x" + "22" * 32,
        asset="WETH",
        direction="BUY",
        entry_block=23_100_012,
    )
    # 4 * 32 bytes + a single byte for the direction: the packed form, not abi.encode.
    assert len(args) == 129
    assert args[96] == 1  # BUY
    assert keccak256_hex(args) == signal_id(
        plan_hash="0x" + "33" * 32,
        dataset_root_hash="0x" + "22" * 32,
        asset="WETH",
        direction="BUY",
        entry_block=23_100_012,
    )


def test_derive_signal_id_is_the_reference_implementation() -> None:
    kwargs = {
        "plan_hash": "0x" + "33" * 32,
        "dataset_root_hash": "0x" + "22" * 32,
        "asset": "WBTC",
        "direction": "SELL",
        "entry_block": 18_223_165,
    }
    assert derive_signal_id(**kwargs) == signal_id(**kwargs)


def test_signal_hash_is_float_free_and_ignores_observation_metadata(tmp_path) -> None:
    scenario = build(tmp_path)
    payload = signal_hash_payload(scenario.signal)
    assert "confidence" not in payload
    assert "evidence" not in payload
    assert "signal_timestamp" not in payload

    # A different timestamp must not move the digest: it is when we looked, not
    # what we committed.
    assert signal_hash(scenario.signal) == signal_hash(
        scenario.signal.model_copy(update={"signal_timestamp": "2030-01-01T00:00:00Z"})
    )


def test_signal_hash_changes_with_a_decision_bearing_field(tmp_path) -> None:
    scenario = build(tmp_path)
    original = signal_hash(scenario.signal)
    assert signal_hash(scenario.signal.model_copy(update={"confidence": 0.9})) == original, (
        "confidence is report-facing and must stay out of every digest"
    )
    assert (
        signal_hash(scenario.signal.model_copy(update={"executor_version": "executor/9.9"}))
        != original
    )
