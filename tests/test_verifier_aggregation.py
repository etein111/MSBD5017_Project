"""L1 aggregates per-envelope outcomes instead of printing one line each.

A real replay window is ~55,000 envelopes. The verifier used to append two checks
per envelope (header + re-fetch), so one signal produced ~110,000 report lines:
unreadable, and it buries the line that matters. The fix keeps every *failure
class* and caps the examples, while passing envelopes collapse to one count.

These tests pin both halves: the count is still honest, and a single dirty
envelope is still attributed to ``PIT_VIOLATION`` with a readable detail.
"""

from __future__ import annotations

import json

from schemas.canon import dataset_root
from schemas.envelope import DataEnvelope
from schemas.manifest import DatasetManifest
from verifier.demo import build
from verifier.levels import check_data_integrity
from verifier.store import Bundle, MemoryStore
from verifier.types import Commitment

COPIES = 40


def _replicated(scenario, *, tamper: bool = False):
    """A bundle with ``COPIES`` copies of each demo envelope, all self-consistent."""
    manifest = DatasetManifest.model_validate_json(scenario.bundle.read("manifest.json"))
    files: dict[str, bytes] = {"manifest.json": scenario.bundle.read("manifest.json")}
    entries: list[dict[str, str]] = []
    cutoff = manifest.cutoff_block

    for entry in manifest.files:
        raw = scenario.bundle.read(entry.path)
        if not entry.path.startswith("envelopes/"):
            files[entry.path] = raw
            entries.append(entry.model_dump(mode="json"))
            continue
        payload = json.loads(raw)
        original_raw = raw
        for index in range(COPIES):
            copy = dict(payload)
            path = f"envelopes/{entry.path.removeprefix('envelopes/').removesuffix('.json')}"
            path = f"{path}-copy{index:03d}.json"
            raw = original_raw
            if tamper and not any(
                item["path"].startswith("envelopes/tampered") for item in entries
            ):
                copy["block_number"] = cutoff + 100
                copy["block_timestamp"] = int(copy["block_timestamp"]) + 1_200
                copy["block_hash"] = "0x" + "7" * 64
                copy["params"] = {**copy["params"], "tag": hex(cutoff + 100)}
                raw = json.dumps(copy, indent=2, sort_keys=True).encode("utf-8")
                digest = DataEnvelope.model_validate(copy).envelope_hash()
                path = "envelopes/tampered.json"
            else:
                digest = entry.sha256
            files[path] = raw
            entries.append({"path": path, "sha256": digest})

    entries.sort(key=lambda item: item["path"])
    payload = manifest.model_dump(mode="json")
    payload["files"] = entries
    payload["dataset_root"] = dataset_root(entries)
    new_manifest = DatasetManifest.model_validate(payload)
    files["manifest.json"] = json.dumps(
        new_manifest.model_dump(mode="json"), indent=2, sort_keys=True
    ).encode("utf-8")
    commitment = Commitment(
        **{
            **scenario.commitment.to_dict(),
            "dataset_root": new_manifest.dataset_root,
            "signal_id": scenario.commitment.signal_id,
        }
    )
    return new_manifest, Bundle(MemoryStore(files)), commitment


def test_envelope_checks_collapse_to_one_line_per_class(tmp_path) -> None:
    scenario = build(tmp_path / "ok")
    manifest, bundle, commitment = _replicated(scenario)

    level, stats = check_data_integrity(
        commitment,
        manifest=manifest,
        bundle=bundle,
        data=scenario.data,
        independent=scenario.independent,
    )

    assert level.ok
    assert stats.envelopes_total == 4 * COPIES
    assert stats.envelopes_checked == 4 * COPIES
    # 3 file/root checks + one aggregate pass + the presence line.
    assert len(level.checks) == 5
    assert not [check for check in level.checks if check.name == "l1.envelope_block_header"]


def test_one_dirty_envelope_is_a_class_not_a_dump(tmp_path) -> None:
    scenario = build(tmp_path / "dirty")
    manifest, bundle, commitment = _replicated(scenario, tamper=True)

    level, stats = check_data_integrity(
        commitment,
        manifest=manifest,
        bundle=bundle,
        data=scenario.data,
        independent=scenario.independent,
    )

    assert not level.ok
    assert level.code.value == "PIT_VIOLATION"
    failures = [check for check in level.checks if not check.ok]
    assert len(failures) == 1
    assert "1 envelope check(s) failed with PIT_VIOLATION" in failures[0].detail
    assert stats.envelopes_checked == 4 * COPIES
