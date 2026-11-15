"""Two things a real dataset forces: L1 sampling, and the record → ledger bridge.

Scale. A real replay window here is ~55,000 envelopes. Re-fetching all of them on
two providers, for every signal, is hours of RPC per signal, so ``max_envelopes``
exists — and with it the obligation to say how much was checked. The tests below
pin both halves: the count reaches the report, and the sample is reproducible and
keyed by the committed root (so the operator cannot pick which envelopes are
checked).

Bridge. ``commitSignal`` takes eleven arguments; a ``SignalRecord`` carries some of
them. ``build_chain_commit`` is the only place they are joined, and it checks every
binding the contract will check, so a mismatch fails a test instead of a Sepolia
transaction.
"""

from __future__ import annotations

import pytest
from eth_abi import decode as abi_decode

from agent.executor import compute_code_hash
from schemas.canon import sha256_payload
from verifier import artifacts
from verifier.commitment import COMMIT_SIGNAL_TYPES, signal_hash
from verifier.demo import build
from verifier.ledger import build_chain_commit
from verifier.levels import select_envelopes
from verifier.verify import VerifyConfig, verify


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    return build(tmp_path_factory.mktemp("scale"))


def _verify(scenario, config=None):
    return verify(
        scenario.commitment,
        bundle=scenario.bundle,
        settlement=scenario.settlement,
        data=scenario.data,
        independent=scenario.independent,
        config=config,
    )


# ------------------------------------------------------------------- sampling


def test_full_refetch_is_the_default(scenario) -> None:
    report = _verify(scenario)
    assert report.sampled is False
    assert report.envelopes_total == 4
    assert report.envelopes_checked == 4
    assert report.verdict == "complete"


def test_sampling_reports_how_much_it_checked(scenario) -> None:
    report = _verify(scenario, VerifyConfig(max_envelopes=2))
    assert report.sampled is True
    assert report.envelopes_total == 4
    assert report.envelopes_checked == 2
    assert report.verdict == "complete"
    assert any("probabilistic" in note for note in report.notes)


def test_sampling_is_deterministic_and_keyed_by_the_dataset_root(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    entries = [(entry.path, {"path": entry.path}) for entry in manifest.files]
    envelopes = [(path, payload) for path, payload in entries if path.startswith("envelopes/")]

    first = [path for path, _ in select_envelopes(envelopes, manifest.dataset_root, 2)]
    second = [path for path, _ in select_envelopes(envelopes, manifest.dataset_root, 2)]
    assert first == second

    # The documented rule: order by sha256(dataset_root || path) and take the head.
    expected = [
        path
        for path, _ in sorted(
            envelopes,
            key=lambda item: sha256_payload({"root": manifest.dataset_root, "path": item[0]}),
        )
    ][:2]
    assert first == expected

    # A different committed root draws a different key order; the count and the
    # subset property must still hold regardless of which envelope is picked.
    alternative = [path for path, _ in select_envelopes(envelopes, "0x" + "00" * 32, 2)]
    assert len(alternative) == 2
    assert len(set(alternative)) == 2
    assert set(alternative) <= {path for path, _ in envelopes}


def test_zero_or_oversized_cap_means_everything(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    envelopes = [
        (entry.path, {}) for entry in manifest.files if entry.path.startswith("envelopes/")
    ]
    assert len(select_envelopes(envelopes, manifest.dataset_root, 0)) == len(envelopes)
    assert len(select_envelopes(envelopes, manifest.dataset_root, 10_000)) == len(envelopes)


def test_large_datasets_get_advice_to_sample(monkeypatch, scenario) -> None:
    import verifier.levels as levels

    monkeypatch.setattr(levels, "_UNSAMPLED_WARNING_THRESHOLD", 1)
    report = _verify(scenario)
    assert any("--max-envelopes" in note for note in report.notes)


# -------------------------------------------------------------------- ledger


def test_build_chain_commit_matches_the_record_and_the_manifest(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    commit = build_chain_commit(
        scenario.signal,
        manifest=manifest,
        code_hash=compute_code_hash(),
        horizon_end_block=scenario.commitment.horizon_end_block,
        manifest_uri="ipfs://bafy-demo",
    )

    assert commit.signal_id == scenario.signal.signal_id
    assert commit.dataset_root == manifest.dataset_root
    assert commit.plan_hash == scenario.signal.plan_hash
    assert commit.signal_hash == signal_hash(scenario.signal)
    assert commit.data_chain_id == manifest.chain_id
    assert commit.data_cutoff_block == manifest.cutoff_block
    assert commit.data_cutoff_block_hash == manifest.cutoff_block_hash
    assert commit.entry_block == scenario.signal.entry_block
    assert commit.horizon_end_block > commit.entry_block

    decoded = abi_decode(COMMIT_SIGNAL_TYPES, commit.calldata()[4:])
    assert decoded[0] == bytes.fromhex(commit.signal_id[2:])
    assert decoded[6] == commit.data_cutoff_block
    assert decoded[8] == commit.entry_block
    assert decoded[9] == commit.horizon_end_block
    assert decoded[10] == "ipfs://bafy-demo"


def test_chain_commit_event_has_the_eleven_fields(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    commit = build_chain_commit(
        scenario.signal,
        manifest=manifest,
        code_hash=compute_code_hash(),
        horizon_end_block=scenario.commitment.horizon_end_block,
        manifest_uri="ipfs://x",
    )
    assert len(commit.as_event()) == 11


def test_build_chain_commit_rejects_what_the_contract_would_reject(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    good = {
        "manifest": manifest,
        "code_hash": compute_code_hash(),
        "horizon_end_block": scenario.commitment.horizon_end_block,
        "manifest_uri": "ipfs://x",
    }

    with pytest.raises(ValueError, match="manifest_uri"):
        build_chain_commit(scenario.signal, **{**good, "manifest_uri": ""})

    with pytest.raises(ValueError, match="must follow entry"):
        build_chain_commit(scenario.signal, **{**good, "horizon_end_block": 0})

    with pytest.raises(ValueError, match="code_hash"):
        build_chain_commit(scenario.signal, **{**good, "code_hash": "0x1234"})

    with pytest.raises(ValueError, match="dataset_root"):
        build_chain_commit(
            scenario.signal,
            **{**good, "manifest": manifest.model_copy(update={"dataset_root": "0x" + "00" * 32})},
        )


def test_build_chain_commit_rejects_a_dataset_id_mismatch(scenario) -> None:
    manifest = artifacts.load_manifest(scenario.bundle)
    other = manifest.model_copy(update={"dataset_id": "another-dataset"})
    with pytest.raises(ValueError, match="dataset_id"):
        build_chain_commit(
            scenario.signal,
            manifest=other,
            code_hash=compute_code_hash(),
            horizon_end_block=scenario.commitment.horizon_end_block,
            manifest_uri="ipfs://x",
        )
