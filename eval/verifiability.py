"""E1 — verifiability: the funnel and the three rates.

plan.md §C.6 defines three rates, and the distinction between them is the actual
finding, not bookkeeping:

``V_commit``
    Signals whose commitment landed before their horizon ended. For config A this
    is structurally 0 — there is no commitment — which is why A cannot be scored
    with the same rate as B/C (the "A is always 0" problem in plan.md §A.2 #8).

``V_partial``
    Of the committed signals, the share that passed L0 *and* L1: the timeline is
    legal and the committed dataset is the chain's history.

``V_complete``
    Of the committed signals, the share that also replayed (L2) and matched the
    record (L3).

``V_posthoc(A)``
    The share of A's signals that could be reconstructed *after* the fact. A has no
    commitment to check, so this can only come from mapping A's free text back onto
    a `SignalPlan` — the A8 expressiveness exercise, which the 3-week plan cuts. It
    is therefore reported as ``null`` with an explicit note rather than estimated.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Any

from eval.records import SignalOutcome

__all__ = ["verifiability"]


def verifiability(
    records: Sequence[SignalOutcome],
    *,
    config: str,
    posthoc: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """The E1 numbers for one configuration.

    ``posthoc`` is ``(reconstructable, total)`` for config A when A8 was run;
    ``None`` means "not measured", which is printed as such.
    """
    total = len(records)
    committed = [record for record in records if record.signal_id and record.committed_at_block]

    committed_in_time = [
        record
        for record in committed
        if record.committed_at_block is not None
        and record.committed_at_block < record.entry_block + record.horizon_blocks
    ]
    partial = [record for record in committed if record.verdict in ("partial", "complete")]
    complete = [record for record in committed if record.verdict == "complete"]

    failures = Counter(record.failure_code for record in records if record.failure_code)
    unverified = [
        record for record in committed if not record.verdict
    ]  # committed but never verified

    return {
        "config": config,
        "signals": total,
        "committed": len(committed),
        "committed_in_time": len(committed_in_time),
        "v_commit": _rate(len(committed_in_time), total),
        "v_partial": _rate(len(partial), len(committed)),
        "v_complete": _rate(len(complete), len(committed)),
        "v_posthoc": None if posthoc is None else _rate(posthoc[0], posthoc[1]),
        "posthoc_note": (
            "not measured: A has no commitment, and mapping free text back onto a "
            "SignalPlan is A8, which the 3-week plan cuts"
            if posthoc is None
            else "measured by manual mapping of A's signals onto SignalPlan (A8)"
        ),
        "funnel": {
            "signals": total,
            "committed": len(committed),
            "l0_l1_passed": len(partial),
            "l0_l3_passed": len(complete),
        },
        "failures": dict(sorted(failures.items())),
        "committed_but_unverified": len(unverified),
    }


def _rate(numerator: int, denominator: int) -> float:
    return float(numerator) / float(denominator) if denominator else 0.0
