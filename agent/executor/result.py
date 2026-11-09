"""The executor's output — a decision, not a signed record.

**G4 revision (2026-11-09).** Gate 0 froze
``execute(plan, metrics, version) -> SignalRecord``. That signature cannot be
implemented purely: ``SignalRecord`` requires ``dataset_id``, ``dataset_root``,
``entry_block`` and ``signal_timestamp``, and none of them is a function of
``(plan, metrics)``:

* ``dataset_root`` belongs to the ``DatasetManifest``;
* ``entry_block`` is the block the trade would land on — per L0 it is
  ``>= cutoff`` and is chosen by the runner, so it is a *future* value relative
  to the table;
* ``signal_timestamp`` is observation metadata; deriving it from a clock inside
  a pure function is exactly what the purity gate forbids.

So the contract is split in two (recorded in ``docs/impl_log.md`` §5.6):

* ``execute`` computes an ``ExecutionResult`` — the decision-bearing values, all
  reproducible from ``(plan, metrics, version)``;
* ``build_signal_record`` attaches dataset identity and the entry block, and is
  the only place ``signal_id`` is derived.

C5 replays the decision and compares it with the committed record; it does not
recompute dataset identity, which L1 already attests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

from schemas.plan import Direction
from schemas.signal import Evidence

Status = Literal["OK", "DATA_INCOMPLETE"]

_HEX = re.compile(r"^0x[0-9a-f]{64}$")


class ExecutorError(ValueError):
    """The plan and the table cannot be executed together (a config error).

    Distinct from ``DATA_INCOMPLETE`` (A2's ``DataIncomplete``): the latter says
    the market data cannot support the number, this says the *inputs are wrong*
    — a mismatched asset/cutoff, a column the table does not have, a window that
    is not a whole number of samples. The verifier maps this to
    ``PIPELINE_REPLAY_FAILED``; it must never be silently turned into HOLD.
    """


@dataclass(frozen=True)
class ExecutionResult:
    """Deterministic output of ``execute``.

    ``confidence`` and ``evidence[].value`` are floats on purpose: they are
    report-facing and are **excluded from every hash** (schemas/signal.py makes
    the same choice). Everything used to derive ``signal_id`` is an integer or a
    string.
    """

    status: Status
    direction: Direction
    confidence: float
    evidence: tuple[Evidence, ...] = ()
    asset: str = ""
    horizon_blocks: int = 0
    cutoff_block: int = 0
    plan_hash: str = ""
    executor_version: str = ""
    detail: str = ""

    def __post_init__(self) -> None:
        if self.status not in ("OK", "DATA_INCOMPLETE"):
            raise ExecutorError(f"unknown status {self.status!r}")
        if not 0.0 <= self.confidence <= 1.0:
            raise ExecutorError(f"confidence {self.confidence} outside [0, 1]")
        if self.status == "DATA_INCOMPLETE" and self.direction is not Direction.HOLD:
            raise ExecutorError("DATA_INCOMPLETE must resolve to HOLD")
        if not _HEX.match(self.plan_hash):
            raise ExecutorError(f"bad plan_hash {self.plan_hash!r}")
        if not self.asset:
            raise ExecutorError("asset must be non-empty")
        if self.cutoff_block < 0:
            raise ExecutorError("cutoff_block must be >= 0")
        if not self.executor_version:
            raise ExecutorError("executor_version must be non-empty")

    @property
    def triggered(self) -> bool:
        return self.status == "OK" and self.direction is not Direction.HOLD

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready payload. Floats here are report-facing, never hashed."""
        return {
            "status": self.status,
            "direction": self.direction.value,
            "confidence": self.confidence,
            "evidence": [
                {"feature": e.feature, "value": e.value, "unit": e.unit} for e in self.evidence
            ],
            "asset": self.asset,
            "horizon_blocks": self.horizon_blocks,
            "cutoff_block": self.cutoff_block,
            "plan_hash": self.plan_hash,
            "executor_version": self.executor_version,
            "detail": self.detail,
        }


__all__ = ["ExecutionResult", "ExecutorError", "Status"]
