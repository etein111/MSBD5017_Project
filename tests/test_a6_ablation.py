"""CPU-side guards for the A6 prompt ablation.

Same stance as test_a4_probe.py: everything here runs in milliseconds and covers
the parts of scripts/experiments/a6_ablation.py that do not need a server — the three prompt
variants stay single-factor, the no-default variant really drops the default
clause, and the dry-run gate passes.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load_ablation():
    path = REPO / "scripts" / "experiments" / "a6_ablation.py"
    spec = importlib.util.spec_from_file_location("a6_ablation", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ablation():
    return _load_ablation()


def test_four_variants_are_registered(ablation) -> None:
    assert set(ablation.VARIANTS) == {"baseline", "no-default", "regime-first", "regime-v2"}
    for builder, hypothesis in ablation.VARIANTS.values():
        assert callable(builder)
        assert hypothesis.strip()


def test_baseline_is_frozen_legacy_prompt(ablation) -> None:
    # The ablation's control must stay the A4 prompt (planner-prompt/1.0), not
    # drift with production. production build_messages is now 1.1 (regime-v2).
    table = ablation.TABLES[0]
    messages = ablation.messages_baseline(table)
    assert "First diagnose the regime" not in messages[0]["content"]
    assert "name the current regime" not in messages[1]["content"]
    assert "quiet or sideways" not in messages[1]["content"]


def test_production_prompt_matches_regime_v2(ablation) -> None:
    from agent.planner import build_messages

    table = ablation.TABLES[0]
    assert build_messages(table) == ablation.messages_regime_v2(table)


def test_no_default_variant_drops_the_default_clause_only(ablation) -> None:
    baseline = "\n".join(m["content"] for m in ablation.messages_baseline(ablation.TABLES[0]))
    no_default = "\n".join(m["content"] for m in ablation.messages_no_default(ablation.TABLES[0]))
    assert "default 0.02" in baseline
    assert "default " not in no_default
    # The theta range is preserved; only the default clause is gone.
    assert "allowed [0.005, 0.10]" in no_default
    assert no_default.count("confirmed_breakout") == baseline.count("confirmed_breakout")


def test_regime_first_adds_an_instruction_without_removing_templates(ablation) -> None:
    table = ablation.TABLES[0]
    messages = ablation.messages_regime_first(table)
    assert "diagnose the regime" in messages[0]["content"].lower()
    text = messages[1]["content"]
    assert "name the current regime" in text
    for template_id in (t.id for t in ablation.TEMPLATES):
        assert template_id in text


def test_regime_v2_adds_range_and_quiet_guidance(ablation) -> None:
    messages = ablation.messages_regime_v2(ablation.TABLES[0])
    system = messages[0]["content"].lower()
    assert "allowed range" in system
    text = messages[1]["content"]
    assert "quiet or sideways" in text
    assert "dormant" in text
    for template_id in (t.id for t in ablation.TEMPLATES):
        assert template_id in text


def test_every_variant_names_the_cutoff_and_every_template(ablation) -> None:
    for name, (builder, _) in ablation.VARIANTS.items():
        for table in ablation.TABLES:
            text = "\n".join(m["content"] for m in builder(table))
            assert str(table.as_of_block) in text, name
            for template_id in (t.id for t in ablation.TEMPLATES):
                assert template_id in text, (name, template_id)
            for banned in ("latest", "pending", "1e-", "None", "nan"):
                assert banned not in text, name


def test_request_shape_is_guided_only(ablation) -> None:
    schema = ablation.load_schema()
    body = ablation.build_request_body(ablation.messages_baseline(ablation.TABLES[0]), schema)
    assert "guided_decoding_backend" not in body
    assert body["guided_json"] == schema


def test_regime_labels_cover_all_tables(ablation) -> None:
    assert {t.as_of_block for t in ablation.TABLES} == set(ablation._REGIME_BY_BLOCK)
    assert set(ablation._REGIME_BY_BLOCK.values()) == {"bullish", "bearish", "quiet"}


def test_dry_run_passes(ablation) -> None:
    assert ablation.dry_run() == 0
