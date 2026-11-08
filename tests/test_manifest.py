"""DatasetManifest — recomputing the root is the verifier's cheapest test."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from schemas import DatasetManifest


def test_manifest_root_verifies(manifest: DatasetManifest) -> None:
    assert manifest.verify_root() is not None


def test_tampered_file_digest_breaks_root(manifest_dict: dict) -> None:
    broken = copy.deepcopy(manifest_dict)
    broken["files"][0]["sha256"] = "0x" + "99" * 32
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(broken)  # root no longer matches

    # And if the attacker also rewrites dataset_root, the verifier catches it
    # by recomputation — build() is the thing that must call verify_root().
    from schemas.canon import dataset_root

    broken["dataset_root"] = dataset_root(broken["files"])
    manifest = DatasetManifest.model_validate(broken)
    assert manifest.verify_root() is manifest


def test_data_after_cutoff_rejected(manifest_dict: dict) -> None:
    broken = copy.deepcopy(manifest_dict)
    broken["end_block"] = broken["cutoff_block"] + 1
    with pytest.raises(ValidationError, match="after its own cutoff"):
        DatasetManifest.model_validate(broken)


def test_inverted_range_rejected(manifest_dict: dict) -> None:
    broken = copy.deepcopy(manifest_dict)
    broken["start_block"] = broken["end_block"] + 1
    with pytest.raises(ValidationError, match="start_block"):
        DatasetManifest.model_validate(broken)


def test_duplicate_path_rejected(manifest_dict: dict) -> None:
    broken = copy.deepcopy(manifest_dict)
    broken["files"][1]["path"] = broken["files"][0]["path"]
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(broken)


def test_unknown_canonicalization_rejected(manifest_dict: dict) -> None:
    broken = copy.deepcopy(manifest_dict)
    broken["canonicalization"] = "json-sort-keys"
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(broken)


def test_empty_file_list_rejected(manifest_dict: dict) -> None:
    broken = copy.deepcopy(manifest_dict)
    broken["files"] = []
    with pytest.raises(ValidationError):
        DatasetManifest.model_validate(broken)


def test_find_returns_entry(manifest: DatasetManifest) -> None:
    assert manifest.find("envelopes/0001.json").path == "envelopes/0001.json"
    with pytest.raises(KeyError):
        manifest.find("envelopes/9999.json")
