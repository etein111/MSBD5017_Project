"""I1 batch — every replay cutoff in one process, one command.

    python scripts/i1_replay_all.py \
        --dataset runs/b1/is-dataset-v1 --window is --config C --source rule \
        --out runs/replay

For each cutoff in B9's schedule (every 25,200 blocks, 36,100 blocks of history)
and each asset, this builds the pinned dataset, runs the pipeline, verifies it
and writes the run directory. The rule source is CPU-only; ``--source llm`` needs
a vLLM server and warms it up once before the loop.

One trial counter (``<out>/trials.json``) spans the whole batch, so DSR's ``N``
is monotonically auditable across signals and across reruns.

Output layout is what ``eval.replay`` reads:

    <out>/<config>/*.json              run-record/1.0
    <out>/commits/<config>/*.json      the eleven ledger arguments
    <out>/bundles/<config>/<run_id>/   the published bundle
    <out>/trials.json                  next trial index
    <out>/summary.json                 one line per signal
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agent.llm import VLLMCaller  # noqa: E402
from agent.orchestrator import TABLE_PATH, PlannedSignal  # noqa: E402
from data.replay import ENTRY_DELAY, HORIZON_BLOCKS, schedule  # noqa: E402
from schemas.envelope import DataEnvelope  # noqa: E402
from schemas.manifest import DatasetManifest  # noqa: E402
from schemas.plan import SignalPlan  # noqa: E402
from schemas.signal import SignalRecord  # noqa: E402
from scripts.pipeline.i1_gpu_demo import run_one  # noqa: E402
from scripts.pipeline.i1_replay_from_dataset import (  # noqa: E402
    EXPECTED_ENVELOPES,
    build_item,
    check_window,
    forward_return,
    load_parent,
)
from scripts.pipeline.i1_run import Item  # noqa: E402
from verifier.artifacts import table_from_payload  # noqa: E402

ASSETS = ("WETH", "WBTC")


class ReuseSource:
    """Config C's arm: B's plan and record, unchanged, plus an anchor.

    plan.md §B.3: C must not re-decide. Re-running the model could produce a
    different plan and would also double the trial count, so the batch reads B's
    committed artifacts out of its bundle and only adds the commitment.
    """

    name = "reuse"

    def __init__(self, plan: SignalPlan, record: SignalRecord) -> None:
        self.plan_obj = plan
        self.record = record

    def plan(self, table, *, created, horizon) -> PlannedSignal:
        return PlannedSignal(plan=self.plan_obj, source="reuse[B]", record=self.record)


def item_from_b(run_dir: Path, record: dict) -> tuple[Item, ReuseSource]:
    """Rebuild the ``Item`` for one B signal from its published bundle."""
    bundle = run_dir / "bundles" / "B" / record["run_id"]
    manifest = DatasetManifest.model_validate_json((bundle / "manifest.json").read_bytes())
    files = {entry.path: (bundle / entry.path).read_bytes() for entry in manifest.files}
    plan = SignalPlan.model_validate_json((bundle / "artifacts" / "plan.json").read_bytes())
    signal = SignalRecord.model_validate_json(
        (bundle / "artifacts" / "signal.json").read_bytes()
    )
    envelopes = tuple(
        DataEnvelope.model_validate_json(files[entry.path])
        for entry in manifest.files
        if entry.path.startswith("envelopes/")
    )
    forward = record.get("forward_return")
    item = Item(
        point={
            "dataset_id": manifest.dataset_id,
            "cutoff_block": manifest.cutoff_block,
            "entry_block": record["entry_block"],
            "horizon_end_block": record["entry_block"] + record["horizon_blocks"],
        },
        asset=record["asset"],
        manifest=manifest,
        table=table_from_payload(json.loads(files[TABLE_PATH])),
        table_bytes=files[TABLE_PATH],
        envelope_bytes={key: value for key, value in files.items() if key != TABLE_PATH},
        stamp=signal.signal_timestamp,
        forward=None if forward is None else Decimal(forward),
        envelopes=envelopes,
        decoded=None,
    )
    return item, ReuseSource(plan, signal)


def reuse_main(args) -> int:
    """Config C from B's bundles: same plan, same record, only the anchor added."""
    b_root = args.reuse_b
    records = [
        json.loads(path.read_text("utf-8"))
        for path in sorted((b_root / "B").glob("*.json"))
    ]
    if args.window:
        records = [record for record in records if record["window"] == args.window.upper()]
    if args.asset:
        records = [record for record in records if record["asset"] in args.asset]
    records = records[args.start :]
    if args.limit:
        records = records[: args.limit]
    if not records:
        raise SystemExit("no B records selected")
    print(f"reusing {len(records)} B records from {b_root}", flush=True)
    args.out.mkdir(parents=True, exist_ok=True)

    rows: list[dict] = []
    errors = 0
    started = time.perf_counter()
    for record in records:
        try:
            item, source = item_from_b(b_root, record)
            run, root = run_one(
                item,
                out=args.out,
                config="C",
                window=record["window"],
                source_name="reuse",
                model_url=None,
                model=None,
                manifest_uri=(
                    f"{item.manifest.storage}#{item.manifest.dataset_id}:{item.asset}"
                ),
                data_rpc=None,
                independent_rpc=None,
                echo=args.echo,
                plan_source=source,
                trial_index=record["trial_index"],
            )
        except Exception as exc:  # noqa: BLE001 - one bad signal must not stop the batch
            errors += 1
            row = {
                "b_run_id": record.get("run_id"),
                "asset": record.get("asset"),
                "error": f"{type(exc).__name__}: {exc}",
                "seconds": round(time.perf_counter() - started, 1),
            }
            rows.append(row)
            print(json.dumps(row), flush=True)
            continue
        row = {
            "run_id": run.request.run_id,
            "b_run_id": record["run_id"],
            "asset": item.asset,
            "signal_id": run.record.signal_id,
            "same_as_b": run.record.signal_id == record["signal_id"],
            "verdict": run.run_record.verdict,
            "trial_index": run.run_record.trial_index,
            "seconds": round(time.perf_counter() - started, 1),
        }
        rows.append(row)
        print(json.dumps(row), flush=True)

    ok = [row for row in rows if "error" not in row]
    (args.out / "summary-reuse.json").write_text(
        json.dumps(
            {
                "source": "reuse[B]",
                "signals": len(rows),
                "errors": errors,
                "same_as_b": sum(row["same_as_b"] for row in ok),
                "verdicts": dict(Counter(row["verdict"] for row in ok)),
                "rows": rows,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "signals": len(rows),
                "errors": errors,
                "same_as_b": sum(row["same_as_b"] for row in ok),
                "verdicts": dict(Counter(row["verdict"] for row in ok)),
                "out": str(args.out),
            },
            indent=2,
        )
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataset", type=Path, default=None)
    parser.add_argument("--window", choices=("is", "oos"), default=None)
    parser.add_argument("--asset", action="append", choices=ASSETS)
    parser.add_argument("--config", default="C", choices=("B", "C"))
    parser.add_argument("--source", default="rule", choices=("llm", "rule"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=0, help="stop after N cutoffs (0 = all)")
    parser.add_argument("--start", type=int, default=0, help="skip the first N cutoffs")
    parser.add_argument("--model-url", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--reuse-b",
        type=Path,
        default=None,
        help="anchor config C from this B output root (C must not re-decide)",
    )
    parser.add_argument(
        "--counter", type=Path, default=None,
        help="trial counter file (default <out>/trials.json); one per configuration",
    )
    parser.add_argument("--echo", action="store_true", help="print every traced step")
    args = parser.parse_args(argv)

    if args.reuse_b is not None:
        return reuse_main(args)
    if args.dataset is None or args.window is None:
        parser.error("give --dataset and --window, or --reuse-b")
    if args.config != "B":
        parser.error(
            "the producing arm is config B; config C must reuse it "
            "(run --config B first, then --reuse-b <out>)"
        )
    if args.source == "llm" and args.model_url is None:
        parser.error("--source llm requires --model-url")

    parent, records = load_parent(args.dataset)
    check_window(parent, args.window)
    cutoffs = schedule(parent.start_block, parent.end_block)
    if not records:
        parser.error("parent has no envelope files")
    assets = tuple(args.asset) if args.asset else ASSETS
    window = args.window.upper()
    span = cutoffs[args.start :]
    if args.limit:
        span = span[: args.limit]
    if not span:
        parser.error("no cutoffs selected")
    print(
        f"parent {parent.dataset_id} ({len(parent.files)} files), "
        f"{len(span)} cutoffs x {len(assets)} assets, source={args.source}",
        flush=True,
    )

    args.out.mkdir(parents=True, exist_ok=True)
    counter = args.counter or (args.out / "trials.json")
    counter.parent.mkdir(parents=True, exist_ok=True)
    if args.source == "llm":
        if args.model_url is None:
            parser.error("--source llm requires --model-url")
        warm = VLLMCaller(args.model_url, model=args.model, max_tokens=8)
        try:
            warm.complete([{"role": "user", "content": "Reply with OK."}], None)
            print("warmup: first completion done", flush=True)
        finally:
            warm.close()

    rows = []
    errors = 0
    started = time.perf_counter()
    for index, cutoff in enumerate(span, start=args.start):
        entry = cutoff + ENTRY_DELAY
        for asset in assets:
            try:
                forward = forward_return(records, asset, entry, entry + HORIZON_BLOCKS)
                item = build_item(
                    parent, records, asset=asset, cutoff=cutoff, forward=forward
                )
                if len(item.envelopes) != EXPECTED_ENVELOPES:
                    print(
                        f"WARNING: cutoff {cutoff} {asset} has "
                        f"{len(item.envelopes)} envelopes",
                        file=sys.stderr,
                    )
                run, root = run_one(
                    item,
                    out=args.out,
                    config=args.config,
                    window=window,
                    source_name=args.source,
                    model_url=args.model_url,
                    model=args.model,
                    manifest_uri=(
                        f"{item.manifest.storage}#{item.manifest.dataset_id}:{asset}"
                    ),
                    data_rpc=None,
                    independent_rpc=None,
                    echo=args.echo,
                    trial_counter=counter,
                )
            except Exception as exc:  # noqa: BLE001 - one bad signal must not stop the batch
                errors += 1
                rows.append(
                    {
                        "cutoff_index": index,
                        "cutoff_block": cutoff,
                        "asset": asset,
                        "error": f"{type(exc).__name__}: {exc}",
                        "seconds": round(time.perf_counter() - started, 1),
                    }
                )
                print(json.dumps(rows[-1]), flush=True)
                continue
            row = {
                "cutoff_index": index,
                "cutoff_block": cutoff,
                "asset": asset,
                "run_id": run.request.run_id,
                "direction": run.record.direction.value,
                "status": run.result.status,
                "forward": None if item.forward is None else str(item.forward),
                "verdict": run.run_record.verdict,
                "failure_code": run.run_record.failure_code,
                "trial_index": run.run_record.trial_index,
                "latest_step": str(root / "steps"),
                "seconds": round(time.perf_counter() - started, 1),
            }
            rows.append(row)
            print(json.dumps(row), flush=True)

    ok = [row for row in rows if "error" not in row]
    (args.out / "summary.json").write_text(
        json.dumps(
            {
                "window": window,
                "config": args.config,
                "source": args.source,
                "parent": parent.dataset_id,
                "signals": len(ok),
                "errors": errors,
                "verdicts": dict(Counter(row["verdict"] for row in ok)),
                "directions": dict(Counter(row["direction"] for row in ok)),
                "with_forward": sum(row["forward"] is not None for row in ok),
                "rows": rows,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "signals": len(ok),
                "errors": errors,
                "verdicts": dict(Counter(row["verdict"] for row in ok)),
                "directions": dict(Counter(row["direction"] for row in ok)),
                "with_forward": sum(row["forward"] is not None for row in ok),
                "seconds": round(time.perf_counter() - started, 1),
                "out": str(args.out),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
