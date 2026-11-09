"""A4 acceptance: template catalogue, choice schema, plan construction, prompt.

No model is called here. The GPU-side question — does Qwen emit a valid
``PlanChoice`` under guided decoding — is a separate, cheap probe; what this
file guarantees is that *everything downstream of a valid choice* is
deterministic and that an invalid choice cannot become a plan.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from agent.metrics import METRIC_SPECS
from agent.metrics.definitions import WINDOWS
from agent.metrics.table import MetricsTable
from agent.planner import (
    TEMPLATE_IDS,
    TEMPLATES,
    PlanChoice,
    build_messages,
    build_plan,
    catalogue_hash,
    export,
    parse_theta,
    render_catalogue,
    render_metrics,
    template,
)
from schemas.plan import BlockRef, Direction, SignalPlan

BLOCK = BlockRef(chain_id=1, block_number=23_100_000, block_hash="0x" + "ab" * 32)


def _choice(template_id: str = "flow_pressure", **overrides) -> PlanChoice:
    data = {
        "template_id": template_id,
        "direction": "BUY",
        "theta": template(template_id).theta_default,
        "reasoning_text": "test",
    }
    data.update(overrides)
    return PlanChoice(**data)


def _table() -> MetricsTable:
    values = {}
    for name, metric in METRIC_SPECS.items():
        windows = WINDOWS if metric.windowed else (0,)
        for window in windows:
            values[(name, window)] = (1,)
    return MetricsTable(
        asset="WETH",
        as_of_block=23_100_000,
        sample_blocks=(23_100_000,),
        interval=100,
        values=values,
    )


# ------------------------------------------------------------------- catalogue


def test_catalogue_has_seven_unique_templates():
    assert len(TEMPLATES) == 7
    assert len(set(TEMPLATE_IDS)) == len(TEMPLATES)
    for spec in TEMPLATES:
        assert spec.description and spec.title
        assert Decimal(spec.theta_min) < Decimal(spec.theta_max)
        assert Decimal(spec.theta_min) <= Decimal(spec.theta_default) <= Decimal(spec.theta_max)


def test_every_template_only_uses_known_metrics():
    for spec in TEMPLATES:
        for feature in spec.features:
            assert feature.metric in METRIC_SPECS, (spec.id, feature.metric)
            metric = METRIC_SPECS[feature.metric]
            if metric.windowed:
                assert feature.window in WINDOWS, (spec.id, feature.metric, feature.window)
            else:
                assert feature.window == 0, (spec.id, feature.metric, feature.window)


def test_catalogue_hash_is_stable_and_covers_every_template():
    assert catalogue_hash() == catalogue_hash()
    assert len(catalogue_hash()) == 66
    payload = json.dumps(template("flow_pressure").to_dict(), sort_keys=True)
    assert "flow_pressure" in payload


def test_unknown_template_is_rejected():
    with pytest.raises(KeyError, match="unknown template"):
        template("moon_phase")


# ------------------------------------------------------------ choice validation


@pytest.mark.parametrize("template_id", TEMPLATE_IDS)
@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_choice_accepts_every_template_and_direction(template_id, direction):
    choice = _choice(template_id, direction=direction)
    plan = build_plan(choice, asset="WETH", created_at_block=BLOCK, horizon_blocks=7200)
    assert isinstance(plan, SignalPlan)
    assert plan.rule.action.direction is Direction(direction)
    assert plan.asset == "WETH"
    assert plan.created_at_block == BLOCK


def test_unknown_template_id_fails_at_the_schema():
    with pytest.raises(ValidationError):
        PlanChoice(template_id="moon_phase", direction="BUY", theta="1.5")


def test_unknown_field_fails_at_the_schema():
    with pytest.raises(ValidationError):
        PlanChoice(
            template_id="flow_pressure",
            direction="BUY",
            theta="1.5",
            extra_field="nope",
        )


def test_float_threshold_is_not_accepted():
    with pytest.raises(ValidationError):
        PlanChoice(template_id="flow_pressure", direction="BUY", theta=1.5)


@pytest.mark.parametrize("bad", ["abc", "1.5.2", "", "1e-3", "nan"])
def test_non_decimal_threshold_is_rejected(bad):
    with pytest.raises(ValidationError):
        PlanChoice(template_id="flow_pressure", direction="BUY", theta=bad)


def test_unbounded_decimal_expansion_is_rejected():
    """Job 765534: Qwen expanded 0.02 into its binary expansion and looped.

    The grammar must make that unrepresentable, not merely unlikely.
    """
    loop = "0.0200000000000000048828125" + "0000000048828125" * 5
    with pytest.raises(ValidationError):
        PlanChoice(template_id="flow_pressure", direction="BUY", theta=loop)
    # The longest legitimate spelling at these theta ranges still passes.
    assert PlanChoice(template_id="flow_pressure", direction="BUY", theta="0.002").theta == "0.002"


def test_out_of_range_threshold_is_rejected():
    choice = _choice("flow_pressure", theta="9.0")
    with pytest.raises(ValueError, match="outside"):
        build_plan(choice, asset="WETH", created_at_block=BLOCK, horizon_blocks=7200)


def test_threshold_canonicalisation():
    assert parse_theta("flow_pressure", "1.50") == "1.5"
    assert parse_theta("flow_pressure", "1.5000") == "1.5"
    assert parse_theta("trend_follow", "0.010") == "0.01"


# ------------------------------------------------------------------ plan shape


def test_plan_hash_is_invariant_to_threshold_spelling():
    a = build_plan(_choice(theta="1.5"), asset="WETH", created_at_block=BLOCK, horizon_blocks=7200)
    b = build_plan(_choice(theta="1.50"), asset="WETH", created_at_block=BLOCK, horizon_blocks=7200)
    assert a.plan_hash() == b.plan_hash()


def test_reasoning_text_never_reaches_the_hash():
    a = build_plan(
        _choice(reasoning_text="because"), asset="WETH", created_at_block=BLOCK, horizon_blocks=7200
    )
    b = build_plan(
        _choice(reasoning_text="something else entirely"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    assert a.plan_hash() == b.plan_hash()


def test_template_theta_and_direction_change_the_hash():
    base = build_plan(
        _choice("flow_pressure", theta="1.5"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    other_theta = build_plan(
        _choice("flow_pressure", theta="2.0"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    other_direction = build_plan(
        _choice("flow_pressure", theta="1.5", direction="SELL"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    other_template = build_plan(
        _choice("volume_spike", theta="1.5"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    hashes = {base.plan_hash(), other_theta.plan_hash(), other_direction.plan_hash()}
    assert len(hashes) == 3
    # Same threshold, different structure -> different plan.
    assert other_template.plan_hash() != base.plan_hash()


def test_sell_mirrors_the_comparators_and_negates_the_threshold():
    buy = build_plan(
        _choice("trend_follow", theta="0.01"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    sell = build_plan(
        _choice("trend_follow", theta="0.01", direction="SELL"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    assert [c.op for c in buy.rule.conditions] == [">"]
    assert [c.op for c in sell.rule.conditions] == ["<"]
    assert buy.rule.conditions[0].rhs == "0.01"
    assert sell.rule.conditions[0].rhs == "-0.01"


def test_neg_theta_placeholder_and_mirror():
    buy = build_plan(
        _choice("mean_reversion", theta="0.01"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    sell = build_plan(
        _choice("mean_reversion", theta="0.01", direction="SELL"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    assert (buy.rule.conditions[0].op, buy.rule.conditions[0].rhs) == ("<", "-0.01")
    assert (sell.rule.conditions[0].op, sell.rule.conditions[0].rhs) == (">", "0.01")


def test_constants_are_mirrored_too():
    buy = build_plan(
        _choice("liquidity_shock", theta="0.1"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    sell = build_plan(
        _choice("liquidity_shock", theta="0.1", direction="SELL"),
        asset="WETH",
        created_at_block=BLOCK,
        horizon_blocks=7200,
    )
    assert [(c.op, c.rhs) for c in buy.rule.conditions] == [("<", "-0.1"), (">", 1)]
    assert [(c.op, c.rhs) for c in sell.rule.conditions] == [(">", "0.1"), ("<", -1)]


def test_plan_is_reproducible_except_for_the_random_id():
    one = build_plan(_choice(), asset="WETH", created_at_block=BLOCK, horizon_blocks=7200)
    two = build_plan(_choice(), asset="WETH", created_at_block=BLOCK, horizon_blocks=7200)
    assert one.plan_hash() == two.plan_hash()
    assert one.plan_id != two.plan_id  # random, and excluded from the hash


# --------------------------------------------------------------------- prompt


def test_prompt_contains_the_cutoff_and_every_template():
    messages = build_messages(_table())
    assert [m["role"] for m in messages] == ["system", "user"]
    text = "\n".join(m["content"] for m in messages)
    assert "23100000" in text
    for template_id in TEMPLATE_IDS:
        assert template_id in text


def test_prompt_has_no_floats_and_no_live_tags():
    text = "\n".join(m["content"] for m in build_messages(_table()))
    for banned in ("latest", "pending", "1e-", "e-0", "None", "nan"):
        assert banned not in text


def test_prompt_renders_every_windowed_metric_per_window():
    rendered = render_metrics(_table())
    for name, metric in METRIC_SPECS.items():
        if metric.windowed:
            for window in WINDOWS:
                assert f"{name} | {window} |" in rendered
        else:
            assert f"{name} | 0 |" in rendered


def test_catalogue_rendering_matches_the_templates():
    rendered = render_catalogue()
    for spec in TEMPLATES:
        assert spec.id in rendered
        assert spec.theta_min in rendered
        assert spec.theta_max in rendered


# --------------------------------------------------------------------- export


def test_exported_schema_has_the_template_enum(tmp_path):
    path = export(tmp_path)
    schema = json.loads(path.read_text())
    properties = schema["properties"]
    assert sorted(properties["template_id"]["enum"]) == sorted(TEMPLATE_IDS)
    assert properties["direction"]["enum"] == ["BUY", "SELL"]
    assert properties["theta"]["type"] == "string"
    assert "pattern" in properties["theta"]


def test_planner_schema_compiles_under_xgrammar(tmp_path):
    """Same check preflight runs: the schema must build a grammar, not just validate."""
    xgrammar = pytest.importorskip("xgrammar")
    schema = json.loads(export(tmp_path).read_text())
    xgrammar.Grammar.from_json_schema(schema)
