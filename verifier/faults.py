"""C6 — the fault-injection set, and the only place failures are *manufactured*.

Every case here is a one-property mutation of a bundle that otherwise verifies
completely (``verifier.demo``). That structure is the point: if the good bundle
did not pass, a red result on a mutant would prove nothing. The set covers all ten
failure codes in plan.md §C.6, and the test suite asserts the mapping
``case → code → level`` exactly, so neither a new code nor a re-labelled check can
slip through unnoticed.

These cases are also what E4 (``eval/experiments/e4_injection.py``) counts as its
positive control: the detection rate is measured against *known* dirty inputs, not
against a hope that nothing was dirty.

Two cases are deliberately *not* tampering:

* ``PROVIDER_DIVERGENCE`` — the envelope still matches the first provider, so the
  correct verdict is "infrastructure", not "fraud";
* ``DATA_UNAVAILABLE`` — the second provider simply cannot serve the height.

Reporting those two as integrity failures would be a false accusation, which is
worse for this project's claim than a missed one (plan.md §G R8).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path

from . import demo
from .chain import ChainReader, ChainRecording, RecordedChain, call_key
from .demo import (
    CUTOFF_BLOCK,
    DATA_CHAIN_ID,
    SETTLEMENT_CHAIN_ID,
    build,
    synthetic_header,
)
from .errors import FailureCode
from .store import Bundle, DirectoryStore
from .types import Commitment

__all__ = ["FAULTS", "FaultCase", "inject", "names"]


@dataclass(frozen=True)
class FaultCase:
    """One mutated scenario plus the verdict it must produce."""

    name: str
    description: str
    expected: FailureCode
    expected_level: str
    bundle: Bundle
    commitment: Commitment
    settlement: ChainReader
    data: ChainReader
    independent: ChainReader


#: ``name -> (expected code, expected level, description)``.
FAULTS: dict[str, tuple[FailureCode, str, str]] = {
    "MISSING_MANIFEST": (
        FailureCode.MISSING_MANIFEST,
        "L1",
        "manifest.json deleted from the bundle",
    ),
    "HASH_MISMATCH": (
        FailureCode.HASH_MISMATCH,
        "L1",
        "one envelope's response edited; the manifest digest no longer matches",
    ),
    "BLOCK_ORDER_INVALID": (
        FailureCode.BLOCK_ORDER_INVALID,
        "L0",
        "entry_block moved back onto the cutoff",
    ),
    "NOT_FINALIZED": (
        FailureCode.NOT_FINALIZED,
        "L0",
        "committed 10 blocks after the cutoff, inside the finality window",
    ),
    "DATA_UNAVAILABLE": (
        FailureCode.DATA_UNAVAILABLE,
        "L1",
        "the second provider has no answer for one envelope's height",
    ),
    "PROVIDER_DIVERGENCE": (
        FailureCode.PROVIDER_DIVERGENCE,
        "L1",
        "the second provider returns different bytes while the first matches the envelope",
    ),
    "CODE_VERSION_UNKNOWN": (
        FailureCode.CODE_VERSION_UNKNOWN,
        "L2",
        "the commitment names an executor digest this verifier does not have",
    ),
    "PIPELINE_REPLAY_FAILED": (
        FailureCode.PIPELINE_REPLAY_FAILED,
        "L2",
        "plan.json replaced by a plan with a different threshold",
    ),
    "SIGNAL_MISMATCH": (
        FailureCode.SIGNAL_MISMATCH,
        "L3",
        "the published record's confidence no longer matches the replay",
    ),
    "PIT_VIOLATION": (
        FailureCode.PIT_VIOLATION,
        "L1",
        "an envelope read at cutoff+100 is committed inside the dataset",
    ),
}


def names() -> list[str]:
    return list(FAULTS)


def inject(name: str, root: Path | str) -> FaultCase:
    """Build a fresh bundle under ``root`` and apply exactly one mutation."""
    if name not in FAULTS:
        raise KeyError(f"unknown fault {name!r}; known: {names()}")
    target = Path(root) / name
    scenario = build(target)

    if name == "PIT_VIOLATION":
        # Rebuilt, not patched: the leak has to be *committed* and internally
        # consistent, which is the whole difficulty of detecting it.
        scenario = build(target, leak_block=CUTOFF_BLOCK + 100)
        return _case(name, scenario)

    if name == "BLOCK_ORDER_INVALID":
        commitment = replace(scenario.commitment, entry_block=CUTOFF_BLOCK)
        return _case(name, scenario, commitment=commitment)

    if name == "NOT_FINALIZED":
        new_block = CUTOFF_BLOCK + 10
        header = synthetic_header(SETTLEMENT_CHAIN_ID, new_block)
        recording = _with_settlement_block(scenario.recording, header)
        commitment = replace(
            scenario.commitment,
            committed_at_block=new_block,
            committed_at_timestamp=header.timestamp,
        )
        return _case(name, scenario, commitment=commitment, recording=recording)

    store = scenario.bundle.store
    if not isinstance(store, DirectoryStore):  # pragma: no cover - fixture invariant
        raise TypeError("fault injection needs a directory-backed bundle")
    if name == "MISSING_MANIFEST":
        (target / "bundle" / "manifest.json").unlink()
    elif name == "HASH_MISMATCH":
        payload = json.loads(scenario.bundle.read("envelopes/0001.json"))
        payload["response"] = "0x" + "00" * 30 + "dead"
        _write_json(store, "envelopes/0001.json", payload)
    elif name == "PIPELINE_REPLAY_FAILED":
        payload = scenario.plan.model_dump(mode="json")
        payload["rule"]["conditions"][0]["rhs"] = "0.5"
        _write_json(store, scenario.bundle.plan_path, payload)
    elif name == "SIGNAL_MISMATCH":
        payload = scenario.signal.model_dump(mode="json")
        payload["confidence"] = round(min(0.99, payload["confidence"] + 0.25), 6)
        _write_json(store, scenario.bundle.signal_path, payload)
    elif name == "CODE_VERSION_UNKNOWN":
        return _case(
            name, scenario, commitment=replace(scenario.commitment, code_hash="0x" + "ee" * 32)
        )
    elif name in ("DATA_UNAVAILABLE", "PROVIDER_DIVERGENCE"):
        independent = _mutate_independent(scenario, name)
        return _case(name, scenario, independent=independent)
    else:  # pragma: no cover - FAULTS and this branch are kept in step by tests
        raise AssertionError(f"fault {name!r} declared but not implemented")

    return _case(name, scenario)


# ------------------------------------------------------------------- helpers


def _case(
    name: str,
    scenario: demo.DemoScenario,
    *,
    commitment: Commitment | None = None,
    recording: ChainRecording | None = None,
    independent: ChainReader | None = None,
) -> FaultCase:
    expected, level, description = FAULTS[name]
    rec = recording or scenario.recording
    return FaultCase(
        name=name,
        description=description,
        expected=expected,
        expected_level=level,
        bundle=scenario.bundle,
        commitment=commitment or scenario.commitment,
        settlement=rec.reader(SETTLEMENT_CHAIN_ID),
        data=rec.reader(DATA_CHAIN_ID),
        independent=independent or rec.reader(DATA_CHAIN_ID).copy(name="fixture-independent"),
    )


def _write_json(store: DirectoryStore, path: str, payload: dict) -> None:
    store.write_json(path, payload)


def _with_settlement_block(recording: ChainRecording, header) -> ChainRecording:
    payload = recording.to_dict()
    chain = payload["chains"][str(SETTLEMENT_CHAIN_ID)]
    chain["blocks"][str(header.number)] = header.to_dict()
    return ChainRecording.from_dict(payload)


def _mutate_independent(scenario: demo.DemoScenario, name: str) -> RecordedChain:
    """Give the second provider a different answer for one envelope."""
    payload = scenario.recording.to_dict()
    chain = payload["chains"][str(DATA_CHAIN_ID)]
    envelope = scenario.bundle.read_json("envelopes/0001.json")
    key = call_key(envelope["method"], envelope["params"], envelope["block_number"])
    if name == "DATA_UNAVAILABLE":
        chain["calls"].pop(key, None)
    else:
        chain["calls"][key] = "0x" + "00" * 31 + "07"
    mutated = RecordedChain.from_dict(chain)
    mutated.name = "fixture-independent-b"
    return mutated
