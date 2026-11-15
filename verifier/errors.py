"""Failure taxonomy for the four-level verifier.

Every way a verification can fail maps to exactly one code from this closed set
(plan.md §C.6, "失败分类学"). The set is closed on purpose: a report that can
invent a new failure string cannot be aggregated, and the E1 funnel
("committed → manifest_ok → data_match → timing_ok → replay_ok → signal_match")
needs buckets that do not move between runs.

Three rules that make the taxonomy useful rather than decorative:

1. **A code names the *cause*, not the symptom.** ``PROVIDER_DIVERGENCE`` exists
   so that "the two RPCs disagree" is never reported as tampering; conflating
   the two is the single most likely way this project could mis-state its own
   result (plan.md §G R8).
2. **Infrastructure failures are separate from integrity failures.**
   ``DATA_UNAVAILABLE``/``MISSING_MANIFEST`` say "we could not check", not "the
   check failed". The report counts them apart and the E1 rate is computed over
   *checkable* signals.
3. **The code implies the level at which verification stopped**, so a failure
   distribution can be read as a funnel without cross-referencing prose.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class FailureCode(StrEnum):
    """The ten failure classes. Values are the strings written into reports."""

    MISSING_MANIFEST = "MISSING_MANIFEST"
    HASH_MISMATCH = "HASH_MISMATCH"
    BLOCK_ORDER_INVALID = "BLOCK_ORDER_INVALID"
    NOT_FINALIZED = "NOT_FINALIZED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    PROVIDER_DIVERGENCE = "PROVIDER_DIVERGENCE"
    CODE_VERSION_UNKNOWN = "CODE_VERSION_UNKNOWN"
    PIPELINE_REPLAY_FAILED = "PIPELINE_REPLAY_FAILED"
    SIGNAL_MISMATCH = "SIGNAL_MISMATCH"
    PIT_VIOLATION = "PIT_VIOLATION"


#: Which level a code belongs to. ``PIT_VIOLATION`` can surface at L0 (a manifest
#: whose cutoff is after its commit) or L1 (an envelope read past the cutoff); it
#: is listed at L1 because the envelope-level check is the one that matters for
#: the leakage positive control.
LEVEL_OF: Final[dict[FailureCode, str]] = {
    FailureCode.MISSING_MANIFEST: "L1",
    FailureCode.HASH_MISMATCH: "L1",
    FailureCode.BLOCK_ORDER_INVALID: "L0",
    FailureCode.NOT_FINALIZED: "L0",
    FailureCode.DATA_UNAVAILABLE: "L1",
    FailureCode.PROVIDER_DIVERGENCE: "L1",
    FailureCode.CODE_VERSION_UNKNOWN: "L2",
    FailureCode.PIPELINE_REPLAY_FAILED: "L2",
    FailureCode.SIGNAL_MISMATCH: "L3",
    FailureCode.PIT_VIOLATION: "L1",
}

DESCRIPTION: Final[dict[FailureCode, str]] = {
    FailureCode.MISSING_MANIFEST: "manifest URI unreachable or an artifact is absent",
    FailureCode.HASH_MISMATCH: "re-fetched content does not match the committed digest",
    FailureCode.BLOCK_ORDER_INVALID: (
        "cutoff >= entry, entry >= horizon end, or commit after horizon end"
    ),
    FailureCode.NOT_FINALIZED: "the cutoff block was not final when the signal was committed",
    FailureCode.DATA_UNAVAILABLE: "the provider cannot serve the requested height",
    FailureCode.PROVIDER_DIVERGENCE: "two providers disagree; not by itself evidence of tampering",
    FailureCode.CODE_VERSION_UNKNOWN: "no executor source is available for the committed codeHash",
    FailureCode.PIPELINE_REPLAY_FAILED: "the deterministic executor could not reproduce the signal",
    FailureCode.SIGNAL_MISMATCH: "the replayed or hashed signal disagrees with the commitment",
    FailureCode.PIT_VIOLATION: "an artifact read data from after its declared cutoff",
}


class VerifierError(Exception):
    """Base class for verifier failures that are not per-signal verdicts."""


class MissingArtifact(VerifierError):
    """A required file or URI is absent. Mapped to ``MISSING_MANIFEST``."""

    def __init__(self, what: str, where: str = "") -> None:
        self.what = what
        self.where = where
        super().__init__(f"missing {what}" + (f" at {where}" if where else ""))


__all__ = [
    "DESCRIPTION",
    "LEVEL_OF",
    "FailureCode",
    "MissingArtifact",
    "VerifierError",
]
