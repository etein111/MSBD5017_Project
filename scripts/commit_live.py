"""I3: commit one day's live signals to the Sepolia live ledger.

``scripts/live_daily.py`` writes ``runs/i3/<day>/signals.json`` and one verifier
bundle per signal, but sends nothing. This script does the sending:

    source ~/.msbd5017/sepolia_deployer.env      # PRIVATE_KEY, SEPOLIA_RPC_URL, ETH_RPC_URL
    python -m scripts.commit_live runs/i3/2026-11-18 --manifest-uri-base https://...

For every signal it rebuilds the eleven ``commitSignal`` arguments from the
bundle (``build_chain_commit``, the same function the replay path uses), checks
on mainnet that the entry block is still in the future, sends the transaction
with ``CastSubmitter`` and writes the receipt back into ``signals.json`` under
``commitment``. A signal that already has a ``commitment`` is skipped, so the
script can be re-run after a partial failure without double-committing.

``signals.json`` is rewritten atomically (temp file + rename). The original is
kept next to it as ``signals.uncommitted.json`` the first time.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from agent.executor import EXECUTOR_VERSION, compute_code_hash
from schemas.manifest import DatasetManifest
from schemas.signal import SignalRecord
from verifier.chain import JsonRpcChain
from verifier.ledger import ChainCommit, build_chain_commit
from verifier.submitter import CastSubmitter, SubmitError

#: The live ledger from docs/sepolia_deployment.md (requireCommitBeforeEntry = true).
LIVE_LEDGER = "0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17"
DEFAULT_CAST = Path(__file__).resolve().parents[1] / ".venv" / "foundry" / "bin" / "cast"


def load_commit(run_dir: Path, signal: dict, manifest_uri: str) -> ChainCommit:
    bundle = run_dir / signal["bundle"]
    manifest = DatasetManifest.model_validate_json((bundle / "manifest.json").read_text("utf-8"))
    record = SignalRecord.model_validate(signal["record"])
    on_disk = SignalRecord.model_validate_json(
        (bundle / "artifacts" / "signal.json").read_text("utf-8")
    )
    if on_disk.signal_id != record.signal_id:
        raise SubmitError(f"{bundle}: bundle signal {on_disk.signal_id} != {record.signal_id}")
    return build_chain_commit(
        record,
        manifest=manifest,
        code_hash=compute_code_hash(EXECUTOR_VERSION),
        horizon_end_block=record.entry_block + record.horizon_blocks,
        manifest_uri=manifest_uri,
    )


def manifest_uri_for(base: str | None, run_dir: Path, signal: dict) -> str:
    if base:
        return f"{base.rstrip('/')}/{run_dir.name}/{signal['bundle']}/manifest.json"
    return f"file:runs/i3/{run_dir.name}/{signal['bundle']}/manifest.json"


def write_atomic(path: Path, payload: dict) -> None:
    with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as temp:
        json.dump(payload, temp, indent=2)
        temp.write("\n")
    os.replace(temp.name, path)


def commit_day(
    run_dir: Path,
    submitter: CastSubmitter,
    *,
    manifest_uri_base: str | None,
    dry_run: bool = False,
) -> list[dict]:
    path = run_dir / "signals.json"
    summary = json.loads(path.read_text("utf-8"))
    backup = run_dir / "signals.uncommitted.json"
    if not dry_run and not backup.exists():
        shutil.copyfile(path, backup)

    results = []
    for signal in summary["signals"]:
        sid = signal["record"]["signal_id"]
        if signal.get("commitment"):
            results.append({"signal_id": sid, "status": "already committed"})
            continue
        uri = manifest_uri_for(manifest_uri_base, run_dir, signal)
        commit = load_commit(run_dir, signal, uri)
        if dry_run:
            results.append({"signal_id": sid, "status": "dry run", "args": commit.to_dict()})
            continue
        try:
            receipt = submitter.submit(commit)
        except SubmitError as exc:
            results.append({"signal_id": sid, "status": "failed", "error": str(exc)})
            continue
        signal["commitment"] = {**receipt, "args": commit.to_dict()}
        write_atomic(path, summary)  # persist after every send: a crash loses nothing
        results.append({"signal_id": sid, "status": "committed", **receipt})
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("run_dir", type=Path, help="runs/i3/<day>")
    parser.add_argument("--ledger", default=LIVE_LEDGER)
    parser.add_argument("--replay", action="store_true", help="target a replay ledger instead")
    parser.add_argument("--manifest-uri-base", help="public base URL the bundles are served from")
    parser.add_argument("--cast", default=str(DEFAULT_CAST))
    parser.add_argument(
        "--entry-margin", type=int, default=10,
        help="refuse to send unless mainnet is at least this many blocks before entry",
    )
    parser.add_argument("--dry-run", action="store_true", help="build and print, send nothing")
    args = parser.parse_args(argv)

    key = os.environ.get("PRIVATE_KEY")
    sepolia = os.environ.get("SEPOLIA_RPC_URL", "https://ethereum-sepolia-rpc.publicnode.com")
    mainnet = os.environ.get("ETH_RPC_URL")
    if not key:
        parser.error("set PRIVATE_KEY (source ~/.msbd5017/sepolia_deployer.env)")
    if not args.replay and not mainnet:
        parser.error("set ETH_RPC_URL: the live ledger needs a mainnet head to check entry timing")
    if not args.manifest_uri_base and not args.dry_run:
        print("warning: no --manifest-uri-base; committing a local file: URI", file=sys.stderr)

    try:
        submitter = CastSubmitter(
            ledger=args.ledger,
            rpc_url=sepolia,
            private_key=key,
            expect_live=not args.replay,
            cast=args.cast,
            mainnet=None if args.replay else JsonRpcChain(mainnet, chain_id=1, name="mainnet"),
            entry_margin=args.entry_margin,
        )
    except SubmitError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    results = commit_day(
        args.run_dir, submitter, manifest_uri_base=args.manifest_uri_base, dry_run=args.dry_run
    )
    print(json.dumps({"agent": submitter.agent, "ledger": submitter.ledger, "results": results},
                     indent=2))
    return 0 if all(r["status"] != "failed" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
