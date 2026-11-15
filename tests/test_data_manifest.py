"""B2/B3 regressions for content identity and deterministic manifest generation."""

from hashlib import sha256

import pytest

from data.cas import EnvelopeStore, IntegrityError
from data.manifest import build_manifest
from schemas.canon import canonicalize


def test_cas_deduplicates_observations_and_detects_payload_tampering(tmp_path, envelope):
    store = EnvelopeStore(tmp_path)
    entry = store.put(envelope)
    later = envelope.model_copy(update={"provider": "other", "fetched_at": "2026-11-09T00:00:00Z"})
    assert store.put(later) == entry
    assert len(list((tmp_path / "envelopes").iterdir())) == 1
    assert store.get(entry.sha256) == envelope

    changed = envelope.model_copy(update={"response": "0x02"})
    (tmp_path / entry.path).write_bytes(canonicalize(changed.model_dump(mode="json")))
    with pytest.raises(IntegrityError, match="digest mismatch"):
        store.get(entry.sha256)
    with pytest.raises(IntegrityError, match="digest mismatch"):
        store.put(envelope)


def test_manifest_root_matches_gate0_formula_independently_of_input_order(tmp_path, envelope):
    earlier_height = envelope.block_number - 1
    earlier = envelope.model_copy(update={
        "block_number": earlier_height,
        "params": {**envelope.params, "tag": hex(earlier_height)},
    })
    metadata = dict(
        dataset_id="test-v1",
        chain_id=1,
        assets=["WETH"],
        start_block=earlier_height,
        end_block=envelope.block_number,
        cutoff_block=envelope.block_number,
        cutoff_block_hash=envelope.block_hash,
        feature_defs_version="metrics/1.0",
        query_version="queries/test/1",
        processing_code_hash="0x" + "aa" * 32,
        storage="https://example.invalid/dataset",
    )
    first = build_manifest([envelope, earlier, envelope], EnvelopeStore(tmp_path / "a"), **metadata)
    second = build_manifest([earlier, envelope], EnvelopeStore(tmp_path / "b"), **metadata)
    assert first == second

    digests = sorted([envelope.envelope_hash()[2:], earlier.envelope_hash()[2:]])
    rows = "".join(f"envelopes/{digest}.json:{digest}\n" for digest in digests)
    expected = sha256(b"dataset-root/1.0\x00" + rows.encode()).hexdigest()
    assert first.dataset_root == "0x" + expected
