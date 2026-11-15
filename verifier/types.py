"""Value objects shared by the verifier, the indexer and the evaluation harness.

Nothing here touches the network or the chain. A ``Commitment`` is the on-chain
record as decoded from one ``SignalCommitted`` log; a ``VerificationReport`` is
the verdict on one signal. Both serialise to plain JSON so a report can be
archived, diffed and re-aggregated without re-running anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from .errors import LEVEL_OF, FailureCode

#: Block depths after which a height is treated as final. 2 epochs on Ethereum
#: PoS (2 * 32 blocks); the value is a policy parameter, not a chain constant, so
#: it is written into every report instead of being assumed.
DEFAULT_FINALITY_DEPTH = 64

Verdict = Literal["complete", "partial", "failed"]


@dataclass(frozen=True)
class BlockHeader:
    """The only part of a block the verifier needs."""

    chain_id: int
    number: int
    hash: str
    timestamp: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "chain_id": self.chain_id,
            "number": self.number,
            "hash": self.hash,
            "timestamp": self.timestamp,
        }


@dataclass(frozen=True)
class Commitment:
    """One decoded ``SignalCommitted`` event, plus the block that carried it.

    ``committed_at_block`` / ``committed_at_timestamp`` come from the log's own
    block header, not from the event payload: the chain's timestamp is the clock
    the whole argument rests on, so it must not be supplied by the operator.
    """

    signal_id: str
    agent: str
    dataset_root: str
    plan_hash: str
    signal_hash: str
    code_hash: str
    data_chain_id: int
    data_cutoff_block: int
    data_cutoff_block_hash: str
    entry_block: int
    horizon_end_block: int
    trial_index: int
    manifest_uri: str
    committed_at_block: int
    committed_at_timestamp: int
    tx_hash: str = ""
    log_index: int = 0

    @property
    def horizon_blocks(self) -> int:
        return self.horizon_end_block - self.entry_block

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "agent": self.agent,
            "dataset_root": self.dataset_root,
            "plan_hash": self.plan_hash,
            "signal_hash": self.signal_hash,
            "code_hash": self.code_hash,
            "data_chain_id": self.data_chain_id,
            "data_cutoff_block": self.data_cutoff_block,
            "data_cutoff_block_hash": self.data_cutoff_block_hash,
            "entry_block": self.entry_block,
            "horizon_end_block": self.horizon_end_block,
            "trial_index": self.trial_index,
            "manifest_uri": self.manifest_uri,
            "committed_at_block": self.committed_at_block,
            "committed_at_timestamp": self.committed_at_timestamp,
            "tx_hash": self.tx_hash,
            "log_index": self.log_index,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Commitment:
        required = (
            "signal_id",
            "agent",
            "dataset_root",
            "plan_hash",
            "signal_hash",
            "code_hash",
            "data_chain_id",
            "data_cutoff_block",
            "data_cutoff_block_hash",
            "entry_block",
            "horizon_end_block",
            "trial_index",
            "manifest_uri",
            "committed_at_block",
            "committed_at_timestamp",
        )
        missing = [name for name in required if name not in payload]
        if missing:
            raise ValueError(f"commitment is missing {missing}")
        return cls(
            **{name: payload[name] for name in required},
            tx_hash=str(payload.get("tx_hash", "")),
            log_index=int(payload.get("log_index", 0)),
        )


@dataclass(frozen=True)
class Check:
    """One named assertion inside a level.

    ``code`` carries the failure class this assertion maps to; it is required to
    be ``None`` exactly when the assertion passed. Keeping the code on the check
    (rather than in a parallel table) means an assertion and its failure class
    are read and edited together.
    """

    name: str
    ok: bool
    code: FailureCode | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if self.ok and self.code is not None:
            raise ValueError(f"passing check {self.name!r} carries a failure code")
        if not self.ok and self.code is None:
            raise ValueError(f"failing check {self.name!r} has no failure code")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "ok": self.ok,
            "code": self.code.value if self.code else None,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class LevelResult:
    """Outcome of one level. ``code`` is set only when the level failed."""

    level: str
    checks: tuple[Check, ...]
    code: FailureCode | None = None
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.code is None

    def failed_check(self) -> Check | None:
        for check in self.checks:
            if not check.ok:
                return check
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "ok": self.ok,
            "code": self.code.value if self.code else None,
            "detail": self.detail,
            "checks": [check.to_dict() for check in self.checks],
        }


def level_result(level: str, checks: list[Check]) -> LevelResult:
    """Build a ``LevelResult``; the first failing check decides the code."""
    for check in checks:
        if not check.ok:
            detail = check.detail or check.name
            return LevelResult(
                level=level, checks=tuple(checks), code=check.code, detail=detail
            )
    return LevelResult(level=level, checks=tuple(checks))


@dataclass
class VerificationReport:
    """The verifier's verdict on one signal.

    ``verdict`` follows plan.md §C.6:

    * ``complete`` — L0–L3 all pass (counts toward ``V_complete``);
    * ``partial``  — L0+L1 pass, L2 or L3 failed (counts toward ``V_partial``);
    * ``failed``   — L0 or L1 failed (counts toward neither).

    ``checkable`` is False when the failure was infrastructural (missing
    manifest, RPC unavailable, provider divergence): the signal is neither
    verified nor refuted, and must not be counted as a detection.
    """

    signal_id: str
    chain_id: int
    commitment: Commitment
    levels: dict[str, LevelResult] = field(default_factory=dict)
    finality_depth: int = DEFAULT_FINALITY_DEPTH
    table_source: str = ""
    code_hash_source: str = ""
    notes: tuple[str, ...] = ()
    verifier_version: str = ""
    #: How much of the dataset L1 actually re-fetched. A verdict that checked 200
    #: of 55,000 envelopes and a verdict that checked all of them are different
    #: claims, and the report must not print the same word for both.
    envelopes_total: int = 0
    envelopes_checked: int = 0
    files_checked: int = 0
    sampled: bool = False

    # --------------------------------------------------------------- verdict
    @property
    def first_failure(self) -> LevelResult | None:
        for name in ("L0", "L1", "L2", "L3"):
            result = self.levels.get(name)
            if result is not None and not result.ok:
                return result
        return None

    @property
    def failure_code(self) -> FailureCode | None:
        failure = self.first_failure
        return failure.code if failure is not None else None

    @property
    def verdict(self) -> Verdict:
        failure = self.first_failure
        if failure is None:
            return "complete"
        if LEVEL_OF.get(failure.code, failure.level) == "L0":
            return "failed"
        return "partial" if failure.level in ("L2", "L3") else "failed"

    @property
    def checkable(self) -> bool:
        return self.failure_code not in (
            FailureCode.MISSING_MANIFEST,
            FailureCode.DATA_UNAVAILABLE,
            FailureCode.PROVIDER_DIVERGENCE,
        )

    @property
    def complete(self) -> bool:
        return self.verdict == "complete"

    def passed(self, level: str) -> bool:
        result = self.levels.get(level)
        return result is not None and result.ok

    def to_dict(self) -> dict[str, Any]:
        return {
            "verifier_version": self.verifier_version,
            "signal_id": self.signal_id,
            "chain_id": self.chain_id,
            "verdict": self.verdict,
            "checkable": self.checkable,
            "failure_code": self.failure_code.value if self.failure_code else None,
            "finality_depth": self.finality_depth,
            "table_source": self.table_source,
            "code_hash_source": self.code_hash_source,
            "integrity": {
                "files_checked": self.files_checked,
                "envelopes_total": self.envelopes_total,
                "envelopes_checked": self.envelopes_checked,
                "sampled": self.sampled,
            },
            "commitment": self.commitment.to_dict(),
            "levels": {name: result.to_dict() for name, result in self.levels.items()},
            "notes": list(self.notes),
        }


__all__ = [
    "DEFAULT_FINALITY_DEPTH",
    "BlockHeader",
    "Check",
    "Commitment",
    "LevelResult",
    "Verdict",
    "VerificationReport",
    "level_result",
]
