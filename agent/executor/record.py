"""Attach dataset identity to a decision and derive ``signal_id``.

This is the second half of the G4 revision (see ``result.py``). It is pure:
every value that a clock, a network or a manifest would normally supply is a
parameter. ``entry_block`` must be ``>=`` the cutoff (the record's own validator
also enforces it) — trading on data the decision could see is the one thing the
PIT argument cannot survive.

``signal_timestamp`` is observation metadata carried verbatim. The caller reads
it from the chain header (deterministic for a given block), never from a clock;
this module deliberately cannot do that itself because ``datetime`` is on the
purity gate's forbidden-import list.
"""

from __future__ import annotations

import re

from schemas.canon import signal_id
from schemas.plan import SignalPlan
from schemas.signal import SignalRecord

from .result import ExecutionResult, ExecutorError

_HEX = re.compile(r"^0x[0-9a-f]{64}$")


def build_signal_record(
    result: ExecutionResult,
    plan: SignalPlan,
    *,
    dataset_id: str,
    dataset_root: str,
    entry_block: int,
    signal_timestamp: str,
) -> SignalRecord:
    """Assemble the committed record from a decision plus dataset identity."""
    if result.plan_hash != plan.plan_hash():
        raise ExecutorError("result does not belong to this plan (plan_hash mismatch)")
    if result.asset != plan.asset or result.horizon_blocks != plan.horizon_blocks:
        raise ExecutorError("result/plan disagree on asset or horizon")
    if not dataset_id:
        raise ExecutorError("dataset_id must be non-empty")
    if not _HEX.match(dataset_root):
        raise ExecutorError(f"bad dataset_root {dataset_root!r}")
    if entry_block < result.cutoff_block:
        raise ExecutorError(f"entry_block {entry_block} precedes cutoff {result.cutoff_block}")
    if not signal_timestamp:
        raise ExecutorError("signal_timestamp must be non-empty")

    identifier = signal_id(
        plan_hash=result.plan_hash,
        dataset_root_hash=dataset_root,
        asset=result.asset,
        direction=result.direction.value,
        entry_block=entry_block,
    )
    return SignalRecord(
        signal_id=identifier,
        asset=result.asset,
        direction=result.direction,
        horizon_blocks=result.horizon_blocks,
        confidence=result.confidence,
        evidence=list(result.evidence),
        dataset_id=dataset_id,
        cutoff_block=result.cutoff_block,
        entry_block=entry_block,
        signal_timestamp=signal_timestamp,
        plan_hash=result.plan_hash,
        dataset_root=dataset_root,
        executor_version=result.executor_version,
    )


__all__ = ["build_signal_record"]
