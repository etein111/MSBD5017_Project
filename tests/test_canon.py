"""Canonicalisation and hashing — the foundation every other schema rests on.

If any of these fail, every hash in the system is meaningless, so they are
written to be boring and explicit.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from schemas.canon import (
    FloatInPayload,
    canonicalize,
    code_hash,
    dataset_root,
    sha256_payload,
    signal_id,
    strip0x,
)

VECTORS = json.loads(
    (Path(__file__).resolve().parents[1] / "schemas" / "vectors" / "jcs.json").read_text("utf-8")
)


@pytest.mark.parametrize("vector", VECTORS["vectors"], ids=lambda v: v["name"])
def test_jcs_vectors(vector: dict) -> None:
    produced = canonicalize(json.loads(vector["input_json"]))
    assert produced == vector["canonical"].encode("utf-8")


def test_float_is_rejected() -> None:
    with pytest.raises(FloatInPayload):
        canonicalize({"price": 1.5})


def test_nested_float_is_rejected() -> None:
    with pytest.raises(FloatInPayload, match=r"\$\.a\.b\[0\]"):
        canonicalize({"a": {"b": [0.1]}})


def test_bool_is_not_a_float() -> None:
    assert canonicalize({"flag": True}) == b'{"flag":true}'


def test_integer_beyond_2pow53_is_rejected() -> None:
    """JCS (via I-JSON) only admits numbers that survive an IEEE-754 double.

    Found at Gate 0: any wei amount above ~9e15 (i.e. >0.009 ETH in wei) falls
    outside that domain. This is why every large quantity that enters a hash
    must be carried as a decimal **string** — see docs/impl_log.md finding F3.
    """
    with pytest.raises(Exception):  # rfc8785 raises its own IntegerDomainError
        canonicalize({"wei": 10**18})


def test_decimal_string_carries_large_values_safely() -> None:
    assert canonicalize({"wei": "1000000000000000000"}) == b'{"wei":"1000000000000000000"}'



def test_non_string_key_rejected() -> None:
    with pytest.raises(TypeError):
        canonicalize({1: "a"})


def test_sha256_payload_is_key_order_invariant() -> None:
    assert sha256_payload({"a": 1, "b": 2}) == sha256_payload({"b": 2, "a": 1})


def test_sha256_payload_is_value_sensitive() -> None:
    assert sha256_payload({"a": 1}) != sha256_payload({"a": 2})


def test_dataset_root_is_row_order_invariant() -> None:
    rows = [
        {"path": "b.json", "sha256": "0x" + "22" * 32},
        {"path": "a.json", "sha256": "0x" + "11" * 32},
    ]
    assert dataset_root(rows) == dataset_root(list(reversed(rows)))


def test_dataset_root_accepts_prefixed_and_bare_digests() -> None:
    prefixed = [{"path": "a.json", "sha256": "0x" + "11" * 32}]
    bare = [{"path": "a.json", "sha256": "11" * 32}]
    assert dataset_root(prefixed) == dataset_root(bare)


def test_dataset_root_detects_content_change() -> None:
    a = [{"path": "a.json", "sha256": "0x" + "11" * 32}]
    b = [{"path": "a.json", "sha256": "0x" + "12" * 32}]
    assert dataset_root(a) != dataset_root(b)


def test_dataset_root_rejects_duplicate_paths() -> None:
    rows = [
        {"path": "a.json", "sha256": "0x" + "11" * 32},
        {"path": "a.json", "sha256": "0x" + "22" * 32},
    ]
    with pytest.raises(ValueError, match="duplicate path"):
        dataset_root(rows)


def test_signal_id_is_deterministic() -> None:
    kwargs = dict(
        plan_hash="0x" + "11" * 32,
        dataset_root_hash="0x" + "22" * 32,
        asset="ETH",
        direction="BUY",
        entry_block=23_100_000,
    )
    assert signal_id(**kwargs) == signal_id(**kwargs)
    assert signal_id(**kwargs).startswith("0x") and len(signal_id(**kwargs)) == 66


@pytest.mark.parametrize(
    "field,value",
    [
        ("plan_hash", "0x" + "12" * 32),
        ("dataset_root_hash", "0x" + "23" * 32),
        ("asset", "USDC"),
        ("direction", "SELL"),
        ("entry_block", 23_100_001),
    ],
)
def test_signal_id_is_sensitive_to_every_field(field: str, value) -> None:
    base = dict(
        plan_hash="0x" + "11" * 32,
        dataset_root_hash="0x" + "22" * 32,
        asset="ETH",
        direction="BUY",
        entry_block=23_100_000,
    )
    mutated = {**base, field: value}
    assert signal_id(**base) != signal_id(**mutated)


def test_code_hash_is_path_order_invariant() -> None:
    files = [("b.py", b"x"), ("a.py", b"y")]
    assert code_hash("v1", files) == code_hash("v1", list(reversed(files)))


def test_code_hash_tracks_content_and_version() -> None:
    files = [("a.py", b"x")]
    assert code_hash("v1", files) != code_hash("v1", [("a.py", b"y")])
    assert code_hash("v1", files) != code_hash("v2", files)


def test_strip0x() -> None:
    assert strip0x("0xAB") == "AB"
    assert strip0x("ABCD") == "ABCD"
