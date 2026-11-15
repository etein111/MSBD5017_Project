"""E4 acceptance: the leakage positive control.

Two numbers matter and they mean different things:

* **detection rate** — of the *injected* leaks, how many the verifier caught. It
  must be 1.0, because a verifier that misses a leak it was told about cannot be
  trusted with one it was not told about.
* **false-positive rate** — of the clean control (``delta = 0``), how many were
  flagged. It must be 0.0, because "catches everything" includes catching nothing
  useful.
"""

from __future__ import annotations

from eval.injection import LEAK_DELTAS, run_injection
from verifier.errors import FailureCode


def test_every_injected_leak_is_caught_and_the_control_is_clean(tmp_path) -> None:
    payload = run_injection(tmp_path)

    assert payload["detection_rate"] == 1.0
    assert payload["false_positive_rate"] == 0.0

    dirty = [case for case in payload["cases"] if case["delta_blocks"] > 0]
    assert len(dirty) == len(LEAK_DELTAS) - 1
    for case in dirty:
        assert case["caught"] is True
        assert case["failure_code"] == FailureCode.PIT_VIOLATION.value
        assert case["verdict"] == "failed"

    clean = [case for case in payload["cases"] if case["delta_blocks"] == 0]
    assert len(clean) == 1
    assert clean[0]["verdict"] == "complete"
    assert clean[0]["false_positive"] is False


def test_the_deltas_ladder_is_distinct_and_includes_the_control(tmp_path) -> None:
    payload = run_injection(tmp_path, deltas=(0, 3_600))
    deltas = [case["delta_blocks"] for case in payload["cases"]]
    assert deltas == [0, 3_600]
    assert payload["detection_rate"] == 1.0
