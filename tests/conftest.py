"""Shared fixtures: minimal valid instances of every frozen schema."""

from __future__ import annotations

import pytest

from schemas import DataEnvelope, DatasetManifest, SignalPlan

BLOCK_HASH = "0x" + "ab" * 32
CUTOFF = 23_100_000


@pytest.fixture
def plan_dict() -> dict:
    return {
        "schema_version": "signal-plan/1.0",
        "plan_id": "11111111-1111-1111-1111-111111111111",
        "created_at_block": {"chain_id": 1, "block_number": CUTOFF, "block_hash": BLOCK_HASH},
        "asset": "ETH",
        "horizon_blocks": 7200,
        "features": [
            {"id": "f1", "metric": "net_flow_usd", "window_blocks": 3600},
            {"id": "f2", "metric": "liquidity_change", "window_blocks": 3600},
            {"id": "f3", "metric": "price_momentum", "window_blocks": 7200},
        ],
        "transforms": [
            {"id": "t1", "op": "zscore", "input": "f1", "window": 7200},
            {"id": "t2", "op": "pct_change", "input": "f2", "periods": 3600},
        ],
        "rule": {
            "type": "threshold",
            "conditions": [
                {"lhs": "t1", "op": ">", "rhs": "1.5"},
                {"lhs": "t2", "op": "<", "rhs": "0"},
            ],
            "combine": "all",
            "action": {"direction": "BUY"},
        },
        "reasoning_text": "Liquidity draining while net flow is one and a half sigma positive.",
    }


@pytest.fixture
def plan(plan_dict: dict) -> SignalPlan:
    return SignalPlan.model_validate(plan_dict)


@pytest.fixture
def envelope_dict() -> dict:
    return {
        "schema_version": "data-envelope/1.0",
        "chain_id": 1,
        "block_number": CUTOFF,
        "block_hash": BLOCK_HASH,
        "block_timestamp": 1_760_000_000,
        "method": "eth_call",
        "params": {"to": "0x" + "11" * 20, "data": "0x3850c7bd", "tag": hex(CUTOFF)},
        "response": "0x" + "00" * 31 + "01",
        "provider": "alchemy",
        "fetched_at": "2026-11-08T00:00:00Z",
    }


@pytest.fixture
def envelope(envelope_dict: dict) -> DataEnvelope:
    return DataEnvelope.model_validate(envelope_dict)


@pytest.fixture
def manifest_dict() -> dict:
    files = [
        {"path": "envelopes/0001.json", "sha256": "0x" + "11" * 32},
        {"path": "envelopes/0002.json", "sha256": "0x" + "22" * 32},
    ]
    from schemas.canon import dataset_root

    return {
        "schema_version": "dataset-manifest/1.0",
        "dataset_id": "ds-eth-2025-07-01",
        "chain_id": 1,
        "assets": ["ETH"],
        "start_block": 22_800_000,
        "end_block": CUTOFF,
        "cutoff_block": CUTOFF,
        "cutoff_block_hash": BLOCK_HASH,
        "feature_defs_version": "metrics/1.0",
        "query_version": "queries/1.0",
        "processing_code_hash": "0x" + "33" * 32,
        "canonicalization": "RFC8785-JCS",
        "hash_algorithm": "sha256",
        "files": files,
        "dataset_root": dataset_root(files),
        "storage": "ipfs://bafyexample",
    }


@pytest.fixture
def manifest(manifest_dict: dict) -> DatasetManifest:
    return DatasetManifest.model_validate(manifest_dict)
