"""I1 — produce, commit and (optionally) verify signals over a B9 replay window.

    python scripts/i1_run.py \
        --database runs/b1/is.sqlite --replay runs/b9/is --cas runs/b1/is-dataset-v1 \
        --out runs/replay --config B --source rule --asset WETH

For each replay point and asset this rebuilds the envelope set from the
backfill, decodes it into a metrics table, adds the table to the dataset
manifest (the C-line requirement, ``docs/track_c_handover.md`` §10.3), produces
a signal, records a simulated commitment, and writes the run directory described
in ``agent.orchestrator``.

``--source rule`` needs no GPU. ``--source llm`` needs a vLLM server at
``--model-url`` and makes one guided call per signal.

**The manifest's ``dataset_root`` differs from ``points.json`` after
``attach_table``.** B9's root covers the envelopes only; the committed dataset
must also include the table the executor read, otherwise L2 has no committed
input to replay against. I2 should consume the bundles written here, not
``points.json``'s roots.

**What this does not do:** it records commitments offline. Sending
``commitSignal`` on Sepolia is I3's job (``verifier.ledger.LedgerSubmitter``);
``--verify`` here is the C7-style check against live RPC, not a local proof.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Iterator, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agent.executor import compute_code_hash  # noqa: E402
from agent.llm import VLLMCaller  # noqa: E402
from agent.metrics.table import MetricsTable, build_table  # noqa: E402
from agent.orchestrator import (  # noqa: E402
    TABLE_PATH,
    LLMSource,
    OrchestratorError,
    RecordingSubmitter,
    RuleSource,
    SignalRequest,
    SignalRun,
    attach_table,
    run_signal,
    write_run_directory,
)
from agent.profiles import PROFILES, RunnerDeps  # noqa: E402
from data.quality import DecodedInputs, decode_inputs  # noqa: E402
from data.replay import read_config, select  # noqa: E402
from schemas.envelope import DataEnvelope  # noqa: E402
from schemas.manifest import DatasetManifest  # noqa: E402

ASSETS = ("WETH", "WBTC")


@dataclass(frozen=True)
class Item:
    """One (replay point, asset) pair, fully loaded and bound."""

    point: dict[str, Any]
    asset: str
    manifest: DatasetManifest
    table: MetricsTable
    table_bytes: bytes
    envelope_bytes: dict[str, bytes]
    stamp: str
    forward: Decimal
    #: The raw input and its decode, kept for tracing. Not used by the request.
    envelopes: tuple[DataEnvelope, ...] = ()
    decoded: DecodedInputs | None = None

    @property
    def cutoff(self) -> int:
        return int(self.point["cutoff_block"])

    @property
    def files(self) -> dict[str, bytes]:
        return {**self.envelope_bytes, TABLE_PATH: self.table_bytes}


def load_points(replay: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    summary = json.loads((replay / "points.json").read_text("utf-8"))
    return summary, list(summary["points"])


def items(
    database: Path, replay: Path, cas: Path, assets: Sequence[str]
) -> Iterator[Item]:
    """Yield one bound dataset per (point, asset)."""
    summary, points = load_points(replay)
    outcomes = {
        (entry["dataset_id"], entry["asset"]): entry
        for entry in json.loads((replay / "outcomes.json").read_text("utf-8"))
    }
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        backfill = read_config(db)
        for point in points:
            cutoff = int(point["cutoff_block"])
            envelopes = select(db, backfill, cutoff)
            header = next(e for e in envelopes if e.block_number == cutoff)
            stamp = datetime.fromtimestamp(header.block_timestamp, UTC).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            path = replay / "manifests" / f"{point['dataset_id']}.json"
            manifest = DatasetManifest.model_validate_json(path.read_bytes())
            manifest.verify_root()
            envelope_bytes = {
                entry.path: (cas / entry.path).read_bytes() for entry in manifest.files
            }
            for asset in assets:
                decoded = decode_inputs(envelopes, asset)
                table = build_table(
                    asset=asset,
                    as_of_block=cutoff,
                    snapshots=decoded.snapshots,
                    swaps=decoded.swaps,
                    borrow_rates=decoded.borrow_rates,
                )
                bound, table_bytes = attach_table(manifest, table)
                outcome = outcomes[(point["dataset_id"], asset)]
                forward = (
                    Decimal(str(outcome["exit_price"]))
                    / Decimal(str(outcome["entry_price"]))
                    - 1
                )
                yield Item(
                    point=point,
                    asset=asset,
                    manifest=bound,
                    table=table,
                    table_bytes=table_bytes,
                    envelope_bytes=envelope_bytes,
                    stamp=stamp,
                    forward=forward,
                    envelopes=tuple(envelopes),
                    decoded=decoded,
                )


def request_for(item: Item, *, config: str, window: str, source: str, uri: str) -> SignalRequest:
    point = item.point
    return SignalRequest(
        run_id=f"{source}-{config}-{point['dataset_id']}-{item.asset}",
        config=config,
        window=window,
        manifest=item.manifest,
        table=item.table,
        entry_block=int(point["entry_block"]),
        horizon_blocks=int(point["horizon_end_block"]) - int(point["entry_block"]),
        signal_timestamp=item.stamp,
        manifest_uri=uri,
        cutoff_timestamp=int(
            datetime.strptime(item.stamp, "%Y-%m-%dT%H:%M:%SZ")
            .replace(tzinfo=UTC)
            .timestamp()
        ),
        forward_return=item.forward,
    )


def source_for(request: SignalRequest, *, source: str, model_url: str | None):
    if source == "rule":
        return RuleSource()
    if model_url is None:
        raise OrchestratorError("--source llm requires --model-url")
    deps = RunnerDeps(
        model=VLLMCaller(model_url),
        dataset_id=request.manifest.dataset_id,
        dataset_root=request.manifest.dataset_root,
        chain_id=request.manifest.chain_id,
        cutoff_block_hash=request.manifest.cutoff_block_hash,
        entry_block=request.entry_block,
        signal_timestamp=request.signal_timestamp,
        horizon_blocks=request.horizon_blocks,
    )
    return LLMSource(PROFILES[request.config], deps)


def verify_run(
    paths: dict[str, Path],
    run: SignalRun,
    *,
    data_url: str,
    independent_url: str,
    settlement_url: str,
    settlement_chain_id: int,
    agent: str,
    finality_depth: int,
) -> tuple[str, str]:
    """C7-style check against live RPC. Returns ``(verdict, failure_code)``."""
    from verifier import Bundle, Commitment, JsonRpcChain, VerifyConfig, verify

    if run.run_record.committed_at_block is None:
        raise OrchestratorError("cannot verify a run with no recorded commit block")
    data = JsonRpcChain(data_url, chain_id=run.commit.data_chain_id, name="data")
    independent = JsonRpcChain(
        independent_url, chain_id=run.commit.data_chain_id, name="independent"
    )
    settlement = JsonRpcChain(
        settlement_url, chain_id=settlement_chain_id, name="settlement"
    )
    header = settlement.header(run.run_record.committed_at_block)
    commitment = Commitment(
        signal_id=run.commit.signal_id,
        agent=agent,
        dataset_root=run.commit.dataset_root,
        plan_hash=run.commit.plan_hash,
        signal_hash=run.commit.signal_hash,
        code_hash=run.commit.code_hash,
        data_chain_id=run.commit.data_chain_id,
        data_cutoff_block=run.commit.data_cutoff_block,
        data_cutoff_block_hash=run.commit.data_cutoff_block_hash,
        entry_block=run.commit.entry_block,
        horizon_end_block=run.commit.horizon_end_block,
        trial_index=run.run_record.trial_index or 0,
        manifest_uri=run.commit.manifest_uri,
        committed_at_block=run.run_record.committed_at_block,
        committed_at_timestamp=header.timestamp,
    )
    report = verify(
        commitment,
        bundle=Bundle.open(paths["bundle"]),
        settlement=settlement,
        data=data,
        independent=independent,
        config=VerifyConfig(
            finality_depth=finality_depth, local_code_hash=compute_code_hash()
        ),
    )
    return report.verdict, report.failure_code or ""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--database", required=True, type=Path, help="B1 backfill sqlite")
    parser.add_argument("--replay", required=True, type=Path, help="B9 output dir")
    parser.add_argument("--cas", required=True, type=Path, help="B3 dataset dir (envelopes/)")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--config", default="B", choices=sorted(PROFILES))
    parser.add_argument("--source", default="rule", choices=("rule", "llm"))
    parser.add_argument("--window", default="IS", choices=("IS", "OOS", "live"))
    parser.add_argument("--asset", action="append", choices=ASSETS)
    parser.add_argument("--model-url", default=None, help="vLLM base url (llm source)")
    parser.add_argument("--limit", type=int, default=0, help="stop after N signals")
    parser.add_argument("--verify", action="store_true", help="run the C7 check after writing")
    parser.add_argument("--data-rpc")
    parser.add_argument("--independent-rpc")
    parser.add_argument("--settlement-rpc")
    parser.add_argument("--settlement-chain-id", type=int, default=11_155_111)
    parser.add_argument("--agent", default="0x" + "a1" * 20)
    parser.add_argument("--finality-depth", type=int, default=64)
    args = parser.parse_args(argv)

    if args.verify and not (args.data_rpc and args.independent_rpc and args.settlement_rpc):
        parser.error("--verify needs --data-rpc, --independent-rpc and --settlement-rpc")

    assets = tuple(args.asset) if args.asset else ASSETS
    summary, _ = load_points(args.replay)
    uri_prefix = str(summary.get("storage", "dataset:"))
    written = 0
    verdicts: dict[str, int] = {}
    counter = args.out / "trials.json"
    for item in items(args.database, args.replay, args.cas, assets):
        request = request_for(
            item,
            config=args.config,
            window=args.window,
            source=args.source,
            uri=f"{uri_prefix}#{item.manifest.dataset_id}:{item.asset}",
        )
        cutoff_block = request.manifest.cutoff_block
        cutoff_ts = request.cutoff_timestamp or 0
        submitter = (
            None
            if args.config == "B"
            else RecordingSubmitter(
                counter_path=counter,
                timestamp=lambda block, ts=cutoff_ts, c=cutoff_block: ts + 12 * (block - c),
            )
        )
        run = run_signal(
            request,
            source_for(request, source=args.source, model_url=args.model_url),
            submitter=submitter,
        )
        paths = write_run_directory(args.out, run, files=item.files)
        if args.verify:
            try:
                verdict, code = verify_run(
                    paths,
                    run,
                    data_url=args.data_rpc,
                    independent_url=args.independent_rpc,
                    settlement_url=args.settlement_rpc,
                    settlement_chain_id=args.settlement_chain_id,
                    agent=args.agent,
                    finality_depth=args.finality_depth,
                )
            except Exception as exc:  # noqa: BLE001 - a provider outage is not a verdict
                # Replay commitments are simulated, so a live settlement chain
                # usually has no such block. Record it rather than aborting.
                print(f"verify skipped for {request.run_id}: {exc}", file=sys.stderr)
                verdict, code = "failed", "DATA_UNAVAILABLE"
            run = run.with_verdict(verdict, code)
            write_run_directory(args.out, run, files=item.files)
            verdicts[verdict] = verdicts.get(verdict, 0) + 1
        written += 1
        print(f"[{written}] {request.run_id} {run.record.direction.value} "
              f"{run.run_record.verdict or 'unverified'}")
        if args.limit and written >= args.limit:
            break

    print(json.dumps({"written": written, "verdicts": verdicts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
