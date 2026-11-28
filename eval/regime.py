"""Regime conditioning for signal results.

The reviewers asked for stratification by market regime. The one rule that keeps
this honest is *whose* regime: the label must come from the market's own state
(volume z-score and price momentum at the cutoff), never from the template the
model chose — stratifying by the model's own choice would be circular.

The thresholds mirror ``scripts/agent_rigor.py`` so the eval side and the
agent-side rigor report cannot disagree about what "volatile" means.

The module is deliberately a thin summary over already-produced
``SignalOutcome`` records: it does not rebuild metrics, so it needs no dataset.
Callers pass either a ``{run_id: regime}`` mapping or a callable.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from eval.records import SignalOutcome
from eval.stats import hit_rate, mean_forward_return

__all__ = ["REGIMES", "classify_market", "regime_summary"]

REGIMES: tuple[str, ...] = ("quiet", "normal", "volatile")

#: ``quiet``: low volume and little movement; ``volatile``: high volume or a large
#: move. Anything else is ``normal``. Same numbers as ``scripts/agent_rigor.py``.
QUIET_VOLUME_Z = -0.5
QUIET_MOMENTUM = 0.005
VOLATILE_VOLUME_Z = 1.0
VOLATILE_MOMENTUM = 0.02


def classify_market(volume_z: float, momentum: float) -> str:
    """One regime label from the market's own state at the cutoff.

    ``momentum`` is signed in the metrics table; the threshold uses its magnitude,
    because a large fall is as volatile as a large rise.
    """
    move = abs(momentum)
    if volume_z < QUIET_VOLUME_Z and move < QUIET_MOMENTUM:
        return "quiet"
    if volume_z > VOLATILE_VOLUME_Z or move > VOLATILE_MOMENTUM:
        return "volatile"
    return "normal"


def regime_summary(
    records: Sequence[SignalOutcome],
    regimes: Mapping[str, str] | Callable[[SignalOutcome], str],
    *,
    windows: Sequence[str] = ("IS", "OOS"),
) -> dict[str, Any]:
    """Counts, hit rates and mean returns per regime and window.

    ``records`` without a label are counted as ``unclassified`` rather than
    dropped: a stratum that silently shrinks is how a small sample starts looking
    cleaner than it is.
    """

    def label_of(record: SignalOutcome) -> str:
        if callable(regimes):
            return str(regimes(record))
        return str(regimes.get(record.run_id, "unclassified"))

    summary: dict[str, Any] = {
        "schema_version": "regime-summary/1.0",
        "windows": list(windows),
        "labels_from": "market state at the cutoff, not the model's template",
        "regimes": {},
        "unclassified": 0,
    }
    for regime in REGIMES:
        summary["regimes"][regime] = {
            window: _window(records, label_of, regime, window) for window in windows
        }
    summary["unclassified"] = sum(1 for record in records if label_of(record) not in REGIMES)
    return summary


def _window(
    records: Sequence[SignalOutcome],
    label_of: Callable[[SignalOutcome], str],
    regime: str,
    window: str,
) -> dict[str, Any]:
    subset = [
        record for record in records if record.window == window and label_of(record) == regime
    ]
    hits = [record.hit for record in subset if record.hit is not None]
    returns = [record.forward_return for record in subset if record.forward_return is not None]
    return {
        "signals": len(subset),
        "directional": len(hits),
        "abstentions": len(subset) - len(hits),
        "hit_rate": hit_rate(hits),
        "mean_forward_return": str(mean_forward_return(returns)) if returns else None,
    }
