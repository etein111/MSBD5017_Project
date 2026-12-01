"""Orchestration: one call, one report.

The order is fixed and deliberately pessimistic — manifest, then L0, then L1,
then L2, then L3. A level runs only if every earlier level passed, because the
report's job is to say *how deep the evidence goes*, not to produce four
independent opinions: an L3 "pass" on a signal whose dataset was never checked
would be noise in the funnel.

Nothing here mutates anything, nothing here needs credentials, and nothing here
reads the operator's private state. Inputs are: a commitment (from the chain), a
published bundle, and two chain readers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent.executor import EXECUTOR_VERSION, compute_code_hash

from . import artifacts
from .artifacts import InvalidArtifact
from .chain import ChainReader
from .errors import FailureCode, MissingArtifact
from .levels import (
    DEFAULT_HORIZON_BOUNDS,
    check_data_integrity,
    check_pipeline,
    check_signal,
    check_temporal,
    cross_check_note,
)
from .store import Bundle
from .types import (
    DEFAULT_FINALITY_DEPTH,
    Check,
    Commitment,
    LevelResult,
    VerificationReport,
)

__all__ = ["VERIFIER_VERSION", "VerifyConfig", "verify", "verify_many"]

VERIFIER_VERSION = "verifier/1.0"


@dataclass(frozen=True)
class VerifyConfig:
    """Policy knobs. None of them change what is *checked*, only how strictly."""

    finality_depth: int = DEFAULT_FINALITY_DEPTH
    horizon_bounds: tuple[int, int] = DEFAULT_HORIZON_BOUNDS
    executor_version: str = EXECUTOR_VERSION
    #: Digest of the executor sources shipped with *this* verifier. A commitment
    #: naming any other digest is refused rather than replayed with today's code.
    local_code_hash: str = ""
    #: Cap on how many envelopes L1 re-fetches. ``0`` = every envelope, which is
    #: the only setting that yields a proof; a real window here has ~55,000
    #: envelopes, so large runs must choose a sample size and report it.
    max_envelopes: int = 0

    def code_hash(self) -> str:
        return self.local_code_hash or compute_code_hash(self.executor_version)


def verify(
    commitment: Commitment,
    *,
    bundle: Bundle,
    settlement: ChainReader,
    data: ChainReader,
    independent: ChainReader,
    config: VerifyConfig | None = None,
    cache: dict[Any, Any] | None = None,
) -> VerificationReport:
    """Run the ladder for one signal and return the report.

    ``cache`` is shared across a batch so repeated block headers are fetched once;
    it only ever holds immutable answers (a header for a pinned height), so sharing
    it cannot change a verdict.
    """
    cfg = config or VerifyConfig()
    chain_notes = cross_check_note(data, independent)
    notes: list[str] = [
        # Direction 1 of the improvement plan: say what a verdict is, in every
        # report, before anyone reads it as a quality score.
        "this verdict attests byte integrity and replayability only; it is not "
        "evidence of strategy quality, profitability, or freedom from p-hacking",
        f"providers: data={chain_notes['provider_a']}, "
        f"independent={chain_notes['provider_b']}, "
        f"independent={chain_notes['independent']}",
        "the manifest's own bytes are not committed on-chain; every field that matters is "
        "either recomputed (dataset_root) or cross-checked against the chain (cutoff hash)",
    ]
    if chain_notes.get("same_capture") == "true":
        notes.append(
            "both providers replay the same recording: the two-source code path is exercised, "
            "but this is not independent evidence -- C7 must be run with two live RPC endpoints"
        )

    report = VerificationReport(
        signal_id=commitment.signal_id,
        chain_id=data.chain_id,
        commitment=commitment,
        finality_depth=cfg.finality_depth,
        notes=tuple(notes),
        verifier_version=VERIFIER_VERSION,
    )

    # ------------------------------------------------------------- manifest
    try:
        manifest = artifacts.load_manifest(bundle)
    except (MissingArtifact, InvalidArtifact) as exc:
        report.levels["L1"] = LevelResult(
            level="L1",
            checks=(Check("l1.manifest_present", False, FailureCode.MISSING_MANIFEST, str(exc)),),
            code=FailureCode.MISSING_MANIFEST,
            detail=str(exc),
        )
        return report

    # -------------------------------------------------------------------- L0
    report.levels["L0"] = check_temporal(
        commitment,
        settlement=settlement,
        data=data,
        manifest=manifest,
        finality_depth=cfg.finality_depth,
        horizon_bounds=cfg.horizon_bounds,
    )
    if not report.levels["L0"].ok:
        return report

    # -------------------------------------------------------------------- L1
    l1, integrity = check_data_integrity(
        commitment,
        manifest=manifest,
        bundle=bundle,
        data=data,
        independent=independent,
        max_envelopes=cfg.max_envelopes,
        cache=cache,
    )
    report.levels["L1"] = l1
    report.envelopes_total = integrity.envelopes_total
    report.envelopes_checked = integrity.envelopes_checked
    report.files_checked = integrity.files_checked
    report.sampled = integrity.sampled
    if integrity.advice:
        report.notes = (*report.notes, integrity.advice)
    if integrity.sampled:
        report.notes = (
            *report.notes,
            f"L1 re-fetched {integrity.envelopes_checked} of {integrity.envelopes_total} "
            f"envelopes: a deterministic sample, so L1 is probabilistic, not a proof",
        )
    if not l1.ok:
        return report

    # -------------------------------------------------------------------- L2
    try:
        plan = artifacts.load_plan(bundle)
        table = artifacts.load_table(bundle)
    except (MissingArtifact, InvalidArtifact) as exc:
        report.levels["L2"] = LevelResult(
            level="L2",
            checks=(Check("l2.artifacts_present", False, FailureCode.MISSING_MANIFEST, str(exc)),),
            code=FailureCode.MISSING_MANIFEST,
            detail=str(exc),
        )
        return report

    report.table_source = f"bundle:{bundle.table_path}"
    report.code_hash_source = f"local executor {cfg.executor_version}"
    l2, replay = check_pipeline(
        commitment,
        plan=plan,
        table=table,
        executor_version=cfg.executor_version,
        local_code_hash=cfg.code_hash(),
    )
    report.levels["L2"] = l2
    if not l2.ok or replay is None:
        return report

    # -------------------------------------------------------------------- L3
    try:
        signal = artifacts.load_signal(bundle)
    except (MissingArtifact, InvalidArtifact) as exc:
        report.levels["L3"] = LevelResult(
            level="L3",
            checks=(Check("l3.signal_present", False, FailureCode.MISSING_MANIFEST, str(exc)),),
            code=FailureCode.MISSING_MANIFEST,
            detail=str(exc),
        )
        return report

    report.levels["L3"] = check_signal(
        commitment, plan=plan, signal=signal, replay=replay
    )
    return report


def verify_many(
    commitments: list[Commitment],
    *,
    bundle_for: Any,
    settlement: ChainReader,
    data: ChainReader,
    independent: ChainReader,
    config: VerifyConfig | None = None,
) -> list[VerificationReport]:
    """Verify a batch. ``bundle_for(commitment) -> Bundle`` maps each signal to its bundle."""
    cache: dict[Any, Any] = {}
    return [
        verify(
            commitment,
            bundle=bundle_for(commitment),
            settlement=settlement,
            data=data,
            independent=independent,
            config=config,
            cache=cache,
        )
        for commitment in commitments
    ]
