"""Track C evaluation: E1 verifiability, E2 leakage signature, E3 cost, E4 injection.

    from eval import evaluate_replay, run_injection, verifiability

Everything here consumes *files* (run records, verification reports) and produces
JSON. No function in this package talks to a chain or a model: the numbers must be
reproducible from what is checked into the repository.
"""

from eval.cost import cost_summary, quality_delta
from eval.injection import LEAK_DELTAS, run_injection
from eval.leakage import leakage_signature
from eval.outcomes import JsonOracle, MappingOracle, forward_return
from eval.records import SignalOutcome, load_records, load_run_dir
from eval.stats import (
    bootstrap_mean_ci,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    hit_rate,
    normal_ppf,
    sharpe_ratio,
)
from eval.verifiability import verifiability


def evaluate_replay(*args, **kwargs):
    """Lazy import: ``python -m eval.replay`` must not find the module pre-loaded."""
    from eval.replay import evaluate

    return evaluate(*args, **kwargs)


__all__ = [
    "LEAK_DELTAS",
    "JsonOracle",
    "MappingOracle",
    "SignalOutcome",
    "bootstrap_mean_ci",
    "cost_summary",
    "deflated_sharpe_ratio",
    "evaluate_replay",
    "expected_max_sharpe",
    "forward_return",
    "hit_rate",
    "leakage_signature",
    "load_records",
    "load_run_dir",
    "normal_ppf",
    "quality_delta",
    "run_injection",
    "sharpe_ratio",
    "verifiability",
]
