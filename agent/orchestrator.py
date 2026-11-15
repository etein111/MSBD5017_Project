"""I1 — end-to-end orchestration: one pinned dataset to one committed signal.

Every piece already exists and is tested: Track B produces a ``DatasetManifest``
over envelopes; A1–A3 turn the same envelopes into a frozen ``MetricsTable``;
A4/A6 produce a ``SignalPlan`` (rule-based or LLM); A5 executes it into a
``SignalRecord``; Track C turns the record into the eleven ``commitSignal``
arguments. What was missing was the **composition** — and the run directory that
makes a run reproducible from files alone.

This module is that composition and nothing else:

* ``produce_signal``   plan -> execute -> record -> chain commit -> run record
* ``write_bundle``     manifest + envelopes + artifacts, in the layout the
                       verifier reads (``verifier.store.Bundle``)
* ``write_run_directory``  the three directories a run leaves behind

Four structural rules, each because it removes a class of bug:

**One table, one cutoff.** The request carries the manifest and the table;
``SignalRequest`` refuses a table whose cutoff or asset disagree with the
manifest. A signal built on a table the dataset does not attest is the one
failure the PIT argument cannot survive.

**The metrics table is part of the dataset.** ``write_bundle`` requires it in
``manifest.files[]`` and checks its bytes against the declared digest, rather
than silently adding it — adding it after the fact would change ``dataset_root``
under an existing commitment. ``attach_table`` is the explicit, tested way to
add it *before* anything is committed (C-line requirement,
``docs/track_c_handover.md`` §10.3).

**The plan source is a seam, not a branch.** plan.md §E.4 switches from a
hand-written rule to the LLM on 11-24; both are ``PlanSource`` and hand the
orchestrator a ``SignalPlan``. Nothing downstream knows which one ran, so the
commitment and verification code is literally the same code.

**Anchoring is injected.** ``run_signal`` takes a ``LedgerSubmitter`` and an
optional verifier callback; the defaults touch no network. ``RecordingSubmitter``
is the offline stand-in that makes a replay run carry a plausible commitment
height and trial index.

Dependency direction: ``agent`` -> ``verifier.ledger`` / ``verifier.store``.
That is intentional — I1 is the integration layer (plan.md §E.3), and Track C's
``build_chain_commit`` is the single source of truth for the eleven arguments
(C-line handover §8: "don't hand-assemble the ABI").
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from pydantic import ValidationError

from agent.baselines import decide_plans, rule_combo
from agent.executor import (
    EXECUTOR_VERSION,
    ExecutionResult,
    build_signal_record,
    compute_code_hash,
    execute,
)
from agent.metrics.table import MetricsTable
from agent.planner import PlanChoice
from agent.planner.prompt import PROMPT_VERSION
from agent.profiles.runner import FreeTextAnalysis, Profile, RunnerDeps
from agent.profiles.runner import produce as produce_profile
from schemas.canon import dataset_root, sha256_hex
from schemas.envelope import DataEnvelope
from schemas.manifest import DatasetManifest, FileEntry
from schemas.plan import BlockRef, SignalPlan
from schemas.signal import SignalRecord
from verifier.ledger import ChainCommit, LedgerSubmitter, build_chain_commit
from verifier.store import DirectoryStore
from verifier.types import DEFAULT_FINALITY_DEPTH

ORCHESTRATOR_VERSION = "orchestrator/1.0"
RUN_RECORD_VERSION = "run-record/1.0"
COMMIT_RECORD_VERSION = "i1-commit/1.0"

#: The table must be part of the dataset's ``files[]``.
TABLE_PATH = "artifacts/metrics_table.json"
PLAN_PATH = "artifacts/plan.json"
SIGNAL_PATH = "artifacts/signal.json"

CONFIGS: tuple[str, ...] = ("A", "B", "C", "L")
WINDOWS: tuple[str, ...] = ("IS", "OOS", "live")
_DIRECTIONS = ("BUY", "SELL", "HOLD")
_STATUSES = ("OK", "DATA_INCOMPLETE")
_HEX64 = re.compile(r"^0x[0-9a-f]{64}$")


class OrchestratorError(ValueError):
    """The request is internally inconsistent — a config error, not a bad signal."""


#: Called as ``trace(step, payload)`` at each pipeline boundary. The payload is
#: JSON-ready (``mode="json"`` dumps, no Decimals); a tracer may print it, write
#: one file per step, or ignore it. Tracing never changes a decision.
Trace = Callable[[str, Mapping[str, Any]], None]


def _emit(trace: Trace | None, step: str, payload: Mapping[str, Any]) -> None:
    if trace is not None:
        trace(step, payload)


# ------------------------------------------------------------------- planning


@dataclass(frozen=True)
class PlannedSignal:
    """What a ``PlanSource`` hands back. Only ``plan`` is required."""

    plan: SignalPlan
    source: str
    choice: PlanChoice | None = None
    result: ExecutionResult | None = None
    #: Typed sources already built the record; the orchestrator reuses it so the
    #: two halves cannot disagree about dataset identity.
    record: SignalRecord | None = None
    prompt_version: str = ""


@runtime_checkable
class PlanSource(Protocol):
    """The rule -> LLM seam (plan.md §E.4)."""

    name: str

    def plan(
        self, table: MetricsTable, *, created: BlockRef, horizon: int
    ) -> PlannedSignal: ...


class RuleSource:
    """The frozen two-condition rule (B10), run through the same executor.

    The rule is a baseline, not a second pipeline: it produces a ``SignalPlan``
    and the orchestrator commits it exactly like an LLM plan, so rule-plan and
    LLM-plan live runs share one commitment/verification path (plan.md §E.4).
    """

    name = "rule"

    def __init__(self, params: rule_combo.RuleParams | None = None) -> None:
        self.params = params

    def plan(self, table: MetricsTable, *, created: BlockRef, horizon: int) -> PlannedSignal:
        params = self.params or rule_combo.load_frozen()
        decision = decide_plans(
            "rule_combo",
            rule_combo.plans(params, table.asset, created, horizon),
            table,
            EXECUTOR_VERSION,
        )
        return PlannedSignal(
            plan=decision.plan,
            source=f"rule_combo[{params.candidate_id}]",
            result=decision.result,
        )


class LLMSource:
    """A typed A6 profile (B/C/L). The model is injected through ``RunnerDeps``."""

    name = "llm"

    def __init__(self, profile: Profile, deps: RunnerDeps) -> None:
        if profile.output.value != "signal-plan":
            raise OrchestratorError(
                f"profile {profile.id} emits free text; config A uses record_free_text"
            )
        self.profile = profile
        self.deps = deps

    def plan(self, table: MetricsTable, *, created: BlockRef, horizon: int) -> PlannedSignal:
        self._check_alignment(table, created, horizon)
        production = produce_profile(self.profile, table, self.deps)
        if production.plan is None or production.record is None:
            raise OrchestratorError(f"profile {self.profile.id} produced no plan/record")
        return PlannedSignal(
            plan=production.plan,
            source=f"llm[{self.profile.id}]",
            choice=production.choice,
            result=production.result,
            record=production.record,
            prompt_version=PROMPT_VERSION,
        )

    def _check_alignment(self, table: MetricsTable, created: BlockRef, horizon: int) -> None:
        if self.deps.horizon_blocks != horizon:
            raise OrchestratorError(
                f"profile deps horizon {self.deps.horizon_blocks} != request {horizon}"
            )
        if self.deps.chain_id != created.chain_id:
            raise OrchestratorError("profile deps chain does not match the dataset")
        if self.deps.cutoff_block_hash != created.block_hash:
            raise OrchestratorError("profile deps cutoff hash does not match the dataset")
        if table.as_of_block != created.block_number:
            raise OrchestratorError("profile deps are bound to a different cutoff")


# -------------------------------------------------------------------- request


@dataclass(frozen=True)
class SignalRequest:
    """One signal to produce, and the dataset identity it must be bound to."""

    run_id: str
    config: str
    window: str
    manifest: DatasetManifest
    table: MetricsTable
    entry_block: int
    horizon_blocks: int
    signal_timestamp: str
    manifest_uri: str
    cutoff_timestamp: int | None = None
    #: Known only after the horizon. ``None`` is valid: the evaluation format
    #: treats "not yet settled" as different from "zero".
    forward_return: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.run_id:
            raise OrchestratorError("run_id must be non-empty")
        if self.config not in CONFIGS:
            raise OrchestratorError(f"config {self.config!r} not in {CONFIGS}")
        if self.window not in WINDOWS:
            raise OrchestratorError(f"window {self.window!r} not in {WINDOWS}")
        if self.manifest.cutoff_block != self.table.as_of_block:
            raise OrchestratorError(
                f"table cutoff {self.table.as_of_block} != manifest cutoff "
                f"{self.manifest.cutoff_block}: the table is not the dataset's"
            )
        if self.table.asset not in self.manifest.assets:
            raise OrchestratorError(
                f"asset {self.table.asset!r} not in manifest assets "
                f"{self.manifest.assets}"
            )
        if self.entry_block <= self.manifest.cutoff_block:
            raise OrchestratorError(
                f"entry {self.entry_block} must follow cutoff {self.manifest.cutoff_block}"
            )
        if self.horizon_blocks <= 0:
            raise OrchestratorError("horizon_blocks must be positive")
        if not self.signal_timestamp:
            raise OrchestratorError("signal_timestamp must be non-empty")
        if not self.manifest_uri:
            raise OrchestratorError("manifest_uri must be non-empty")

    @property
    def created_at_block(self) -> BlockRef:
        return BlockRef(
            chain_id=self.manifest.chain_id,
            block_number=self.manifest.cutoff_block,
            block_hash=self.manifest.cutoff_block_hash,
        )

    @property
    def horizon_end_block(self) -> int:
        return self.entry_block + self.horizon_blocks


# ----------------------------------------------------------------- run record


@dataclass(frozen=True)
class RunRecord:
    """One line of ``run-record/1.0`` — the format ``eval.records`` consumes.

    Defined here rather than imported from ``eval`` so the producer does not
    depend on the evaluator (``eval/__init__`` pulls in the verifier demo). A
    test pins ``eval.records.SignalOutcome.from_dict(record.to_dict())``, so the
    two definitions cannot drift silently.
    """

    run_id: str
    config: str
    window: str
    asset: str
    cutoff_block: int
    entry_block: int
    horizon_blocks: int
    direction: str
    status: str
    forward_return: Decimal | None = None
    verdict: str = ""
    failure_code: str = ""
    signal_id: str = ""
    committed_at_block: int | None = None
    cutoff_timestamp: int | None = None
    commit_timestamp: int | None = None
    gas_used: int | None = None
    trial_index: int | None = None

    def __post_init__(self) -> None:
        if self.direction not in _DIRECTIONS:
            raise OrchestratorError(f"direction {self.direction!r} not in {_DIRECTIONS}")
        if self.status not in _STATUSES:
            raise OrchestratorError(f"status {self.status!r} not in {_STATUSES}")
        if self.signal_id and not _HEX64.match(self.signal_id):
            raise OrchestratorError(f"signal_id {self.signal_id!r} is not a 32-byte hash")
        if self.committed_at_block is not None and self.committed_at_block < self.cutoff_block:
            raise OrchestratorError("committed_at_block precedes the cutoff")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": RUN_RECORD_VERSION,
            "run_id": self.run_id,
            "config": self.config,
            "window": self.window,
            "asset": self.asset,
            "cutoff_block": self.cutoff_block,
            "entry_block": self.entry_block,
            "horizon_blocks": self.horizon_blocks,
            "direction": self.direction,
            "status": self.status,
            "forward_return": (
                None if self.forward_return is None else str(self.forward_return)
            ),
            "verdict": self.verdict,
            "failure_code": self.failure_code,
            "signal_id": self.signal_id,
            "committed_at_block": self.committed_at_block,
            "cutoff_timestamp": self.cutoff_timestamp,
            "commit_timestamp": self.commit_timestamp,
            "gas_used": self.gas_used,
            "trial_index": self.trial_index,
        }


@dataclass(frozen=True)
class SignalRun:
    """One produced signal, before or after submission and verification."""

    request: SignalRequest
    planned: PlannedSignal
    result: ExecutionResult
    record: SignalRecord
    commit: ChainCommit
    run_record: RunRecord

    def with_receipt(self, receipt: Mapping[str, Any]) -> SignalRun:
        block = _opt_int(receipt.get("block"))
        if block is None:
            raise OrchestratorError("submitter receipt has no commit block")
        cutoff = self.request.manifest.cutoff_block
        if not cutoff < block < self.request.horizon_end_block:
            raise OrchestratorError(
                f"commit block {block} must lie inside ({cutoff}, "
                f"{self.request.horizon_end_block})"
            )
        return replace(
            self,
            run_record=replace(
                self.run_record,
                committed_at_block=block,
                commit_timestamp=_opt_int(receipt.get("timestamp")),
                gas_used=_opt_int(receipt.get("gas_used")),
                trial_index=_opt_int(receipt.get("trial_index")),
            ),
        )

    def with_verdict(self, verdict: str, failure_code: str = "") -> SignalRun:
        return replace(
            self,
            run_record=replace(
                self.run_record, verdict=verdict, failure_code=failure_code
            ),
        )


# ------------------------------------------------------------------ producing


def produce_signal(
    request: SignalRequest, source: PlanSource, *, trace: Trace | None = None
) -> SignalRun:
    """Plan -> execute -> record -> chain commit -> run record. Touches no I/O."""
    _emit(
        trace,
        "request",
        {
            "run_id": request.run_id,
            "config": request.config,
            "window": request.window,
            "asset": request.table.asset,
            "dataset_id": request.manifest.dataset_id,
            "dataset_root": request.manifest.dataset_root,
            "cutoff_block": request.manifest.cutoff_block,
            "cutoff_block_hash": request.manifest.cutoff_block_hash,
            "entry_block": request.entry_block,
            "horizon_blocks": request.horizon_blocks,
            "manifest_uri": request.manifest_uri,
            "table_hash": request.table.table_hash(),
        },
    )
    planned = source.plan(
        request.table, created=request.created_at_block, horizon=request.horizon_blocks
    )
    _check_plan(planned.plan, request)
    _emit(
        trace,
        "plan",
        {
            "source": planned.source,
            "prompt_version": planned.prompt_version,
            "choice": (
                planned.choice.model_dump(mode="json")
                if planned.choice is not None
                else None
            ),
            "plan": planned.plan.model_dump(mode="json"),
            "plan_hash": planned.plan.plan_hash(),
        },
    )

    result = planned.result or execute(planned.plan, request.table, EXECUTOR_VERSION)
    _emit(trace, "result", result.to_dict())
    record = planned.record or build_signal_record(
        result,
        planned.plan,
        dataset_id=request.manifest.dataset_id,
        dataset_root=request.manifest.dataset_root,
        entry_block=request.entry_block,
        signal_timestamp=request.signal_timestamp,
    )
    if record.plan_hash != planned.plan.plan_hash():
        raise OrchestratorError(
            "the source's record does not belong to the plan it returned"
        )
    # The record must bind to the request, not to whatever the source's own
    # dependencies said. Otherwise a mis-wired source commits one entry block
    # while the run record reports another.
    if record.entry_block != request.entry_block:
        raise OrchestratorError(
            f"record entry {record.entry_block} != request {request.entry_block}"
        )
    if record.signal_timestamp != request.signal_timestamp:
        raise OrchestratorError(
            "record signal_timestamp differs from the request's"
        )
    if (record.dataset_id, record.dataset_root) != (
        request.manifest.dataset_id,
        request.manifest.dataset_root,
    ):
        raise OrchestratorError("record dataset identity differs from the manifest")
    _emit(trace, "record", record.model_dump(mode="json"))

    commit = build_chain_commit(
        record,
        manifest=request.manifest,
        code_hash=compute_code_hash(EXECUTOR_VERSION),
        horizon_end_block=request.horizon_end_block,
        manifest_uri=request.manifest_uri,
    )
    _emit(
        trace,
        "commit",
        {**commit.to_dict(), "calldata": "0x" + commit.calldata().hex()},
    )
    outcome = RunRecord(
        run_id=request.run_id,
        config=request.config,
        window=request.window,
        asset=request.table.asset,
        cutoff_block=request.manifest.cutoff_block,
        entry_block=request.entry_block,
        horizon_blocks=request.horizon_blocks,
        direction=record.direction.value,
        status=result.status,
        forward_return=request.forward_return,
        signal_id=record.signal_id,
        cutoff_timestamp=request.cutoff_timestamp,
    )
    _emit(trace, "run_record", outcome.to_dict())
    return SignalRun(
        request=request,
        planned=planned,
        result=result,
        record=record,
        commit=commit,
        run_record=outcome,
    )


def _check_plan(plan: SignalPlan, request: SignalRequest) -> None:
    if plan.asset != request.table.asset:
        raise OrchestratorError(
            f"plan asset {plan.asset!r} != table asset {request.table.asset!r}"
        )
    if plan.created_at_block != request.created_at_block:
        raise OrchestratorError(
            "plan is not bound to the dataset's cutoff block "
            f"({plan.created_at_block.block_number} != "
            f"{request.created_at_block.block_number})"
        )
    if plan.horizon_blocks != request.horizon_blocks:
        raise OrchestratorError(
            f"plan horizon {plan.horizon_blocks} != request {request.horizon_blocks}"
        )


def record_free_text(request: SignalRequest, analysis: FreeTextAnalysis) -> RunRecord:
    """Config A: no plan and no commitment, but a comparable direction and day."""
    if request.config != "A":
        raise OrchestratorError("free-text records are config A")
    return RunRecord(
        run_id=request.run_id,
        config="A",
        window=request.window,
        asset=request.table.asset,
        cutoff_block=request.manifest.cutoff_block,
        entry_block=request.entry_block,
        horizon_blocks=request.horizon_blocks,
        direction=analysis.direction.value,
        status="OK",
        forward_return=request.forward_return,
        cutoff_timestamp=request.cutoff_timestamp,
    )


def run_signal(
    request: SignalRequest,
    source: PlanSource,
    *,
    submitter: LedgerSubmitter | None = None,
    verifier: Callable[[SignalRun], tuple[str, str]] | None = None,
    trace: Trace | None = None,
) -> SignalRun:
    """Produce, then optionally submit and verify. Both are injected."""
    run = produce_signal(request, source, trace=trace)
    if submitter is not None:
        receipt = submitter.submit(run.commit)
        _emit(trace, "submission", dict(receipt))
        run = run.with_receipt(receipt)
    if verifier is not None:
        verdict, code = verifier(run)
        _emit(trace, "verdict", {"verdict": verdict, "failure_code": code})
        run = run.with_verdict(verdict, code)
    return run


# ------------------------------------------------------------------ anchoring


class RecordingSubmitter:
    """Offline stand-in for a wallet: a plausible height and a trial index.

    Replay runs send no transaction, but their records still need a commitment
    height: E1 computes ``V_commit`` from it and L0 checks it. The height must
    lie strictly between the cutoff and the horizon end and at least
    ``finality_depth`` blocks after the cutoff — otherwise the record attests a
    timeline the chain could not have produced.

    ``counter_path`` makes the trial index survive across processes: without it
    every batch restarts at 1 and DSR's ``N`` becomes unauditable. ``timestamp``
    supplies the commit block's header time (block -> unix seconds), so
    ``latency_seconds`` is measurable.
    """

    def __init__(
        self,
        *,
        commit_block: int | None = None,
        start_index: int = 1,
        finality_depth: int = DEFAULT_FINALITY_DEPTH,
        timestamp: Callable[[int], int] | None = None,
        counter_path: Path | str | None = None,
    ) -> None:
        self.commit_block = commit_block
        self.finality_depth = finality_depth
        self.timestamp = timestamp
        self._counter_path = Path(counter_path) if counter_path is not None else None
        self._next = start_index
        if self._counter_path is not None and self._counter_path.exists():
            self._next = int(json.loads(self._counter_path.read_text("utf-8"))["next"])

    def submit(self, commit: ChainCommit) -> dict[str, Any]:
        block = self.commit_block
        if block is None:
            # As late as the entry block, but never closer than finality.
            block = max(
                commit.entry_block, commit.data_cutoff_block + self.finality_depth
            )
        if not commit.data_cutoff_block < block < commit.horizon_end_block:
            raise OrchestratorError(
                f"commit block {block} must lie inside ({commit.data_cutoff_block}, "
                f"{commit.horizon_end_block})"
            )
        if block - commit.data_cutoff_block < self.finality_depth:
            raise OrchestratorError(
                f"commit is {block - commit.data_cutoff_block} blocks after the cutoff; "
                f"L0 needs {self.finality_depth}"
            )
        trial = self._next
        self._next += 1
        if self._counter_path is not None:
            self._counter_path.parent.mkdir(parents=True, exist_ok=True)
            self._counter_path.write_text(
                json.dumps({"next": self._next}) + "\n", encoding="utf-8"
            )
        return {
            "mode": "recorded",
            "block": block,
            "trial_index": trial,
            "gas_used": 0,
            "timestamp": None if self.timestamp is None else self.timestamp(block),
            "tx_hash": sha256_hex(f"i1-recorded:{commit.signal_id}:{trial}".encode()),
        }


# ---------------------------------------------------------------------- files


def attach_table(
    manifest: DatasetManifest,
    table: MetricsTable,
    *,
    table_bytes: bytes | None = None,
) -> tuple[DatasetManifest, bytes]:
    """Return ``(manifest, bytes)`` with the metrics table included in the dataset.

    This is the explicit way to satisfy the C-line requirement *before* anything
    is committed. It is idempotent: a manifest that already lists the table comes
    back unchanged (aside from re-validating the root).
    """
    raw = _table_bytes(table) if table_bytes is None else table_bytes
    entry = FileEntry(path=TABLE_PATH, sha256=sha256_hex(raw))
    files = [item for item in manifest.files if item.path != TABLE_PATH]
    files.append(entry)
    files.sort(key=lambda item: item.path)
    payload = manifest.model_dump(mode="json")
    payload["files"] = [item.model_dump(mode="json") for item in files]
    payload["dataset_root"] = dataset_root(
        item.model_dump(mode="json") for item in files
    )
    return DatasetManifest.model_validate(payload), raw


def write_bundle(
    root: Path | str,
    *,
    manifest: DatasetManifest,
    plan: SignalPlan,
    record: SignalRecord,
    files: Mapping[str, bytes],
) -> Path:
    """Write the bundle in the layout ``verifier.store.Bundle`` reads.

    ``files`` must be exactly the dataset the manifest attests: every declared
    path and nothing else, each matching its digest. The manifest is *not*
    rebuilt here — a bundle writer that recomputes the root would be able to
    publish a dataset that differs from the one that was committed.
    """
    declared = {item.path: item.sha256 for item in manifest.files}
    if TABLE_PATH not in declared:
        raise OrchestratorError(
            f"manifest.files must include {TABLE_PATH}: the verifier replays the "
            "committed table (docs/track_c_handover.md §10.3)"
        )
    missing = sorted(set(declared) - set(files))
    extra = sorted(set(files) - set(declared))
    if missing or extra:
        raise OrchestratorError(
            f"files do not match the manifest: missing={missing} extra={extra}"
        )
    for path, digest in declared.items():
        if not _file_matches(path, files[path], digest):
            raise OrchestratorError(
                f"{path} matches neither its file digest nor its envelope hash "
                f"({digest})"
            )

    target = Path(root)
    target.mkdir(parents=True, exist_ok=True)
    store = DirectoryStore(target)
    for path, raw in files.items():
        store.write_bytes(path, raw)
    store.write_json("manifest.json", manifest.model_dump(mode="json"))
    store.write_json(PLAN_PATH, plan.model_dump(mode="json"))
    store.write_json(SIGNAL_PATH, record.model_dump(mode="json"))
    return Path(root)


# ----------------------------------------------------------------- run directory


def write_run_directory(
    out_root: Path | str, run: SignalRun, *, files: Mapping[str, bytes]
) -> dict[str, Path]:
    """Write the three directories; ``<root>/<config>/*.json`` is I2's input.

    Layout::

        <root>/<config>/<run_id>.json          run-record/1.0 (evaluated by I2)
        <root>/commits/<config>/<run_id>.json  the eleven ledger arguments
        <root>/bundles/<config>/<run_id>/      the published bundle

    Bundles live outside ``<config>/`` on purpose: ``eval.records.load_run_dir``
    scans every ``*.json`` under a config directory, so a bundle there would be
    parsed as a run record and fail.
    """
    base = Path(out_root)
    config = run.request.config
    bundle = write_bundle(
        base / "bundles" / config / run.request.run_id,
        manifest=run.request.manifest,
        plan=run.planned.plan,
        record=run.record,
        files=files,
    )
    record_path = write_run_record(base, run.run_record)
    commit_path = write_commit(base / "commits", run)
    return {"bundle": bundle, "run_record": record_path, "commit": commit_path}


def write_run_record(root: Path | str, record: RunRecord) -> Path:
    path = Path(root) / record.config / f"{record.run_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def write_commit(root: Path | str, run: SignalRun) -> Path:
    path = Path(root) / run.request.config / f"{run.request.run_id}.json"
    payload = {
        "schema_version": COMMIT_RECORD_VERSION,
        "orchestrator_version": ORCHESTRATOR_VERSION,
        "run_id": run.request.run_id,
        "config": run.request.config,
        "window": run.request.window,
        "source": run.planned.source,
        "prompt_version": run.planned.prompt_version,
        "table_hash": run.request.table.table_hash(),
        "signal_id": run.record.signal_id,
        "commit": run.commit.to_dict(),
        "calldata": "0x" + run.commit.calldata().hex(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


# --------------------------------------------------------------------- helpers


def _table_bytes(table: MetricsTable) -> bytes:
    text = json.dumps(table.payload(), indent=2, sort_keys=True) + "\n"
    return text.encode("utf-8")


def _file_matches(path: str, raw: bytes, digest: str) -> bool:
    """Accept both digest conventions the project actually ships.

    ``verifier.demo`` declares ``sha256(file bytes)``. Track B's ``data.cas``
    declares the envelope's canonical hash, which excludes ``provider`` and
    ``fetched_at``; that is what the published B7 datasets' roots are built
    over. A bundle writer that only knew the first would reject every real
    dataset, so envelope files are checked both ways and other artifacts
    (the metrics table) only by their bytes.
    """
    declared = digest.lower()
    if sha256_hex(raw) == declared:
        return True
    if not path.startswith("envelopes/"):
        return False
    try:
        return DataEnvelope.model_validate_json(raw).envelope_hash() == declared
    except ValidationError:
        return False


def _opt_int(value: Any) -> int | None:
    return None if value is None else int(value)


__all__ = [
    "CONFIGS",
    "COMMIT_RECORD_VERSION",
    "ORCHESTRATOR_VERSION",
    "PLAN_PATH",
    "RUN_RECORD_VERSION",
    "SIGNAL_PATH",
    "TABLE_PATH",
    "WINDOWS",
    "LLMSource",
    "OrchestratorError",
    "PlanSource",
    "PlannedSignal",
    "RecordingSubmitter",
    "RuleSource",
    "RunRecord",
    "SignalRequest",
    "SignalRun",
    "Trace",
    "attach_table",
    "produce_signal",
    "record_free_text",
    "run_signal",
    "write_bundle",
    "write_commit",
    "write_run_directory",
    "write_run_record",
]
