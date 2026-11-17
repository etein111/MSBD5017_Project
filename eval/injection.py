"""E4 — the leakage positive control, and the only causal evidence in the project.

The design point (plan.md §B.2 H4, ADR-7). Reporting an IS/OOS gap cannot
distinguish leakage from overfitting. Reporting "our verifier passed everything"
cannot distinguish a working verifier from a vacuous one. So we build a run that is
*known* to be dirty — a bundle whose declared cutoff is unchanged but which
contains one envelope read after that cutoff, fully committed and internally
consistent — and measure whether the verifier catches it.

``delta = 0`` is the false-positive control: no leak, and the verdict must stay
``complete``. Without it, "detected 100%" would be compatible with "rejects
everything".

The plan's level list was ``{0, 3600, 21600, 7200*3}``, where the last two are the
same number; the ladder below keeps four **distinct** levels so the result is a
gradient rather than a duplicate.

Two modes:

``run_injection``
    Builds the synthetic scenario from ``verifier.demo``. Fast, CPU-only, and it
    is what the unit tests use.

``run_real_injection``
    Takes a **real** committed bundle from an I1/I2 run, copies it, appends one
    real envelope read ``delta`` blocks past the bundle's cutoff, and rebuilds
    the manifest, the signal record and the commitment so the *only* defect is
    the timeline. This is the version whose numbers may enter the report: the
    envelope comes from the published B7 dataset, not from a generator.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from schemas import DataEnvelope, DatasetManifest, SignalRecord
from schemas.canon import dataset_root, sha256_hex
from verifier.chain import RecordedChain, call_key
from verifier.commitment import derive_signal_id, signal_hash
from verifier.demo import CUTOFF_BLOCK, build
from verifier.errors import FailureCode
from verifier.store import Bundle, DirectoryStore, MemoryStore
from verifier.types import BlockHeader, Commitment
from verifier.verify import VerifyConfig, verify

__all__ = ["LEAK_DELTAS", "run_injection", "run_real_injection"]

#: Blocks past the cutoff at which a leaked read is injected. 3600 ≈ 12 h,
#: 21600 ≈ 3 days, 43200 ≈ 6 days; the two smaller levels are the interesting ones
#: because a leak of only one window is still a leak.
LEAK_DELTAS: tuple[int, ...] = (0, 3_600, 21_600, 43_200)

SETTLEMENT_CHAIN_ID = 11_155_111


def run_injection(root: Path | str, *, deltas: tuple[int, ...] = LEAK_DELTAS) -> dict[str, Any]:
    """Inject one after-cutoff read per level and record whether L1 catches it."""
    base = Path(root)
    cases: list[dict[str, Any]] = []

    for delta in deltas:
        target = base / f"delta-{delta}"
        scenario = build(target, leak_block=None if delta == 0 else CUTOFF_BLOCK + delta)
        report = verify(
            scenario.commitment,
            bundle=scenario.bundle,
            settlement=scenario.settlement,
            data=scenario.data,
            independent=scenario.independent,
        )
        code = report.failure_code.value if report.failure_code else None
        caught = code == FailureCode.PIT_VIOLATION.value
        cases.append(
            {
                "delta_blocks": delta,
                "expected": "clean" if delta == 0 else "PIT_VIOLATION",
                "verdict": report.verdict,
                "failure_code": code,
                "caught": caught if delta else None,
                "false_positive": (code is not None) if delta == 0 else None,
                "detail": report.first_failure.detail if report.first_failure else "",
            }
        )

    return _summary(cases, deltas, synthetic=True, source="verifier.demo")


# ------------------------------------------------------------------ real bundle


def run_real_injection(
    bundle_dir: Path | str,
    dataset_dir: Path | str,
    *,
    record: Path | str | None = None,
    deltas: tuple[int, ...] = LEAK_DELTAS,
    max_envelopes: int = 0,
    out: Path | str | None = None,
) -> dict[str, Any]:
    """E4 on a real committed bundle: append a real after-cutoff envelope per level.

    ``record`` is the run record that carries the commitment height and timestamp
    (``<runs>/C/<run_id>.json``); it is derived from the bundle path when omitted.
    """
    bundle_path = Path(bundle_dir)
    files, manifest = _load_bundle(bundle_path)
    record_path = Path(record) if record is not None else _run_record_for(bundle_path)
    run_record = json.loads(record_path.read_text("utf-8"))
    commit = json.loads(_commit_record_for(record_path).read_text("utf-8"))["commit"]
    cutoff = manifest.cutoff_block

    parent = _load_parent_envelopes(Path(dataset_dir), cutoff=cutoff)
    if not parent:
        raise SystemExit(f"no envelopes after the cutoff in {dataset_dir}")

    cases: list[dict[str, Any]] = []
    for delta in deltas:
        if delta == 0:
            verdict, code, detail, height, path = _verify_one(
                files, manifest, run_record, commit, max_envelopes=max_envelopes
            )
            cases.append(
                {
                    "delta_blocks": 0,
                    "expected": "clean",
                    "verdict": verdict,
                    "failure_code": code,
                    "caught": None,
                    "false_positive": code is not None,
                    "detail": detail,
                    "leaked_block": None,
                    "leaked_path": None,
                }
            )
            continue

        envelope = _pick_envelope(parent, cutoff + delta)
        if envelope is None:
            cases.append(
                {
                    "delta_blocks": delta,
                    "expected": "PIT_VIOLATION",
                    "verdict": "not-run",
                    "failure_code": None,
                    "caught": False,
                    "false_positive": None,
                    "detail": f"the parent dataset has no envelope at or after {cutoff + delta}",
                    "leaked_block": None,
                    "leaked_path": None,
                }
            )
            continue
        height = envelope.block_number
        path = f"envelopes/leak-{height:09d}.json"
        tampered_files, tampered_manifest, tampered_signal = _with_leak(
            files, manifest, envelope, path=path
        )
        verdict, code, detail, _, _ = _verify_one(
            tampered_files,
            tampered_manifest,
            run_record,
            commit,
            max_envelopes=max_envelopes,
            signal=tampered_signal,
        )
        cases.append(
            {
                "delta_blocks": delta,
                "expected": "PIT_VIOLATION",
                "verdict": verdict,
                "failure_code": code,
                "caught": code == FailureCode.PIT_VIOLATION.value,
                "false_positive": None,
                "detail": detail,
                "leaked_block": height,
                "leaked_path": path,
            }
        )

    report = _summary(cases, deltas, synthetic=False, source=str(bundle_path))
    report["run_record"] = str(record_path)
    report["dataset_id"] = manifest.dataset_id
    report["cutoff_block"] = cutoff
    report["dataset_root"] = manifest.dataset_root
    report["max_envelopes"] = max_envelopes
    if out is not None:
        target = Path(out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def _summary(
    cases: list[dict[str, Any]], deltas: Sequence[int], *, synthetic: bool, source: str
) -> dict[str, Any]:
    dirty = [case for case in cases if case["delta_blocks"] > 0]
    detected = [case for case in dirty if case["caught"]]
    clean = [case for case in cases if case["delta_blocks"] == 0]
    return {
        "schema_version": "e4-injection/1.0",
        "synthetic": synthetic,
        "source": source,
        "deltas": list(deltas),
        "cases": cases,
        "detection_rate": (len(detected) / len(dirty)) if dirty else 0.0,
        "false_positive_rate": (
            sum(1 for case in clean if case["false_positive"]) / len(clean) if clean else 0.0
        ),
        "claim": (
            "the verifier catches an after-cutoff read at every injected level, and "
            "does not flag the clean control"
        ),
    }


# ------------------------------------------------------------------- internals


def _load_bundle(bundle_dir: Path) -> tuple[dict[str, bytes], DatasetManifest]:
    bundle = Bundle(DirectoryStore(bundle_dir))
    manifest_bytes = bundle.read("manifest.json")
    manifest = DatasetManifest.model_validate_json(manifest_bytes)
    files = {entry.path: bundle.read(entry.path) for entry in manifest.files}
    files["manifest.json"] = manifest_bytes
    for name in (bundle.plan_path, bundle.signal_path, "meta.json"):
        if bundle.store.exists(name):
            files[name] = bundle.read(name)
    return files, manifest


def _load_parent_envelopes(dataset: Path, *, cutoff: int) -> list[DataEnvelope]:
    """Envelopes of the published B7 dataset that a cheating agent could have read.

    Parsed lazily and filtered on the way: the parent has ~55,000 files and only
    the post-cutoff state samples are candidates for the injected read.
    """
    manifest = DatasetManifest.model_validate_json((dataset / "manifest.json").read_bytes())
    out: list[DataEnvelope] = []
    for entry in manifest.files:
        if not entry.path.startswith("envelopes/"):
            continue
        payload = json.loads((dataset / entry.path).read_bytes())
        if payload.get("method") != "eth_call":
            continue
        if int(payload["block_number"]) <= cutoff:
            continue
        out.append(DataEnvelope.model_validate(payload))
    return out


def _pick_envelope(envelopes: Sequence[DataEnvelope], target: int) -> DataEnvelope | None:
    """The real read closest to ``target`` that is still at or after it."""
    at_or_after = [envelope for envelope in envelopes if envelope.block_number >= target]
    if not at_or_after:
        return None
    return min(at_or_after, key=lambda envelope: envelope.block_number)


def _with_leak(
    files: Mapping[str, bytes],
    manifest: DatasetManifest,
    envelope: DataEnvelope,
    *,
    path: str,
) -> tuple[dict[str, bytes], DatasetManifest, SignalRecord]:
    """Append ``envelope`` to the bundle and rebuild every dependent hash.

    The rebuild is what makes the control honest: the manifest root, the signal's
    ``dataset_root``/``signal_id`` and the commitment all agree with the tampered
    dataset, so L1 has no *inconsistency* to catch — only the timeline violation.
    """
    if path in files:
        raise SystemExit(f"cannot inject: {path} already exists in the bundle")
    raw = json.dumps(envelope.model_dump(mode="json"), indent=2, sort_keys=True).encode("utf-8")
    tampered = dict(files)
    tampered[path] = raw

    entries = [entry.model_dump(mode="json") for entry in manifest.files]
    entries.append({"path": path, "sha256": envelope.envelope_hash()})
    entries.sort(key=lambda entry: entry["path"])
    root = dataset_root(entries)
    payload = manifest.model_dump(mode="json")
    payload["files"] = entries
    payload["dataset_root"] = root
    new_manifest = DatasetManifest.model_validate(payload)

    signal = SignalRecord.model_validate_json(files["artifacts/signal.json"])
    signal_payload = signal.model_dump(mode="json")
    signal_payload["dataset_root"] = root
    signal_payload["signal_id"] = derive_signal_id(
        plan_hash=signal.plan_hash,
        dataset_root_hash=root,
        asset=signal.asset,
        direction=signal.direction.value,
        entry_block=signal.entry_block,
    )
    new_signal = SignalRecord.model_validate(signal_payload)
    tampered["artifacts/signal.json"] = (
        json.dumps(new_signal.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    tampered["manifest.json"] = (
        json.dumps(new_manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    return tampered, new_manifest, new_signal


def _verify_one(
    files: Mapping[str, bytes],
    manifest: DatasetManifest,
    run_record: Mapping[str, Any],
    commit: Mapping[str, Any],
    *,
    max_envelopes: int,
    signal: SignalRecord | None = None,
) -> tuple[str, str | None, str, int, str]:
    """Verify one (possibly tampered) bundle against a recorded chain built from it."""
    if signal is None:
        signal = SignalRecord.model_validate_json(files["artifacts/signal.json"])

    envelopes: list[DataEnvelope] = []
    for entry in manifest.files:
        if not entry.path.startswith("envelopes/"):
            continue
        envelopes.append(DataEnvelope.model_validate_json(files[entry.path]))

    blocks: dict[int, BlockHeader] = {}
    for envelope in envelopes:
        blocks.setdefault(
            envelope.block_number,
            BlockHeader(
                chain_id=envelope.chain_id,
                number=envelope.block_number,
                hash=envelope.block_hash,
                timestamp=envelope.block_timestamp,
            ),
        )
    calls = {call_key(e.method, e.params, e.block_number): e.response for e in envelopes}
    data = RecordedChain(chain_id=1, blocks=blocks, calls=calls, name="e4-data")
    independent = data.copy(name="e4-data-b")

    commit_block = int(run_record["committed_at_block"])
    commit_timestamp = int(run_record["commit_timestamp"])
    settlement = RecordedChain(
        chain_id=SETTLEMENT_CHAIN_ID,
        blocks={
            commit_block: BlockHeader(
                chain_id=SETTLEMENT_CHAIN_ID,
                number=commit_block,
                hash=sha256_hex(f"e4-recorded-settlement:{commit_block}".encode()),
                timestamp=commit_timestamp,
            )
        },
        name="e4-settlement",
    )

    commitment = Commitment(
        signal_id=signal.signal_id,
        agent="0x" + "a1" * 20,
        dataset_root=manifest.dataset_root,
        plan_hash=signal.plan_hash,
        signal_hash=signal_hash(signal),
        code_hash=str(commit["code_hash"]),
        data_chain_id=int(commit["data_chain_id"]),
        data_cutoff_block=int(commit["data_cutoff_block"]),
        data_cutoff_block_hash=str(commit["data_cutoff_block_hash"]),
        entry_block=int(commit["entry_block"]),
        horizon_end_block=int(commit["horizon_end_block"]),
        trial_index=int(run_record["trial_index"]),
        manifest_uri=str(commit["manifest_uri"]),
        committed_at_block=commit_block,
        committed_at_timestamp=commit_timestamp,
    )
    report = verify(
        commitment,
        bundle=Bundle(MemoryStore(dict(files))),
        settlement=settlement,
        data=data,
        independent=independent,
        config=VerifyConfig(max_envelopes=max_envelopes),
    )
    code = report.failure_code.value if report.failure_code else None
    detail = report.first_failure.detail if report.first_failure else ""
    return report.verdict, code, detail, commitment.data_cutoff_block, ""


def _run_record_for(bundle_dir: Path) -> Path:
    """``<runs>/bundles/C/<run_id>`` -> ``<runs>/C/<run_id>.json``."""
    run_id = bundle_dir.name
    root = bundle_dir.parents[2]
    candidate = root / "C" / f"{run_id}.json"
    if not candidate.is_file():
        raise SystemExit(f"cannot find the run record for {bundle_dir}: {candidate}")
    return candidate


def _commit_record_for(record_path: Path) -> Path:
    """``<runs>/C/<run_id>.json`` -> ``<runs>/commits/C/<run_id>.json``."""
    candidate = record_path.parent.parent / "commits" / "C" / record_path.name
    if not candidate.is_file():
        raise SystemExit(f"cannot find the commit record for {record_path}: {candidate}")
    return candidate


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E4 leakage injection.")
    parser.add_argument("--bundle", type=Path, help="a real committed bundle directory")
    parser.add_argument("--dataset", type=Path, help="the published parent dataset")
    parser.add_argument("--record", type=Path, help="the run record (default: derived)")
    parser.add_argument("--out", type=Path, help="write the JSON result here")
    parser.add_argument(
        "--max-envelopes", type=int, default=0, help="L1 re-fetch cap (0 = all)"
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="run the synthetic verifier.demo ladder instead of a real bundle",
    )
    parser.add_argument("--root", type=Path, default=Path("runs/e4"))
    args = parser.parse_args(argv)

    if args.synthetic or args.bundle is None:
        result = run_injection(args.root)
    else:
        if args.dataset is None:
            parser.error("--bundle requires --dataset")
        result = run_real_injection(
            args.bundle,
            args.dataset,
            record=args.record,
            max_envelopes=args.max_envelopes,
            out=args.out,
        )
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.out and not args.synthetic:
        print(f"wrote {args.out}")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
