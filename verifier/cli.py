"""Command line: build the demo, index the ledger, verify and reproduce.

    python -m verifier.cli demo --out runs/demo
    python -m verifier.cli index --recording runs/demo/chain-recording.json \\
        --address 0x... --deploy-block 9000000 --to-block 9010000 --out runs/demo/events.jsonl
    python -m verifier.cli verify --bundle runs/demo/bundle \\
        --recording runs/demo/chain-recording.json --events runs/demo/events.jsonl
    python -m verifier.cli reproduce --bundle runs/demo/bundle \\
        --recording runs/demo/chain-recording.json --address 0x... \\
        --deploy-block 9000000 --to-block 9010000 --out runs/demo/reproduction.json

Exit codes: ``0`` every signal verified completely, ``1`` at least one did not,
``2`` the command could not run (bad arguments, missing files).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .chain import ChainReader, ChainRecording, JsonRpcChain, ProviderError
from .demo import CONTRACT_ADDRESS, DATA_CHAIN_ID, SETTLEMENT_CHAIN_ID, build
from .errors import MissingArtifact, VerifierError
from .indexer import EventIndexer, load_events, save_events
from .report import aggregate, render_report, write_json
from .reproduce import reproduce, reproduce_commitments
from .store import open_bundle
from .types import VerificationReport
from .verify import VerifyConfig, verify

__all__ = ["main"]

#: The demo deployment's address. Real deployments pass ``--address``.
DEFAULT_CONTRACT = CONTRACT_ADDRESS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m verifier.cli",
        description="Four-level verifier for the MSBD5017 PIT-trading project (Track C).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="build a synthetic bundle and verify it end to end")
    demo.add_argument("--out", default=Path("runs/demo"), type=Path)
    demo.add_argument("--quiet", action="store_true")
    demo.set_defaults(func=_cmd_demo)

    index = sub.add_parser("index", help="rebuild SignalCommitted events into a JSONL file")
    _add_chain_args(index)
    index.add_argument("--address", required=True)
    index.add_argument("--deploy-block", required=True, type=int)
    index.add_argument("--to-block", required=True, type=int)
    index.add_argument("--out", required=True, type=Path)
    index.set_defaults(func=_cmd_index)

    verify_cmd = sub.add_parser("verify", help="verify signals against a chain source")
    _add_bundle_args(verify_cmd)
    _add_chain_args(verify_cmd)
    verify_cmd.add_argument("--finality-depth", type=int, default=64)
    verify_cmd.set_defaults(func=_cmd_verify)

    reproduce_cmd = sub.add_parser(
        "reproduce", help="C7: index the ledger from the deploy block and verify every signal"
    )
    _add_bundle_args(reproduce_cmd)
    _add_chain_args(reproduce_cmd)
    reproduce_cmd.add_argument("--finality-depth", type=int, default=64)
    reproduce_cmd.set_defaults(func=_cmd_reproduce)

    return parser


def _add_bundle_args(parser: argparse.ArgumentParser) -> None:
    # str, not Path: Path("https://h/x") collapses to "https:/h/x", which
    # Bundle.open would then treat as a missing local directory.
    parser.add_argument(
        "--bundle", required=True, help="bundle directory, manifest path or https URL"
    )
    parser.add_argument("--events", type=Path, help="verify only these commitments")
    parser.add_argument("--address", default=DEFAULT_CONTRACT)
    parser.add_argument("--deploy-block", type=int)
    parser.add_argument("--to-block", type=int)
    parser.add_argument("--out", type=Path, help="write per-signal JSON here")
    parser.add_argument("--summary", type=Path, help="write the aggregate summary here")
    parser.add_argument(
        "--max-envelopes",
        type=int,
        default=0,
        help="cap on envelopes L1 re-fetches (0 = all; a real window has ~55k, "
        "so large runs must choose a sample size and report it)",
    )
    parser.add_argument("--quiet", action="store_true")


def _add_chain_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--recording",
        type=Path,
        help="chain-recording.json: offline replay, no network",
    )
    parser.add_argument(
        "--settlement-recording",
        type=Path,
        help="offline settlement chain only, while the data chain is read live",
    )
    parser.add_argument("--rpc-data-a", help="live JSON-RPC for the data chain")
    parser.add_argument(
        "--rpc-data-b",
        help="second, independent data provider (defaults to --rpc-data-a)",
    )
    parser.add_argument(
        "--rpc-settlement", help="JSON-RPC for the settlement chain (defaults to data-a)"
    )
    parser.add_argument("--data-chain-id", type=int, default=DATA_CHAIN_ID)
    parser.add_argument("--settlement-chain-id", type=int, default=SETTLEMENT_CHAIN_ID)


# --------------------------------------------------------------------- readers


def _readers(args: argparse.Namespace) -> tuple[ChainReader, ChainReader, ChainReader]:
    # A settlement recording may be combined with live data providers: replay-mode
    # commitments are not on Sepolia, but the dataset check is the expensive half
    # and it *can* be done against two real providers (C7).
    settlement = None
    settlement_recording = getattr(args, "settlement_recording", None)
    if settlement_recording:
        settlement = ChainRecording.load(settlement_recording).reader(args.settlement_chain_id)
    if getattr(args, "recording", None):
        recording = ChainRecording.load(args.recording)
        return (
            settlement or recording.reader(args.settlement_chain_id),
            recording.reader(args.data_chain_id),
            recording.reader(args.data_chain_id),
        )
    if not args.rpc_data_a:
        raise MissingArtifact(
            "a chain source (--recording, --settlement-recording + --rpc-data-a, "
            "or --rpc-data-a)"
        )
    data_a = JsonRpcChain(args.rpc_data_a, chain_id=args.data_chain_id, name="data-a")
    data_b = JsonRpcChain(
        args.rpc_data_b or args.rpc_data_a,
        chain_id=args.data_chain_id,
        name="data-b" if args.rpc_data_b else "data-a",
    )
    if settlement is None:
        settlement_url = getattr(args, "rpc_settlement", None) or args.rpc_data_a
        settlement = JsonRpcChain(
            settlement_url, chain_id=args.settlement_chain_id, name="settlement"
        )
    return settlement, data_a, data_b


def _report_lines(reports: list[VerificationReport]) -> tuple[list[str], dict]:
    lines = [render_report(report) for report in reports]
    return lines, aggregate(reports)


# -------------------------------------------------------------------- commands


def _cmd_demo(args: argparse.Namespace) -> int:
    scenario = build(args.out)
    print("NOTE: this bundle is synthetic (verifier.demo). It exercises the verifier;")
    print("      it is not a market result and must not be reported as one.")
    print()

    report = verify(
        scenario.commitment,
        bundle=scenario.bundle,
        settlement=scenario.settlement,
        data=scenario.data,
        independent=scenario.independent,
    )
    if not args.quiet:
        print(render_report(report))
        print()

    write_json(args.out / "report.json", report.to_dict())
    write_json(args.out / "summary.json", aggregate([report]))

    # The same bundle, re-verified the C7 way: rebuild the ledger from the deploy
    # block and verify every commitment found, with no knowledge of the run.
    commit_block = scenario.commitment.committed_at_block
    reproduction = reproduce(
        bundle_root=args.out / "bundle",
        settlement=scenario.settlement,
        data=scenario.data,
        independent=scenario.independent,
        address=CONTRACT_ADDRESS,
        deploy_block=commit_block,
        to_block=commit_block,
        source=str(args.out / "chain-recording.json"),
    )
    write_json(args.out / "reproduction.json", reproduction.summary)
    if not args.quiet:
        print()
        print("reproduction (C7, offline):")
        print(reproduction.render())
        print()

    ok = report.complete and reproduction.summary["complete"] == 1
    print(f"verdict: {report.verdict}")
    print(f"artifacts: {args.out}")
    return 0 if ok else 1


def _cmd_index(args: argparse.Namespace) -> int:
    settlement, _, _ = _readers(args)
    scan = EventIndexer(settlement, args.address, from_block=args.deploy_block).scan(
        args.to_block
    )
    save_events(args.out, list(scan.commitments))
    print(
        f"scanned blocks {scan.from_block}..{scan.to_block}: "
        f"{scan.logs_seen} logs, {len(scan.commitments)} commitments, "
        f"{scan.duplicates} duplicates -> {args.out}"
    )
    return 0


def _commitments(args: argparse.Namespace, settlement: ChainReader):
    if args.events:
        return load_events(args.events), "events file"
    if args.deploy_block is None or args.to_block is None:
        raise MissingArtifact("either --events, or --deploy-block with --to-block")
    indexer = EventIndexer(settlement, args.address, from_block=args.deploy_block)
    return list(indexer.scan(args.to_block).commitments), "live index"


def _cmd_verify(args: argparse.Namespace) -> int:
    settlement, data, independent = _readers(args)
    commitments, _ = _commitments(args, settlement)

    cache: dict = {}
    reports: list[VerificationReport] = []
    for commitment in commitments:
        report = verify(
            commitment,
            bundle=open_bundle(args.bundle),
            settlement=settlement,
            data=data,
            independent=independent,
            config=VerifyConfig(
                finality_depth=args.finality_depth, max_envelopes=args.max_envelopes
            ),
            cache=cache,
        )
        reports.append(report)
        if args.out:
            write_json(args.out / f"{commitment.signal_id}.json", report.to_dict())

    if not args.quiet:
        for line in _report_lines(reports)[0]:
            print(line)
            print()
    summary = aggregate(reports)
    if args.summary:
        write_json(args.summary, summary)
    if not args.quiet:
        print(
            f"{summary['complete']}/{summary['signals']} complete "
            f"(V_complete={summary['v_complete']:.3f}, V_partial={summary['v_partial']:.3f})"
        )
    return 0 if summary["complete"] == summary["signals"] else 1


def _cmd_reproduce(args: argparse.Namespace) -> int:
    settlement, data, independent = _readers(args)
    source = str(
        args.recording
        or args.settlement_recording
        or getattr(args, "rpc_data_a", None)
        or ""
    )
    if args.events:
        commitments = load_events(args.events)
        result = reproduce_commitments(
            bundle_root=args.bundle,
            commitments=commitments,
            settlement=settlement,
            data=data,
            independent=independent,
            finality_depth=args.finality_depth,
            max_envelopes=args.max_envelopes,
            source=source,
        )
    else:
        if args.deploy_block is None or args.to_block is None:
            raise MissingArtifact("either --events, or --deploy-block with --to-block")
        result = reproduce(
            bundle_root=args.bundle,
            settlement=settlement,
            data=data,
            independent=independent,
            address=args.address,
            deploy_block=args.deploy_block,
            to_block=args.to_block,
            finality_depth=args.finality_depth,
            max_envelopes=args.max_envelopes,
            source=source,
        )

    if not args.quiet:
        print(result.render())
        print()
    if args.out:
        write_json(args.out, result.summary)
    summary = result.summary
    for stage in summary["funnel"]:
        print(f"  {stage['stage']:<12} {stage['count']:>4}")
    print(f"V_complete={summary['v_complete']:.3f} V_partial={summary['v_partial']:.3f}")
    return 0 if summary["complete"] == summary["signals"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (MissingArtifact, ProviderError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except VerifierError as exc:  # pragma: no cover - defensive
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
