"""The reviewer-suggested extensions: code review, a callable CLI, agent tuning."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

from agent.planner import PlanChoice, build_plan
from agent.planner.codegen import plan_to_code
from schemas.plan import BlockRef


def _plan(template: str, direction: str, theta: str) -> object:
    choice = PlanChoice(template_id=template, direction=direction, theta=theta)
    return build_plan(
        choice,
        asset="WETH",
        created_at_block=BlockRef(chain_id=1, block_number=18_259_265, block_hash="0x" + "ab" * 32),
        horizon_blocks=7200,
    )


def test_codegen_renders_a_readable_rule() -> None:
    code = plan_to_code(_plan("trend_follow", "BUY", "0.01"))
    assert "momentum" in code
    assert "> 0.01" in code
    assert "'BUY' if triggered else 'HOLD'" in code


def test_codegen_uses_human_durations() -> None:
    assert "12h" in plan_to_code(_plan("trend_follow", "BUY", "0.01"))
    assert "1d" in plan_to_code(_plan("confirmed_breakout", "BUY", "0.02"))


def test_codegen_mirrors_sell_direction() -> None:
    code = plan_to_code(_plan("confirmed_breakout", "SELL", "0.02"))
    assert "< -0.02" in code
    assert "'SELL' if triggered else 'HOLD'" in code


def test_codegen_expands_two_condition_templates() -> None:
    code = plan_to_code(_plan("confirmed_breakout", "BUY", "0.02"))
    assert " and " in code


def test_cli_plan_to_code(tmp_path) -> None:
    import subprocess

    plan = _plan("trend_follow", "BUY", "0.01")
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan.model_dump(mode="json")))
    out = subprocess.run(
        [sys.executable, "-m", "agent.cli", "plan-to-code", str(path)],
        capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1],
    )
    assert out.returncode == 0, out.stderr
    assert "> 0.01" in out.stdout


def test_cli_execute_matches_the_executor(tmp_path) -> None:
    import subprocess

    from verifier import artifacts
    from verifier.demo import build as build_demo

    scenario = build_demo(tmp_path / "demo")
    plan = artifacts.load_plan(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    (tmp_path / "plan.json").write_text(json.dumps(plan.model_dump(mode="json")))
    (tmp_path / "table.json").write_text(json.dumps(table.payload()))
    out = subprocess.run(
        [
            sys.executable, "-m", "agent.cli", "execute",
            str(tmp_path / "plan.json"), str(tmp_path / "table.json"),
        ],
        capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1],
    )
    assert out.returncode == 0, out.stderr
    payload = json.loads(out.stdout)
    assert payload["plan_hash"] == plan.plan_hash()
    assert payload["direction"] in ("BUY", "SELL", "HOLD")


def test_agent_tune_evaluate_is_directional(tmp_path) -> None:
    from scripts.pipeline.agent_tune import evaluate
    from scripts.pipeline.i1_run import Item
    from verifier import artifacts
    from verifier.demo import build as build_demo

    scenario = build_demo(tmp_path / "demo")
    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    item = Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": manifest.cutoff_block,
            "entry_block": scenario.commitment.entry_block,
            "horizon_end_block": scenario.commitment.horizon_end_block,
        },
        asset="WETH",
        manifest=manifest,
        table=table,
        table_bytes=b"{}",
        envelope_bytes={},
        stamp="2026-10-01T00:00:00Z",
        forward=Decimal("0.02"),
    )
    buy = PlanChoice(template_id="trend_follow", direction="BUY", theta="0.01")
    assert evaluate(buy, item) is True


def test_agent_tune_rejects_an_out_of_range_theta_instead_of_crashing(tmp_path) -> None:
    from scripts.pipeline.agent_tune import evaluate_window
    from scripts.pipeline.i1_run import Item
    from verifier import artifacts
    from verifier.demo import build as build_demo

    scenario = build_demo(tmp_path / "demo")
    manifest = artifacts.load_manifest(scenario.bundle)
    table = artifacts.load_table(scenario.bundle)
    item = Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": manifest.cutoff_block,
            "entry_block": scenario.commitment.entry_block,
            "horizon_end_block": scenario.commitment.horizon_end_block,
        },
        asset="WETH",
        manifest=manifest,
        table=table,
        table_bytes=b"{}",
        envelope_bytes={},
        stamp="2026-10-01T00:00:00Z",
        forward=Decimal("0.02"),
    )
    # mean_reversion's theta is a positive magnitude; -0.04 is out of range.
    bad = PlanChoice(template_id="mean_reversion", direction="BUY", theta="-0.04")
    assert evaluate_window(bad, [item]) is None
