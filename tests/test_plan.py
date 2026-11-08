"""SignalPlan DSL — the constraints that keep the LLM inside a replayable space."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from schemas.plan import MAX_CONDITIONS, MAX_FEATURES, MAX_TRANSFORMS, SignalPlan


def _mutate(plan_dict: dict, **changes) -> dict:
    out = copy.deepcopy(plan_dict)
    out.update(changes)
    return out


def test_valid_plan_round_trips(plan: SignalPlan) -> None:
    assert SignalPlan.model_validate(plan.model_dump(mode="json")) == plan


def test_extra_field_rejected(plan_dict: dict) -> None:
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(_mutate(plan_dict, leverage=10))


def test_forward_reference_rejected(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["transforms"][0]["input"] = "t2"  # t2 is defined later
    with pytest.raises(ValidationError, match="not defined earlier"):
        SignalPlan.model_validate(broken)


def test_unknown_metric_reference_rejected(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["rule"]["conditions"][0]["lhs"] = "t99"
    with pytest.raises(ValidationError, match="not a defined id"):
        SignalPlan.model_validate(broken)


def test_duplicate_id_rejected(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["transforms"][1]["id"] = "t1"
    with pytest.raises(ValidationError, match="duplicate id"):
        SignalPlan.model_validate(broken)


def test_negative_window_rejected(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["features"][0]["window_blocks"] = -1
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(broken)


def test_op_without_required_arg_rejected(plan_dict: dict) -> None:
    """The union makes `window` mandatory for window operators — no Python check."""
    broken = copy.deepcopy(plan_dict)
    del broken["transforms"][0]["window"]
    with pytest.raises(ValidationError, match="Field required"):
        SignalPlan.model_validate(broken)


def test_op_with_spurious_arg_rejected(plan_dict: dict) -> None:
    """A0 regression (F5): `{"op": "ratio", "window": N}` must be unrepresentable."""
    broken = copy.deepcopy(plan_dict)
    broken["transforms"][0]["periods"] = 10  # zscore branch forbids `periods`
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(broken)


def test_unknown_operator_rejected(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["transforms"][0]["op"] = "fft"  # not in the closed set
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(broken)


def test_feature_budget_enforced(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["features"] = [
        {"id": f"f{i}", "metric": "net_flow_usd", "window_blocks": 100}
        for i in range(1, MAX_FEATURES + 2)
    ]
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(broken)


def test_transform_budget_enforced(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["transforms"] = [
        {"id": f"t{i}", "op": "diff", "input": "f1", "periods": 1}
        for i in range(1, MAX_TRANSFORMS + 2)
    ]
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(broken)


def test_condition_budget_enforced(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["rule"]["conditions"] = [
        {"lhs": "t1", "op": ">", "rhs": str(i)} for i in range(MAX_CONDITIONS + 1)
    ]
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(broken)


def test_zero_horizon_rejected(plan_dict: dict) -> None:
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(_mutate(plan_dict, horizon_blocks=0))


def test_plan_hash_ignores_plan_id_and_reasoning(plan_dict: dict) -> None:
    a = SignalPlan.model_validate(plan_dict)
    other = copy.deepcopy(plan_dict)
    other["plan_id"] = "22222222-2222-2222-2222-222222222222"
    other["reasoning_text"] = "completely different prose"
    b = SignalPlan.model_validate(other)
    assert a.plan_hash() == b.plan_hash()


def test_plan_hash_covers_pit_binding(plan_dict: dict) -> None:
    a = SignalPlan.model_validate(plan_dict)
    other = copy.deepcopy(plan_dict)
    other["created_at_block"]["block_number"] += 1
    b = SignalPlan.model_validate(other)
    assert a.plan_hash() != b.plan_hash()


def test_plan_hash_covers_decision_content(plan_dict: dict) -> None:
    a = SignalPlan.model_validate(plan_dict)
    other = copy.deepcopy(plan_dict)
    other["rule"]["conditions"][0]["rhs"] = "1.6"
    b = SignalPlan.model_validate(other)
    assert a.plan_hash() != b.plan_hash()


def test_content_hash_is_block_invariant(plan_dict: dict) -> None:
    a = SignalPlan.model_validate(plan_dict)
    other = copy.deepcopy(plan_dict)
    other["created_at_block"]["block_number"] += 1
    b = SignalPlan.model_validate(other)
    assert a.content_hash() == b.content_hash()
    assert a.plan_hash() != b.plan_hash()


def test_horizon_is_inside_the_hash(plan_dict: dict) -> None:
    a = SignalPlan.model_validate(plan_dict)
    b = SignalPlan.model_validate(_mutate(plan_dict, horizon_blocks=7201))
    assert a.plan_hash() != b.plan_hash()


def test_threshold_decimal_is_canonicalised(plan_dict: dict) -> None:
    """'1.50', '1.5' and '15e-1' are the same threshold and must hash the same."""
    hashes = set()
    for literal in ("1.5", "1.50", "15e-1", "0.15E1"):
        variant = copy.deepcopy(plan_dict)
        variant["rule"]["conditions"][0]["rhs"] = literal
        hashes.add(SignalPlan.model_validate(variant).plan_hash())
    assert len(hashes) == 1


def test_float_threshold_is_rejected(plan_dict: dict) -> None:
    """A JSON float is not accepted, even though it looks harmless (finding F2)."""
    variant = copy.deepcopy(plan_dict)
    variant["rule"]["conditions"][0]["rhs"] = 1.5
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(variant)


def test_non_numeric_rhs_rejected(plan_dict: dict) -> None:
    variant = copy.deepcopy(plan_dict)
    variant["rule"]["conditions"][0]["rhs"] = "high"
    with pytest.raises(ValidationError, match="neither an id"):
        SignalPlan.model_validate(variant)


# --- F5 regression: A0 showed guided decoding accepts any structurally legal
# --- transform, so the op/argument constraint must live in the schema itself.

def test_two_operand_op_rejects_window(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["transforms"].append(
        {"id": "t3", "op": "ratio", "window": 3600, "numerator": "f1", "denominator": "f2"}
    )
    with pytest.raises(ValidationError):
        SignalPlan.model_validate(broken)


def test_two_operand_op_needs_both_operands(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["transforms"].append(
        {"id": "t3", "op": "ratio", "numerator": "f1", "denominator": "f2"}
    )
    plan = SignalPlan.model_validate(broken)
    assert plan.transforms[-1].op == "ratio"

    broken["transforms"][-1].pop("denominator")
    with pytest.raises(ValidationError, match="Field required"):
        SignalPlan.model_validate(broken)


def test_ratio_forward_reference_rejected(plan_dict: dict) -> None:
    broken = copy.deepcopy(plan_dict)
    broken["transforms"].append(
        {"id": "t3", "op": "ratio", "numerator": "f1", "denominator": "t9"}
    )
    with pytest.raises(ValidationError, match="not defined earlier"):
        SignalPlan.model_validate(broken)


def test_schema_version_is_v1_1() -> None:
    from schemas.plan import SCHEMA_VERSION

    assert SCHEMA_VERSION == "signal-plan/1.1"
