"""Regression tests for the vLLM request shape (A0 failures F4/F5).

Both of these cost real GPU minutes to discover; they must now fail here, on
CPU, in milliseconds.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "schemas" / "json" / "signal-plan.schema.json"
)


def _load_probe():
    path = Path(__file__).resolve().parents[1] / "scripts" / "experiments" / "a0_probe.py"
    spec = importlib.util.spec_from_file_location("a0_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def probe():
    return _load_probe()


def test_never_sends_request_level_backend(probe) -> None:
    """vLLM >=0.10 answers 400 to a request-level backend (finding F4)."""
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    body = probe.build_request_body([{"role": "user", "content": "hi"}], schema)
    assert "guided_decoding_backend" not in body
    assert "structured_outputs" not in body


def test_guided_body_carries_the_schema_verbatim(probe) -> None:
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    body = probe.build_request_body([{"role": "user", "content": "hi"}], schema)
    assert body["guided_json"] == schema
    assert body["temperature"] == 0


def test_unguided_body_has_no_guided_fields(probe) -> None:
    body = probe.build_request_body([{"role": "user", "content": "hi"}], None)
    assert "guided_json" not in body


def test_schema_uses_discriminated_transform_union(probe) -> None:
    """F5: op/argument constraints must be in the grammar, not only in Python."""
    schema = json.loads(SCHEMA_PATH.read_text("utf-8"))
    defs = schema["$defs"]
    assert {"WindowTransform", "PeriodTransform", "RatioTransform"} <= set(defs)
    # pydantic emits `const` for a single-valued Literal and `enum` for several
    assert defs["RatioTransform"]["properties"]["op"]["const"] == "ratio"
    assert "pct_change" in json.dumps(defs["PeriodTransform"]["properties"]["op"])
    assert "window" in defs["WindowTransform"]["properties"]
    assert "window" not in defs["RatioTransform"]["properties"]
    assert "periods" not in defs["WindowTransform"]["properties"]
    assert schema["properties"]["transforms"]["items"]["discriminator"]["propertyName"] == "op"


def test_exported_schemas_are_up_to_date(tmp_path) -> None:
    """A stale schemas/json/ silently feeds the model an old grammar."""
    from schemas.export import export

    committed = SCHEMA_PATH.parent
    regenerated = export(tmp_path)
    for path in regenerated:
        fresh = path.read_bytes()
        live = (committed / path.name).read_bytes()
        assert fresh == live, f"{path.name} is stale — run `make schemas`"
