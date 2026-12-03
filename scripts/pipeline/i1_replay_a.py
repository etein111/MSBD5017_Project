"""Config A — the free-text baseline, over a full replay window.

A is the "current practice" arm: the LLM writes a free-form analysis, not a
typed plan, and nothing is committed. Its only machine-readable output is the
trailer ``DIRECTION=<BUY|SELL|HOLD> CONFIDENCE=<0..1>``, parsed into a run
record with no ``signal_id`` and no commitment — so E1 reports ``V_commit = 0``
and ``V_posthoc``, and E2 can still compare A's directional hit rate to B/C.

    python scripts/i1_replay_a.py --dataset runs/b1/is-dataset-v1 --window is \\
        --model-url http://127.0.0.1:8100/v1 --out runs/replay

No guided decoding: A is free text by definition.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agent.llm import VLLMCaller  # noqa: E402
from agent.orchestrator import (  # noqa: E402
    SignalRequest,
    record_free_text,
    write_run_record,
)
from agent.profiles.runner import free_text_messages, parse_analysis  # noqa: E402
from data.replay import ENTRY_DELAY, HORIZON_BLOCKS, schedule  # noqa: E402
from scripts.pipeline.i1_replay_from_dataset import (  # noqa: E402
    build_item,
    forward_return,
    load_parent,
)

ASSETS = ("WETH", "WBTC")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--window", required=True, choices=("is", "oos"))
    parser.add_argument("--asset", action="append", choices=ASSETS)
    parser.add_argument("--model-url", required=True)
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)

    parent, records = load_parent(args.dataset)
    cutoffs = schedule(parent.start_block, parent.end_block)
    if args.limit:
        cutoffs = cutoffs[: args.limit]
    assets = tuple(args.asset) if args.asset else ASSETS
    window = args.window.upper()

    caller = VLLMCaller(args.model_url, model=args.model)
    rows: list[dict] = []
    errors = 0
    try:
        for cutoff in cutoffs:
            entry = cutoff + ENTRY_DELAY
            for asset in assets:
                try:
                    forward = forward_return(records, asset, entry, entry + HORIZON_BLOCKS)
                    item = build_item(parent, records, asset=asset, cutoff=cutoff, forward=forward)
                    content = caller.complete(free_text_messages(item.table), None)
                    analysis = parse_analysis(content)
                    request = SignalRequest(
                        run_id=f"free-A-{item.manifest.dataset_id}-{asset}",
                        config="A",
                        window=window,
                        manifest=item.manifest,
                        table=item.table,
                        entry_block=entry,
                        horizon_blocks=HORIZON_BLOCKS,
                        signal_timestamp=item.stamp,
                        manifest_uri=f"{item.manifest.storage}#{item.manifest.dataset_id}:{asset}",
                        cutoff_timestamp=None,
                        forward_return=item.forward,
                    )
                    record = record_free_text(request, analysis)
                    write_run_record(args.out, record)
                    rows.append(
                        {
                            "cutoff_block": cutoff,
                            "asset": asset,
                            "direction": record.direction,
                            "forward": None if item.forward is None else str(item.forward),
                            "signal_id": record.signal_id,
                            "committed": record.committed_at_block,
                        }
                    )
                    print(json.dumps(rows[-1]), flush=True)
                except Exception as exc:  # noqa: BLE001 - one bad completion must not stop the batch
                    errors += 1
                    rows.append(
                        {
                            "cutoff_block": cutoff,
                            "asset": asset,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
                    print(json.dumps(rows[-1]), flush=True)
    finally:
        caller.close()

    ok = [row for row in rows if "error" not in row]
    (args.out / "summary-A.json").write_text(
        json.dumps(
            {
                "window": window,
                "config": "A",
                "signals": len(ok),
                "errors": errors,
                "directions": dict(Counter(row["direction"] for row in ok)),
                "with_forward": sum(row["forward"] is not None for row in ok),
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
                "directions": dict(Counter(row["direction"] for row in ok)),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
