"""B4 timing and canonical-chain checks, including cross-chain commitments."""

from dataclasses import replace

import pytest

from data.pit import FINALITY_DEPTH, BlockHeader, Commitment, check_dataset, check_pit

COMMIT_HASH = "0x" + "c1" * 32
REFERENCE_HASH = "0x" + "a1" * 32
CUTOFF_TIME = 1_760_000_000
SEPOLIA = 11_155_111


@pytest.fixture
def chain_headers(manifest):
    cutoff = manifest.cutoff_block
    return {
        (1, cutoff): BlockHeader(manifest.cutoff_block_hash, CUTOFF_TIME),
        (1, cutoff + FINALITY_DEPTH - 1): BlockHeader(REFERENCE_HASH, CUTOFF_TIME + 750),
        (1, cutoff + FINALITY_DEPTH): BlockHeader(REFERENCE_HASH, CUTOFF_TIME + 768),
        (1, cutoff + FINALITY_DEPTH + 1): BlockHeader(REFERENCE_HASH, CUTOFF_TIME + 780),
        (SEPOLIA, 400): BlockHeader(COMMIT_HASH, CUTOFF_TIME + 774),
    }


@pytest.fixture
def headers(chain_headers):
    return lambda chain_id, height: chain_headers.get((chain_id, height))


def test_dataset_finality_boundary(manifest, headers):
    ref = manifest.cutoff_block + FINALITY_DEPTH
    assert check_dataset(manifest, headers, reference_block=ref).ok
    result = check_dataset(manifest, headers, reference_block=ref - 1)
    assert [issue.code for issue in result.issues] == ["NOT_FINALIZED"]


def test_dataset_rejects_missing_or_orphaned_cutoff(manifest, chain_headers, headers):
    ref = manifest.cutoff_block + FINALITY_DEPTH
    cutoff_key = (manifest.chain_id, manifest.cutoff_block)
    canonical = chain_headers.pop(cutoff_key)
    result = check_dataset(manifest, headers, reference_block=ref)
    assert [issue.code for issue in result.issues] == ["DATA_UNAVAILABLE"]

    chain_headers[cutoff_key] = replace(canonical, block_hash=REFERENCE_HASH)
    result = check_dataset(manifest, headers, reference_block=ref)
    assert [issue.code for issue in result.issues] == ["HASH_MISMATCH"]


def test_future_cutoff_is_rejected_without_fetching_it(manifest):
    reference = manifest.cutoff_block - 1

    def lookup(chain_id, height):
        assert (chain_id, height) == (manifest.chain_id, reference)
        return BlockHeader(REFERENCE_HASH, CUTOFF_TIME - 12)

    result = check_dataset(manifest, lookup, reference_block=reference)
    assert [issue.code for issue in result.issues] == ["PIT_VIOLATION"]


def test_cross_chain_live_commitment_uses_data_chain_reference(manifest, headers):
    ref = manifest.cutoff_block + FINALITY_DEPTH
    event = Commitment(SEPOLIA, 400, COMMIT_HASH, ref + 1, ref + 7201)
    assert check_pit(manifest, event, headers, data_reference_block=ref).ok

    missing = check_pit(manifest, event, headers)
    assert [issue.code for issue in missing.issues] == ["DATA_UNAVAILABLE"]
    late_reference = check_pit(manifest, event, headers, data_reference_block=ref + 1)
    assert [issue.code for issue in late_reference.issues] == ["NOT_FINALIZED"]

    late_event = replace(event, entry_block=ref)
    late = check_pit(manifest, late_event, headers, data_reference_block=ref)
    assert [issue.code for issue in late.issues] == ["BLOCK_ORDER_INVALID"]


def test_orphaned_commitment_is_rejected(manifest, headers):
    ref = manifest.cutoff_block + FINALITY_DEPTH
    event = Commitment(SEPOLIA, 400, REFERENCE_HASH, ref + 1, ref + 7201)
    result = check_pit(manifest, event, headers, data_reference_block=ref)
    assert [issue.code for issue in result.issues] == ["HASH_MISMATCH"]


def test_same_chain_replay_can_commit_after_horizon(manifest, headers):
    cutoff = manifest.cutoff_block
    event = Commitment(1, cutoff + FINALITY_DEPTH, REFERENCE_HASH, cutoff, cutoff + 20)
    assert check_pit(manifest, event, headers, mode="replay").ok
    result = check_pit(manifest, event, headers)
    assert [issue.code for issue in result.issues] == ["BLOCK_ORDER_INVALID"]

    inverted = replace(event, horizon_end_block=cutoff)
    result = check_pit(manifest, inverted, headers, mode="replay")
    assert [issue.code for issue in result.issues] == ["BLOCK_ORDER_INVALID"]
