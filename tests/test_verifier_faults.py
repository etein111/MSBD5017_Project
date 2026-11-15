"""C6 acceptance: every documented failure class is detected, precisely.

The matrix below is the whole point of the fault set. Each row is a bundle that
would verify completely were it not for one mutation, so a red result can only come
from the mutation — and the *code* and *level* must match the taxonomy, because a
report that names the wrong cause is worse than no report.
"""

from __future__ import annotations

import pytest

from verifier.errors import FailureCode
from verifier.faults import FAULTS, inject
from verifier.verify import verify


def test_the_fault_set_covers_the_whole_taxonomy() -> None:
    assert {code for code, _, _ in FAULTS.values()} == set(FailureCode)


def test_the_fault_set_has_one_case_per_code() -> None:
    codes = [code for code, _, _ in FAULTS.values()]
    assert len(codes) == len(set(codes)) == len(FailureCode)


@pytest.mark.parametrize("name", sorted(FAULTS))
def test_fault_is_detected_with_the_right_code_and_level(name: str, tmp_path) -> None:
    expected, expected_level, description = FAULTS[name]
    case = inject(name, tmp_path)
    report = verify(
        case.commitment,
        bundle=case.bundle,
        settlement=case.settlement,
        data=case.data,
        independent=case.independent,
    )

    assert report.failure_code == expected, (
        f"{name} ({description}) produced {report.failure_code} "
        f"at {report.first_failure.level if report.first_failure else 'no level'}: "
        f"{report.first_failure.detail if report.first_failure else ''}"
    )
    assert report.first_failure is not None
    assert report.first_failure.level == expected_level
    assert report.verdict in ("failed", "partial")


@pytest.mark.parametrize(
    "name",
    ["PROVIDER_DIVERGENCE", "DATA_UNAVAILABLE", "MISSING_MANIFEST"],
)
def test_infrastructure_failures_are_not_counted_as_detections(name: str, tmp_path) -> None:
    """A missing RPC is "we could not check", not "the operator cheated" (plan.md §C.6)."""
    case = inject(name, tmp_path)
    report = verify(
        case.commitment,
        bundle=case.bundle,
        settlement=case.settlement,
        data=case.data,
        independent=case.independent,
    )
    assert report.checkable is False
