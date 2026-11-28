"""E3 — the cost of discipline: gas, commitment latency, and quality difference.

The claim this experiment supports is narrow and worth stating precisely (plan.md
§B.2 H2): **B and C share the same artifacts**, so the difference between them
should be *cost only*. If B and C differ in hit rate, something went wrong —
either C did not reuse B's production (an experimental error) or the anchoring
path perturbed the run. That is why ``quality_delta`` is computed at all: its
expected value is 0, and a non-zero value is a bug report, not a result.

Latency is reported in **blocks** as the primary unit and seconds as secondary.
Blocks are the chain's own clock and are what L0 checks; wall-clock seconds depend
on when the operator happened to send the transaction.
"""

from __future__ import annotations

from collections.abc import Sequence
from statistics import median
from typing import Any

from eval.records import SignalOutcome
from eval.stats import effect_size, hit_rate, mean_forward_return

__all__ = ["cost_summary", "quality_delta"]


def cost_summary(records: Sequence[SignalOutcome], *, config: str) -> dict[str, Any]:
    gas = [record.gas_used for record in records if record.gas_used is not None]
    latency_blocks = [
        record.latency_blocks for record in records if record.latency_blocks is not None
    ]
    latency_seconds = [
        record.latency_seconds for record in records if record.latency_seconds is not None
    ]
    trials = [record.trial_index for record in records if record.trial_index is not None]

    return {
        "config": config,
        "signals": len(records),
        "gas": {
            "signals_measured": len(gas),
            "total": sum(gas) if gas else 0,
            "per_signal_mean": _mean(gas),
            "per_signal_median": median(gas) if gas else None,
        },
        "latency": {
            "signals_measured": len(latency_blocks),
            "blocks_mean": _mean(latency_blocks),
            "blocks_median": median(latency_blocks) if latency_blocks else None,
            "blocks_max": max(latency_blocks) if latency_blocks else None,
            "seconds_median": median(latency_seconds) if latency_seconds else None,
        },
        "trial_count": max(trials) if trials else None,
        "note": "gas is measured on Sepolia, where it costs nothing; it is a proxy "
        "for mainnet cost, not a cash figure",
    }


def quality_delta(
    baseline: Sequence[SignalOutcome], treatment: Sequence[SignalOutcome], *, name: str
) -> dict[str, Any]:
    """Difference in directional hit rate, with the expected value written down.

    For ``B vs C`` the expectation is exactly 0 (same artifacts). For ``A vs B`` the
    difference mixes the output contract with PIT enforcement — plan.md §B.3 keeps
    that confusion visible rather than pretending A' exists.
    """
    base_hits = [record.hit for record in baseline if record.hit is not None]
    treat_hits = [record.hit for record in treatment if record.hit is not None]
    base_rate = hit_rate(base_hits)
    treat_rate = hit_rate(treat_hits)
    expected_zero = name == "B vs C"

    payload = {
        "comparison": name,
        "baseline_signals": len(baseline),
        "treatment_signals": len(treatment),
        "baseline_hit_rate": base_rate,
        "treatment_hit_rate": treat_rate,
        "delta": treat_rate - base_rate,
        "expected_delta": 0.0 if expected_zero else None,
        "verdict": (
            "pure anchoring comparison: same artifacts, so any delta is a defect"
            if expected_zero
            else "confounded: PIT enforcement and output contract change together "
            "(A' was cut from the 3-week plan)"
        ),
        "baseline_mean_forward_return": str(
            mean_forward_return(
                [r.forward_return for r in baseline if r.forward_return is not None]
            )
        ),
        "treatment_mean_forward_return": str(
            mean_forward_return(
                [r.forward_return for r in treatment if r.forward_return is not None]
            )
        ),
    }
    if base_hits and treat_hits:
        # B and C are *paired*: C reuses B's artifacts, so the same (cutoff, asset)
        # must give the same hit. An independent two-sample bootstrap would put a
        # fake ±27-point interval around a structurally zero difference; the honest
        # interval for a paired identity is [0, 0].
        base_by_key = {
            (r.cutoff_block, r.asset): r.hit for r in baseline if r.hit is not None
        }
        treat_by_key = {
            (r.cutoff_block, r.asset): r.hit for r in treatment if r.hit is not None
        }
        paired = bool(base_by_key) and base_by_key == treat_by_key
        payload["paired"] = paired
        if paired:
            payload["cohens_h"] = 0.0
            payload["delta_ci95"] = [0.0, 0.0]
        else:
            size = effect_size(
                treat_hits,
                base_hits,
                treatment_clusters=[r.day for r in treatment if r.hit is not None],
                control_clusters=[r.day for r in baseline if r.hit is not None],
            )
            payload["cohens_h"] = size["cohens_h"]
            payload["delta_ci95"] = size["delta_ci95"]
    else:
        payload["paired"] = False
        payload["cohens_h"] = None
        payload["delta_ci95"] = None
    return payload


def _mean(values: Sequence[int | float]) -> float | None:
    if not values:
        return None
    return float(sum(values)) / len(values)
