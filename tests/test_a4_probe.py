"""CPU-side guards for the A4 GPU probe.

These run in milliseconds and cover the parts of scripts/experiments/a4_probe.py that do
not need a server: request shape (F4), synthetic-table completeness, prompt
rendering, and the scoring ladder (json -> schema -> range -> accepted).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _load_probe():
    path = REPO / "scripts" / "experiments" / "a4_probe.py"
    spec = importlib.util.spec_from_file_location("a4_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def probe():
    return _load_probe()


def test_request_body_never_selects_a_request_level_backend(probe) -> None:
    schema = probe.load_schema()
    body = probe.build_request_body([{"role": "user", "content": "hi"}], schema)
    assert "guided_decoding_backend" not in body
    assert "structured_outputs" not in body
    assert body["guided_json"] == schema
    assert body["temperature"] == 0


def test_unguided_body_has_no_guided_fields(probe) -> None:
    body = probe.build_request_body([{"role": "user", "content": "hi"}], None)
    assert "guided_json" not in body


def test_every_synthetic_table_has_all_fifteen_columns(probe) -> None:
    for table in probe.TABLES:
        columns = table.columns()
        assert len(columns) == 15
        for column in columns:
            value = table.value(column.metric, column.window_blocks)
            assert isinstance(value, int), (table.as_of_block, column)


def test_every_prompt_names_the_cutoff_and_every_template(probe) -> None:
    for table in probe.TABLES:
        text = "\n".join(m["content"] for m in probe.build_messages(table))
        assert str(table.as_of_block) in text
        for template_id in probe.TEMPLATE_IDS:
            assert template_id in text
        for banned in ("latest", "pending", "1e-", "None", "nan"):
            assert banned not in text


def test_score_accepts_a_valid_choice(probe) -> None:
    table = probe.TABLES[0]
    content = json.dumps({"template_id": "trend_follow", "direction": "BUY", "theta": "0.01"})
    stage, reason, payload = probe.score(content, table)
    assert (stage, reason) == ("accepted", None)
    assert payload is not None and payload["plan_hash"].startswith("0x")


def test_score_marks_out_of_range_theta_as_range_failure(probe) -> None:
    content = json.dumps({"template_id": "flow_pressure", "direction": "BUY", "theta": "9.0"})
    stage, reason, _ = probe.score(content, probe.TABLES[0])
    assert stage == "range"
    assert reason is not None and "outside" in reason


def test_score_rejects_float_theta_and_non_json(probe) -> None:
    float_theta = json.dumps({"template_id": "flow_pressure", "direction": "BUY", "theta": 1.5})
    stage, reason, _ = probe.score(float_theta, probe.TABLES[0])
    assert stage == "schema"
    assert reason is not None and reason.startswith("schema:")

    stage, reason, _ = probe.score("not json at all", probe.TABLES[0])
    assert stage == "json"
    assert reason is not None and reason.startswith("json_decode:")


def test_dry_run_passes(probe) -> None:
    assert probe.dry_run() == 0
