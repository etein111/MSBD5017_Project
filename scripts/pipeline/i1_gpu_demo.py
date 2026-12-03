"""I1 GPU demo — the real pipeline on real data, with every intermediate traced.

    python scripts/i1_gpu_demo.py \
        --database runs/b1/is.sqlite --replay runs/b9/is --cas runs/b1/is-dataset-v1 \
        --model-url http://127.0.0.1:8100/v1 --config C --asset WETH --limit 1

What makes this different from ``i1_demo.py``: the data is the real B9 replay
window, the plan comes from the real Qwen2.5-7B via guided JSON, and **every**
boundary writes its payload to disk before the next step runs:

    01_dataset         what the run is pinned to
    02_envelopes       the raw RPC answers it may read
    03_decoded         snapshots / swaps / borrow rates
    04_table           the frozen integer table the executor sees
    05_prompt          the exact bytes handed to the model
    06_model_response  the raw completion and its latency
    07_plan            the choice + materialised SignalPlan
    08_result          ExecutionResult (status, direction, confidence, evidence)
    09_record          SignalRecord (signal_id and the hashes it binds)
    10_commit          the eleven commitSignal arguments + calldata
    11_submission      the recorded (offline) commitment height and trial index
    12_bundle          the files written for a third party
    13_verification    Track C's L0–L3 verdict, check by check
    14_run_record_final the record after submission and verification
    15_artifacts       every path, with byte sizes

Output: ``<out>/<run_id>/{trace.jsonl, steps/*.json}`` plus the standard run
directory (records/commits/bundles) that ``eval.replay`` reads.

Verification runs against a ``RecordedChain`` built from the same envelopes
(``same_capture=true``) unless ``--data-rpc``/``--independent-rpc`` are given;
the report says which one it was. The settlement chain is always recorded,
because replay sends no transaction — only a live run (I3) can support the
strong ``commit <= entry`` claim.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agent.llm import VLLMCaller  # noqa: E402
from agent.metrics.table import MetricsTable  # noqa: E402
from agent.orchestrator import (  # noqa: E402
    TABLE_PATH,
    LLMSource,
    OrchestratorError,
    PlanSource,
    RecordingSubmitter,
    RuleSource,
    SignalRun,
    Trace,
    run_signal,
    write_run_directory,
)
from agent.profiles import PROFILES, RunnerDeps  # noqa: E402
from data.quality import decode_inputs  # noqa: E402
from schemas.canon import sha256_hex  # noqa: E402
from schemas.envelope import DataEnvelope  # noqa: E402
from schemas.manifest import DatasetManifest  # noqa: E402
from scripts.pipeline.i1_run import Item, items, load_points, request_for  # noqa: E402
from verifier import Bundle, Commitment, DirectoryStore, artifacts, verify  # noqa: E402
from verifier.chain import JsonRpcChain, RecordedChain, call_key  # noqa: E402
from verifier.types import BlockHeader  # noqa: E402

SETTLEMENT_CHAIN_ID = 11_155_111


# --------------------------------------------------------------------- tracer


class Tracer:
    """One JSON file per step, an append-only JSONL, and a readable echo."""

    def __init__(self, root: Path, *, echo: bool = True) -> None:
        self.root = root
        self.steps_dir = root / "steps"
        self.steps_dir.mkdir(parents=True, exist_ok=True)
        self._log = (root / "trace.jsonl").open("w", encoding="utf-8", newline="\n")
        self._seq = 0
        self.echo = echo

    def __call__(self, step: str, payload: Mapping[str, Any]) -> None:
        self._seq += 1
        name = f"{self._seq:02d}_{step}"
        body = json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n"
        (self.steps_dir / f"{name}.json").write_text(body, encoding="utf-8")
        self._log.write(
            json.dumps(
                {"seq": self._seq, "step": step, "payload": payload},
                sort_keys=True,
                default=str,
            )
            + "\n"
        )
        self._log.flush()
        if self.echo:
            print(f"\n══ [{self._seq:02d}] {step} " + "═" * max(0, 58 - len(step)))
            for line in _summary(step, payload):
                print(f"   {line}")

    def close(self) -> None:
        self._log.close()


def _preview(value: Any, limit: int = 240) -> str:
    text = json.dumps(value, sort_keys=True, default=str)
    return text if len(text) <= limit else text[:limit] + f"… ({len(text)} chars)"


def _summary(step: str, p: Mapping[str, Any]) -> list[str]:
    if step == "dataset":
        end = p["entry_block"] + p["horizon_blocks"]
        return [
            f"dataset_id   {p['dataset_id']}",
            f"root         {p['dataset_root']}",
            f"cutoff       {p['cutoff_block']}  {p['cutoff_block_hash']}",
            f"entry/horizon {p['entry_block']} + {p['horizon_blocks']} -> {end}",
            f"files        {p['files']}  (metrics table included: {p['table_in_files']})",
        ]
    if step == "envelopes":
        lines = [
            f"count        {p['count']}  {p['by_method']}",
            f"blocks       {p['first_block']} … {p['last_block']}",
        ]
        for e in p["sample"]:
            lines.append(
                f"{e['method']:<18} block {e['block_number']:<12} "
                f"{e['response_bytes']:>8} B  params {_preview(e['params'], 120)}"
            )
        return lines
    if step == "decoded":
        return [
            f"snapshots    {p['snapshots']}   swaps {p['swaps']}   "
            f"borrow_rates {p['borrow_rates']}   liq_changes {p['liquidity_changes']}",
            f"first/last   {p['first_block']} … {p['last_block']}",
            f"last sample  {_preview(p['last_snapshot'], 200)}",
        ]
    if step == "table":
        lines = [
            f"table_hash   {p['table_hash']}",
            f"asset/cutoff {p['asset']} @ {p['as_of_block']}, interval {p['interval']}, "
            f"{p['samples']} samples",
        ]
        for column in p["columns"]:
            lines.append(
                f"{column['metric']:<18}[{column['window']:<5}] = "
                f"{column['latest']:>14}  ({column['unit']})"
            )
        return lines
    if step == "prompt":
        guided = "yes" if p["guided_schema"] else "no"
        lines = [f"model        {p['model']}  {p['base_url']}", f"guided       {guided}"]
        for message in p["messages"]:
            lines.append(f"--- {message['role']} ---")
            lines.extend(f"    {line}" for line in message["content"].splitlines())
        return lines
    if step == "model_response":
        return [
            f"latency      {p['latency_s']} s",
            "content:",
            *[f"    {line}" for line in str(p["content"]).splitlines()],
        ]
    if step == "request":
        return [
            f"run/config   {p['run_id']}  config {p['config']}  window {p['window']}",
            f"dataset      {p['dataset_id']}  {p['dataset_root']}",
            f"blocks       cutoff {p['cutoff_block']} -> entry {p['entry_block']} "
            f"(+{p['horizon_blocks']} = {p['entry_block'] + p['horizon_blocks']})",
            f"table_hash   {p['table_hash']}",
            f"manifest_uri {p['manifest_uri']}",
        ]
    if step == "plan":
        choice = p["choice"]
        if choice:
            picked = (
                f"template={choice.get('template_id')} "
                f"direction={choice.get('direction')} theta={choice.get('theta')}"
            )
        else:
            picked = "— (rule source, no PlanChoice)"
        lines = [
            f"source       {p['source']}  (prompt {p['prompt_version'] or '—'})",
            f"choice       {picked}",
            f"plan_hash    {p['plan_hash']}",
        ]
        for condition in p["plan"]["rule"]["conditions"]:
            lines.append(
                f"condition    {condition['lhs']} {condition['op']} {condition['rhs']}"
            )
        return lines
    if step == "result":
        return [
            f"status       {p['status']}",
            f"direction    {p['direction']}   confidence {p['confidence']:.4f}",
            f"evidence     {[(e['feature'], e['value']) for e in p['evidence']]}",
            f"detail       {p['detail'] or '—'}",
        ]
    if step == "record":
        return [
            f"signal_id    {p['signal_id']}",
            f"binds        plan={p['plan_hash'][:18]}…  dataset={p['dataset_root'][:18]}…",
            f"blocks       cutoff {p['cutoff_block']} -> entry {p['entry_block']}",
            f"direction    {p['direction']}   horizon {p['horizon_blocks']}",
        ]
    if step == "commit":
        lines = [f"{key:<22} {value}" for key, value in p.items() if key != "calldata"]
        lines.append(f"{'calldata':<22} {len(p['calldata']) // 2 - 1} bytes  "
                     f"{p['calldata'][:74]}…")
        return lines
    if step == "submission":
        return [f"{key:<22} {value}" for key, value in p.items()]
    if step in ("bundle", "artifacts"):
        lines = [
            f"{p['count']} files, {p['bytes'] / 1e6:.1f} MB",
            f"full list    {p['listing']}",
        ]
        for path, size in list(p["sample"].items())[:6]:
            lines.append(f"  {path:<58} {size:>9} B")
        if p["count"] > 6:
            lines.append(f"  … {p['count'] - 6} more")
        return lines
    if step == "verification":
        lines = [f"verdict      {p['verdict']}   checkable={p['checkable']}"]
        for level, body in p["levels"].items():
            failed = [c for c in body["checks"] if not c["ok"]]
            mark = "ok" if body["ok"] else (body["code"] or "fail")
            lines.append(f"{level}           {mark}  ({len(body['checks'])} checks)")
            for check in failed:
                lines.append(f"   ✗ {check['name']}: {check['detail']}")
        lines.extend(f"note         {note}" for note in p["notes"])
        return lines
    if step in ("run_record", "run_record_final"):
        return [f"{key:<22} {value}" for key, value in p.items() if key != "schema_version"]
    return [_preview(p)]


class TracingModel:
    """Wraps a ``ModelCaller`` and records the prompt and the raw answer."""

    def __init__(self, caller: VLLMCaller, trace: Trace) -> None:
        self.caller = caller
        self.trace = trace

    def complete(
        self, messages: list[dict[str, str]], guided: dict[str, Any] | None
    ) -> str:
        self.trace(
            "prompt",
            {
                "model": self.caller.model,
                "base_url": self.caller.base_url,
                "messages": messages,
                "guided_schema": guided,
            },
        )
        started = time.perf_counter()
        content = self.caller.complete(messages, guided)
        self.trace(
            "model_response",
            {
                "model": self.caller.model,
                "latency_s": round(time.perf_counter() - started, 3),
                "content": content,
            },
        )
        return content


# ------------------------------------------------------------------ recorded chain


def recorded_data_chain(envelopes: Sequence[DataEnvelope], *, name: str = "cas") -> RecordedChain:
    blocks: dict[int, BlockHeader] = {}
    calls: dict[str, Any] = {}
    for envelope in envelopes:
        block = blocks.setdefault(
            envelope.block_number,
            BlockHeader(
                chain_id=1,
                number=envelope.block_number,
                hash=envelope.block_hash,
                timestamp=envelope.block_timestamp,
            ),
        )
        if block.hash != envelope.block_hash:
            raise OrchestratorError(
                f"two block hashes at {envelope.block_number}: {block.hash} != "
                f"{envelope.block_hash}"
            )
        key = call_key(envelope.method, envelope.params, envelope.block_number)
        if key in calls and calls[key] != envelope.response:
            raise OrchestratorError(
                f"two answers for {envelope.method} at {envelope.block_number}"
            )
        calls[key] = envelope.response
    return RecordedChain(chain_id=1, blocks=blocks, calls=calls, name=name)


def recorded_settlement(
    commit_block: int, cutoff_block: int, cutoff_timestamp: int
) -> tuple[RecordedChain, int]:
    """A one-block settlement capture at the recorded commit height.

    Replay sends no transaction, so there is no real ``SignalCommitted`` log to
    read. The header is synthetic and the report's settlement provider says
    ``recorded-settlement``; a live run (I3) replaces this with the indexer.
    """
    timestamp = cutoff_timestamp + 12 * (commit_block - cutoff_block)
    header = BlockHeader(
        chain_id=SETTLEMENT_CHAIN_ID,
        number=commit_block,
        hash=sha256_hex(f"i1-replay-settlement:{commit_block}".encode()),
        timestamp=timestamp,
    )
    chain = RecordedChain(
        chain_id=SETTLEMENT_CHAIN_ID, blocks={commit_block: header}, name="recorded-settlement"
    )
    return chain, timestamp


def verify_run(
    run: SignalRun,
    bundle_path: Path,
    *,
    envelopes: Sequence[DataEnvelope],
    cutoff_timestamp: int,
    data_rpc: str | None,
    independent_rpc: str | None,
):
    block = run.run_record.committed_at_block
    if block is None:
        raise OrchestratorError("cannot verify a run with no recorded commit block")
    cutoff = run.commit.data_cutoff_block
    settlement, commit_timestamp = recorded_settlement(block, cutoff, cutoff_timestamp)
    if (data_rpc is None) != (independent_rpc is None):
        raise OrchestratorError(
            "give both --data-rpc and --independent-rpc, or neither"
        )
    if data_rpc:
        data = JsonRpcChain(data_rpc, chain_id=1, name="data")
        independent = JsonRpcChain(independent_rpc, chain_id=1, name="independent")
    else:
        data = recorded_data_chain(envelopes, name="cas")
        independent = data.copy(name="cas-independent")
    commitment = Commitment(
        signal_id=run.commit.signal_id,
        agent="0x" + "a1" * 20,
        dataset_root=run.commit.dataset_root,
        plan_hash=run.commit.plan_hash,
        signal_hash=run.commit.signal_hash,
        code_hash=run.commit.code_hash,
        data_chain_id=run.commit.data_chain_id,
        data_cutoff_block=cutoff,
        data_cutoff_block_hash=run.commit.data_cutoff_block_hash,
        entry_block=run.commit.entry_block,
        horizon_end_block=run.commit.horizon_end_block,
        trial_index=run.run_record.trial_index or 1,
        manifest_uri=run.commit.manifest_uri,
        committed_at_block=block,
        committed_at_timestamp=commit_timestamp,
    )
    return verify(
        commitment,
        bundle=Bundle(DirectoryStore(bundle_path)),
        settlement=settlement,
        data=data,
        independent=independent,
    )


# ------------------------------------------------------------------- pipeline


def _table_trace(table: MetricsTable) -> dict[str, Any]:
    return {
        "table_hash": table.table_hash(),
        "asset": table.asset,
        "as_of_block": table.as_of_block,
        "interval": table.interval,
        "samples": len(table.sample_blocks),
        "columns": [
            {
                "metric": column.metric,
                "window": column.window_blocks,
                "unit": column.unit,
                "scale": column.scale,
                "latest": table.value(column.metric, column.window_blocks),
            }
            for column in table.columns()
        ],
        "payload": table.payload(),
    }


def _envelope_brief(envelope: DataEnvelope) -> dict[str, Any]:
    raw = json.dumps(envelope.response, sort_keys=True, default=str)
    return {
        "method": envelope.method,
        "block_number": envelope.block_number,
        "params": envelope.params,
        "response_bytes": len(raw),
        "response_preview": raw[:280] + ("…" if len(raw) > 280 else ""),
    }


def item_from_dataset(dataset: Path) -> Item:
    """Load the directory ``scripts/i1_fetch_real.py`` wrote."""
    meta = json.loads((dataset / "meta.json").read_text("utf-8"))
    manifest = DatasetManifest.model_validate_json((dataset / "manifest.json").read_bytes())
    files = {entry.path: (dataset / entry.path).read_bytes() for entry in manifest.files}
    envelopes = tuple(
        DataEnvelope.model_validate_json(files[entry.path])
        for entry in manifest.files
        if entry.path.startswith("envelopes/")
    )
    table = artifacts.table_from_payload(json.loads(files[TABLE_PATH]))
    try:
        decoded = decode_inputs(envelopes, meta["asset"])
    except ValueError as exc:
        # The committed table is what the pipeline uses; the decode is only for
        # the trace's step 03. Say so rather than failing the run.
        print(f"warning: cannot decode inputs for tracing: {exc}", file=sys.stderr)
        decoded = None
    forward = meta.get("forward")
    return Item(
        point=meta["point"],
        asset=meta["asset"],
        manifest=manifest,
        table=table,
        table_bytes=files[TABLE_PATH],
        envelope_bytes={key: value for key, value in files.items() if key != TABLE_PATH},
        stamp=meta["stamp"],
        forward=None if forward is None else Decimal(forward),
        envelopes=envelopes,
        decoded=decoded,
    )


def _listing(root: Path, name: str, files: dict[str, int]) -> dict[str, Any]:
    """Counts + a sample in the trace; the full list goes to its own file."""
    path = root / f"{name}.json"
    path.write_text(json.dumps(files, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    ordered = sorted(files.items())
    return {
        "count": len(ordered),
        "bytes": sum(size for _, size in ordered),
        "sample": dict(ordered[:50]),
        "listing": str(path),
    }


def _allocate_trial(path: Path) -> int:
    """Take the next trial index from a durable counter (one per configuration)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    nxt = int(json.loads(path.read_text("utf-8"))["next"]) if path.exists() else 1
    path.write_text(json.dumps({"next": nxt + 1}) + "\n", encoding="utf-8")
    return nxt


def run_one(
    item: Item,
    *,
    out: Path,
    config: str,
    window: str,
    source_name: str,
    model_url: str | None,
    model: str | None,
    manifest_uri: str,
    data_rpc: str | None,
    independent_rpc: str | None,
    echo: bool,
    trial_counter: Path | None = None,
    plan_source: PlanSource | None = None,
    trial_index: int | None = None,
) -> tuple[SignalRun, Path]:
    run_id = f"{source_name}-{config}-{item.point['dataset_id']}-{item.asset}"
    root = out / run_id
    tracer = Tracer(root, echo=echo)
    try:
        tracer(
            "dataset",
            {
                "dataset_id": item.manifest.dataset_id,
                "dataset_root": item.manifest.dataset_root,
                "cutoff_block": item.manifest.cutoff_block,
                "cutoff_block_hash": item.manifest.cutoff_block_hash,
                "entry_block": int(item.point["entry_block"]),
                "horizon_blocks": int(item.point["horizon_end_block"])
                - int(item.point["entry_block"]),
                "files": len(item.manifest.files),
                "table_in_files": any(
                    entry.path == "artifacts/metrics_table.json"
                    for entry in item.manifest.files
                ),
            },
        )
        tracer(
            "envelopes",
            {
                "count": len(item.envelopes),
                "by_method": dict(Counter(e.method for e in item.envelopes)),
                "first_block": min(e.block_number for e in item.envelopes),
                "last_block": max(e.block_number for e in item.envelopes),
                "sample": [_envelope_brief(e) for e in item.envelopes[:4]],
            },
        )
        if item.decoded is not None:
            decoded = item.decoded
            tracer(
                "decoded",
                {
                    "snapshots": len(decoded.snapshots),
                    "swaps": len(decoded.swaps),
                    "borrow_rates": len(decoded.borrow_rates),
                    "liquidity_changes": len(decoded.liquidity_changes),
                    "first_block": decoded.snapshots[0].block_number,
                    "last_block": decoded.snapshots[-1].block_number,
                    "last_snapshot": asdict(decoded.snapshots[-1]),
                },
            )
        tracer("table", _table_trace(item.table))

        request = request_for(
            item,
            config=config,
            window=window,
            source=source_name,
            uri=manifest_uri,
        )
        if plan_source is None:
            if source_name == "rule":
                plan_source = RuleSource()
            else:
                if model_url is None:
                    raise OrchestratorError("--source llm requires --model-url")
                deps = RunnerDeps(
                    model=TracingModel(VLLMCaller(model_url, model=model), tracer),
                    dataset_id=request.manifest.dataset_id,
                    dataset_root=request.manifest.dataset_root,
                    chain_id=request.manifest.chain_id,
                    cutoff_block_hash=request.manifest.cutoff_block_hash,
                    entry_block=request.entry_block,
                    signal_timestamp=request.signal_timestamp,
                    horizon_blocks=request.horizon_blocks,
                )
                plan_source = LLMSource(PROFILES[config], deps)

        cutoff_block = request.manifest.cutoff_block
        cutoff_ts = request.cutoff_timestamp or 0

        def commit_time(block: int) -> int:
            # Replay has no settlement chain; 12 s per block is the same clock
            # the recorded settlement header uses.
            return cutoff_ts + 12 * (block - cutoff_block)

        trial = trial_index
        if trial is None and trial_counter is not None:
            trial = _allocate_trial(trial_counter)

        run = run_signal(
            request,
            plan_source,
            # Config B is the un-anchored arm: it must not get a commitment.
            # Its decision still consumes a trial, so DSR's N counts every call.
            submitter=(
                None
                if config == "B"
                else RecordingSubmitter(
                    timestamp=commit_time,
                    start_index=1 if trial is None else trial,
                )
            ),
            trace=tracer,
        )
        if trial is not None:
            run = replace(
                run, run_record=replace(run.run_record, trial_index=trial)
            )
        paths = write_run_directory(out, run, files=item.files)
        tracer(
            "bundle",
            _listing(
                root,
                "bundle-files",
                {
                    str(path.relative_to(paths["bundle"])): path.stat().st_size
                    for path in sorted(paths["bundle"].rglob("*"))
                    if path.is_file()
                },
            ),
        )

        report = None
        if run.run_record.committed_at_block is None:
            tracer(
                "verification",
                {
                    "verdict": "",
                    "checkable": False,
                    "levels": {},
                    "notes": ["config B carries no commitment, so L0-L3 cannot run"],
                },
            )
        else:
            report = verify_run(
                run,
                paths["bundle"],
                envelopes=item.envelopes,
                cutoff_timestamp=cutoff_ts,
                data_rpc=data_rpc,
                independent_rpc=independent_rpc,
            )
        if report is not None:
            tracer(
                "verification",
                {
                    "verdict": report.verdict,
                    "checkable": report.checkable,
                    "levels": {
                        level: {
                            "ok": result.ok,
                            "code": result.code,
                            "checks": [
                                {
                                    "name": check.name,
                                    "ok": check.ok,
                                    "code": check.code,
                                    "detail": check.detail,
                                }
                                for check in result.checks
                            ],
                        }
                        for level, result in report.levels.items()
                    },
                    "notes": list(report.notes),
                },
            )
            run = run.with_verdict(report.verdict, report.failure_code or "")
            paths = write_run_directory(out, run, files=item.files)
        tracer("run_record_final", run.run_record.to_dict())
        written = {
            str(paths["run_record"]): paths["run_record"].stat().st_size,
            str(paths["commit"]): paths["commit"].stat().st_size,
        }
        for path in sorted(paths["bundle"].rglob("*")):
            if path.is_file():
                written[str(path)] = path.stat().st_size
        written[str(root / "trace.jsonl")] = (root / "trace.jsonl").stat().st_size
        tracer("artifacts", _listing(root, "artifact-files", written))
        return run, root
    finally:
        tracer.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataset", type=Path, default=None,
                        help="prepared dataset dir from scripts/i1_fetch_real.py")
    parser.add_argument("--database", type=Path, default=None)
    parser.add_argument("--replay", type=Path, default=None)
    parser.add_argument("--cas", type=Path, default=None)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--config", default="C", choices=("B", "C"))
    parser.add_argument("--source", default="llm", choices=("llm", "rule"))
    parser.add_argument("--window", default="IS", choices=("IS", "OOS"))
    parser.add_argument("--asset", default="WETH", choices=("WETH", "WBTC"))
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--model-url", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--data-rpc", default=None)
    parser.add_argument("--independent-rpc", default=None)
    parser.add_argument("--quiet", action="store_true", help="write the trace but do not echo")
    args = parser.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    if args.dataset is not None:
        stream = iter([item_from_dataset(args.dataset)])
        storage = f"file://{args.dataset.as_posix()}"
    else:
        if not (args.database and args.replay and args.cas):
            parser.error("give --dataset, or all of --database/--replay/--cas")
        summary, _ = load_points(args.replay)
        storage = str(summary.get("storage", "dataset:"))
        stream = items(args.database, args.replay, args.cas, (args.asset,))

    results = []
    counter = args.out / "trials.json"
    if args.source == "llm":
        if args.model_url is None:
            parser.error("--source llm requires --model-url")
        # The first request pays for CUDA-graph capture (~8 s in job 782414).
        # Warm up outside the trace so E3 latency is not biased by it.
        caller = VLLMCaller(args.model_url, model=args.model, max_tokens=8)
        try:
            caller.complete([{"role": "user", "content": "Reply with OK."}], None)
            print("warmup: first completion done (excluded from the trace)")
        except Exception as exc:  # noqa: BLE001 - warmup is best-effort
            print(f"warmup failed (continuing): {exc}", file=sys.stderr)
        finally:
            caller.close()
    try:
        for index, item in enumerate(stream):
            if index >= args.limit:
                break
            run, root = run_one(
                item,
                out=args.out,
                config=args.config,
                window=args.window,
                source_name=args.source,
                model_url=args.model_url,
                model=args.model,
                manifest_uri=f"{storage}#{item.manifest.dataset_id}:{item.asset}",
                data_rpc=args.data_rpc,
                independent_rpc=args.independent_rpc,
                echo=not args.quiet,
                trial_counter=counter,
            )
            results.append((run, root))
    finally:
        close = getattr(stream, "close", None)
        if close is not None:
            close()

    print("\n" + "=" * 78)
    print("summary")
    print("=" * 78)
    for run, root in results:
        print(
            f"{run.request.run_id:<52} {run.record.direction.value:<5} "
            f"{run.run_record.verdict or '—':<9} trace: {root / 'trace.jsonl'}"
        )
    print()
    print("Every step's payload is in <run>/steps/*.json; the same stream is trace.jsonl.")
    print("Then: python -m eval.replay --runs", args.out, "--out", args.out / "eval")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
