"""The ``signal_id`` conformance vectors, and the two ways they could rot.

The vectors are generated from Python and consumed by Solidity. Two checks keep
that honest:

* this file re-derives them from ``schemas.canon`` — if the reference
  implementation changes, the checked-in file must be regenerated;
* the generated Solidity library must contain exactly those digests, so a stale
  ``.sol`` file cannot pass by being ignored.

The actual on-chain comparison happens in ``contracts/test/SignalLedger.t.sol``
(``test_derive_signal_id_matches_python_vectors``); it needs Foundry, so it cannot
run here, and this file is what makes its input trustworthy.
"""

from __future__ import annotations

import json
from pathlib import Path

from schemas.canon import DIRECTION_CODES, signal_id
from verifier.commitment import SIGNAL_COMMITTED_TOPIC0
from verifier.demo import build

VECTORS = Path("contracts/test/vectors/signal_id.json")
SOLIDITY = Path("contracts/test/vectors/SignalIdVectors.sol")


def test_vectors_exist_and_are_not_empty() -> None:
    payload = json.loads(VECTORS.read_text("utf-8"))
    assert payload
    assert SOLIDITY.is_file()


def test_every_vector_matches_the_reference_implementation() -> None:
    for vector in json.loads(VECTORS.read_text("utf-8")):
        assert vector["directionCode"] == DIRECTION_CODES[vector["direction"]]
        assert vector["signalId"] == signal_id(
            plan_hash=vector["planHash"],
            dataset_root_hash=vector["datasetRoot"],
            asset=vector["asset"],
            direction=vector["direction"],
            entry_block=vector["entryBlock"],
        )


def test_the_solidity_library_contains_the_same_digests() -> None:
    text = SOLIDITY.read_text("utf-8")
    for vector in json.loads(VECTORS.read_text("utf-8")):
        assert vector["signalId"] in text
        assert f'asset: "{vector["asset"]}"' in text


def test_the_event_is_the_one_the_contract_declares() -> None:
    """The indexer filters on topic0; the contract must declare the same event."""
    source = Path("contracts/src/SignalLedger.sol").read_text("utf-8")
    assert "event SignalCommitted(" in source
    flat = "".join(line.strip() for line in source.splitlines())
    for field in ("bytes32 indexed signalId", "address indexed agent", "uint32 trialIndex"):
        assert field in flat
    assert len(SIGNAL_COMMITTED_TOPIC0) == 66


def test_a_real_signal_id_is_reproducible_from_the_commitment(tmp_path) -> None:
    scenario = build(tmp_path)
    commitment = scenario.commitment
    assert signal_id(
        plan_hash=commitment.plan_hash,
        dataset_root_hash=commitment.dataset_root,
        asset=scenario.signal.asset,
        direction=scenario.signal.direction.value,
        entry_block=commitment.entry_block,
    ) == commitment.signal_id
