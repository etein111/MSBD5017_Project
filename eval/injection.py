"""E4 — the leakage positive control, and the only causal evidence in the project.

The design point (plan.md §B.2 H4, ADR-7). Reporting an IS/OOS gap cannot
distinguish leakage from overfitting. Reporting "our verifier passed everything"
cannot distinguish a working verifier from a vacuous one. So we build a run that is
*known* to be dirty — a bundle whose declared cutoff is unchanged but which
contains one envelope read after that cutoff, fully committed and internally
consistent — and measure whether the verifier catches it.

``delta = 0`` is the false-positive control: no leak, and the verdict must stay
``complete``. Without it, "detected 100%" would be compatible with "rejects
everything".

The plan's level list was ``{0, 3600, 21600, 7200*3}``, where the last two are the
same number; the ladder below keeps four **distinct** levels so the result is a
gradient rather than a duplicate.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from verifier.demo import CUTOFF_BLOCK, build
from verifier.errors import FailureCode
from verifier.verify import verify

__all__ = ["LEAK_DELTAS", "run_injection"]

#: Blocks past the cutoff at which a leaked read is injected. 3600 ≈ 12 h,
#: 21600 ≈ 3 days, 43200 ≈ 6 days; the two smaller levels are the interesting ones
#: because a leak of only one window is still a leak.
LEAK_DELTAS: tuple[int, ...] = (0, 3_600, 21_600, 43_200)


def run_injection(root: Path | str, *, deltas: tuple[int, ...] = LEAK_DELTAS) -> dict[str, Any]:
    """Inject one after-cutoff read per level and record whether L1 catches it."""
    base = Path(root)
    cases: list[dict[str, Any]] = []

    for delta in deltas:
        target = base / f"delta-{delta}"
        scenario = build(target, leak_block=None if delta == 0 else CUTOFF_BLOCK + delta)
        report = verify(
            scenario.commitment,
            bundle=scenario.bundle,
            settlement=scenario.settlement,
            data=scenario.data,
            independent=scenario.independent,
        )
        code = report.failure_code.value if report.failure_code else None
        caught = code == FailureCode.PIT_VIOLATION.value
        cases.append(
            {
                "delta_blocks": delta,
                "expected": "clean" if delta == 0 else "PIT_VIOLATION",
                "verdict": report.verdict,
                "failure_code": code,
                "caught": caught if delta else None,
                "false_positive": (code is not None) if delta == 0 else None,
                "detail": report.first_failure.detail if report.first_failure else "",
            }
        )

    dirty = [case for case in cases if case["delta_blocks"] > 0]
    detected = [case for case in dirty if case["caught"]]
    clean = [case for case in cases if case["delta_blocks"] == 0]

    return {
        "schema_version": "e4-injection/1.0",
        "deltas": list(deltas),
        "cases": cases,
        "detection_rate": (len(detected) / len(dirty)) if dirty else 0.0,
        "false_positive_rate": (
            sum(1 for case in clean if case["false_positive"]) / len(clean) if clean else 0.0
        ),
        "claim": (
            "the verifier catches an after-cutoff read at every injected level, and "
            "does not flag the clean control"
        ),
    }
