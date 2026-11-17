"""L0–L3: the four checks, each with its own failure class.

The ladder is the contribution (plan.md §B.4.3), so each level states what it
proves and — in the same breath — what it does not:

L0 **temporal** — the declared cutoff block exists, is canonical, was final when
the commitment landed, and the block order is legal. Proves the *timing* of the
claim; proves nothing about the data being used.

L1 **data integrity** — every manifest file hashes to its declared digest, every
envelope re-fetches to the same bytes on an independent provider, and the recomputed
``dataset_root`` equals the one on-chain. Proves the committed dataset is the
chain's history at the declared height; proves nothing about what the agent read.

L2 **pipeline replay** — the plan hashes to the committed ``planHash``, the
``codeHash`` names an executor we have, and that executor reproduces the decision
from the committed table. Proves the signal is the deterministic output of the
stated plan; proves nothing about whether the plan was a good idea.

L3 **signal consistency** — the signal's own digest, its derived ``signal_id`` and
every decision-bearing field agree with the commitment and with the replay. Proves
the record was not swapped after the fact; proves nothing about predictive value.

A level that fails stops the ladder: reporting "L3 passed" when L1 did not would
be meaningless, and the funnel in E1 counts the deepest level reached.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from agent.executor import ExecutionResult, ExecutorError, execute
from agent.metrics.table import MetricsTable
from schemas import DataEnvelope, DatasetManifest, SignalPlan, SignalRecord
from schemas.canon import sha256_hex, sha256_payload

from . import artifacts
from .chain import ChainError, ChainReader, DataUnavailable, RecordedChain
from .commitment import derive_signal_id, signal_hash
from .errors import FailureCode
from .store import Bundle
from .types import (
    DEFAULT_FINALITY_DEPTH,
    BlockHeader,
    Check,
    Commitment,
    LevelResult,
    level_result,
)

__all__ = [
    "DEFAULT_HORIZON_BOUNDS",
    "IntegrityStats",
    "check_data_integrity",
    "check_pipeline",
    "check_signal",
    "check_temporal",
    "cross_check_note",
    "select_envelopes",
]

#: plan.md §C.5: ``horizonEndBlock - entryBlock`` must sit in this range.
DEFAULT_HORIZON_BOUNDS: tuple[int, int] = (100, 216_000)

#: Ethereum's post-merge slot time. Used only to convert a data-chain block span
#: into a duration when the commitment lives on a *different* chain, where block
#: heights are not comparable (Sepolia ~12.1M vs mainnet ~26.4M).
SECONDS_PER_BLOCK = 12


def _ok(name: str, detail: str = "") -> Check:
    return Check(name=name, ok=True, detail=detail)


def _bad(name: str, code: FailureCode, detail: str) -> Check:
    return Check(name=name, ok=False, code=code, detail=detail)


# ----------------------------------------------------------------------- L0


def check_temporal(
    commitment: Commitment,
    *,
    settlement: ChainReader,
    data: ChainReader,
    manifest: DatasetManifest | None = None,
    finality_depth: int = DEFAULT_FINALITY_DEPTH,
    horizon_bounds: tuple[int, int] = DEFAULT_HORIZON_BOUNDS,
) -> LevelResult:
    """L0 — could the declared input time even have preceded the commitment?

    ``settlement`` supplies the block that carries the commitment (Sepolia);
    ``data`` supplies the cutoff block (Ethereum mainnet). Using the wrong reader
    for either is the classic way to "verify" a timeline that never existed, so
    the two are separate arguments rather than one duck-typed client.

    **Two chains, two clocks.** Heights on the data chain and the settlement chain
    are not comparable: Sepolia's height (~12.1M in 2026) is far below mainnet's
    (~26.4M), so ``commit_block - cutoff`` is negative for a real commitment. When
    ``commitment.data_chain_id != settlement.chain_id`` the two order checks
    (``l0.finalized`` and ``l0.commit_before_horizon``) therefore compare block
    *timestamps*, using Ethereum's fixed 12 s slot time to turn the policy's block
    depth into a duration. The detail string says which mode ran. The same-chain
    path keeps the exact block comparisons, so replay fixtures are unchanged.

    What L0 cannot check across chains: the strong live claim ``commit <= entry``
    in *blocks*. The ledger contract compares ``block.number`` (Sepolia) against
    ``entryBlock`` (mainnet), which is always true — that check is inert and must
    be reported as such. The live submitter enforces ``commit <= entry`` against
    the mainnet head before sending and records that head in its receipt.
    """
    checks: list[Check] = []
    if commitment.data_chain_id != data.chain_id:
        raise ValueError(
            f"commitment declares data chain {commitment.data_chain_id} but the data "
            f"reader serves chain {data.chain_id}"
        )

    cutoff = commitment.data_cutoff_block
    try:
        cutoff_header = data.header(cutoff)
    except DataUnavailable as exc:
        return level_result(
            "L0",
            [_bad("l0.cutoff_block_exists", FailureCode.DATA_UNAVAILABLE, str(exc))],
        )
    checks.append(_ok("l0.cutoff_block_exists", f"block {cutoff} = {cutoff_header.hash}"))

    if cutoff_header.hash != commitment.data_cutoff_block_hash:
        checks.append(
            _bad(
                "l0.cutoff_block_hash",
                FailureCode.HASH_MISMATCH,
                f"on-chain {commitment.data_cutoff_block_hash} != canonical {cutoff_header.hash}",
            )
        )
    else:
        checks.append(_ok("l0.cutoff_block_hash"))

    if manifest is not None:
        if manifest.chain_id != commitment.data_chain_id:
            checks.append(
                _bad(
                    "l0.manifest_chain",
                    FailureCode.HASH_MISMATCH,
                    f"manifest chain {manifest.chain_id} != committed {commitment.data_chain_id}",
                )
            )
        else:
            checks.append(_ok("l0.manifest_chain"))
        if manifest.cutoff_block != cutoff:
            checks.append(
                _bad(
                    "l0.manifest_cutoff",
                    FailureCode.HASH_MISMATCH,
                    f"manifest cutoff {manifest.cutoff_block} != committed {cutoff}",
                )
            )
        else:
            checks.append(_ok("l0.manifest_cutoff"))
        if manifest.cutoff_block_hash != commitment.data_cutoff_block_hash:
            checks.append(
                _bad(
                    "l0.manifest_cutoff_hash",
                    FailureCode.HASH_MISMATCH,
                    "manifest and commitment disagree on the cutoff block hash",
                )
            )
        else:
            checks.append(_ok("l0.manifest_cutoff_hash"))

    try:
        commit_header = settlement.header(commitment.committed_at_block)
    except DataUnavailable as exc:
        return level_result(
            "L0", [*checks, _bad("l0.commit_block_exists", FailureCode.DATA_UNAVAILABLE, str(exc))]
        )
    checks.append(_ok("l0.commit_block_exists", f"block {commitment.committed_at_block}"))

    if commit_header.timestamp != commitment.committed_at_timestamp:
        checks.append(
            _bad(
                "l0.commit_timestamp",
                FailureCode.HASH_MISMATCH,
                f"indexer recorded {commitment.committed_at_timestamp}, header says "
                f"{commit_header.timestamp}",
            )
        )
    else:
        checks.append(_ok("l0.commit_timestamp"))

    depth = commitment.committed_at_block - cutoff
    # Cross-chain commitments (mainnet cutoff, Sepolia settlement) cannot compare
    # block numbers: Sepolia's height is ~12.1M while mainnet's is ~26.4M, so the
    # block difference is meaningless and can be negative. Compare the chains'
    # own timestamps instead, using Ethereum's fixed 12 s slot time to turn the
    # policy's block depth into a duration. Which mode ran is printed in the
    # check detail so a report can distinguish a block proof from a time bound.
    same_chain = commitment.data_chain_id == settlement.chain_id
    if same_chain:
        if depth < finality_depth:
            checks.append(
                _bad(
                    "l0.finalized",
                    FailureCode.NOT_FINALIZED,
                    f"commit was {depth} blocks after the cutoff, needs {finality_depth}",
                )
            )
        else:
            checks.append(_ok("l0.finalized", f"{depth} blocks"))
    else:
        finality_seconds = finality_depth * SECONDS_PER_BLOCK
        waited = commit_header.timestamp - cutoff_header.timestamp
        if waited < finality_seconds:
            checks.append(
                _bad(
                    "l0.finalized",
                    FailureCode.NOT_FINALIZED,
                    f"commit is {waited}s after the cutoff; across chains the cutoff must be "
                    f"{finality_seconds}s old ({finality_depth} blocks x {SECONDS_PER_BLOCK}s)",
                )
            )
        else:
            checks.append(
                _ok(
                    "l0.finalized",
                    f"{waited}s after the cutoff (cross-chain; needs {finality_seconds}s)",
                )
            )

    if not cutoff_header.timestamp < commit_header.timestamp:
        checks.append(
            _bad(
                "l0.cutoff_before_commit",
                FailureCode.BLOCK_ORDER_INVALID,
                f"cutoff ts {cutoff_header.timestamp} >= commit ts {commit_header.timestamp}",
            )
        )
    else:
        checks.append(_ok("l0.cutoff_before_commit"))

    if not cutoff < commitment.entry_block < commitment.horizon_end_block:
        checks.append(
            _bad(
                "l0.block_order",
                FailureCode.BLOCK_ORDER_INVALID,
                f"need cutoff {cutoff} < entry {commitment.entry_block} < "
                f"horizon_end {commitment.horizon_end_block}",
            )
        )
    else:
        checks.append(_ok("l0.block_order"))

    if same_chain:
        if not commitment.committed_at_block < commitment.horizon_end_block:
            checks.append(
                _bad(
                    "l0.commit_before_horizon",
                    FailureCode.BLOCK_ORDER_INVALID,
                    f"commit at {commitment.committed_at_block} is not before horizon end "
                    f"{commitment.horizon_end_block}",
                )
            )
        else:
            checks.append(_ok("l0.commit_before_horizon"))
    else:
        # Same reasoning as ``l0.finalized``: compare time, not height. The
        # horizon's wall-clock length is the data-chain block span at 12 s.
        horizon_seconds = (commitment.horizon_end_block - cutoff) * SECONDS_PER_BLOCK
        elapsed = commit_header.timestamp - cutoff_header.timestamp
        if elapsed >= horizon_seconds:
            checks.append(
                _bad(
                    "l0.commit_before_horizon",
                    FailureCode.BLOCK_ORDER_INVALID,
                    f"commit is {elapsed}s after the cutoff but the horizon ends at "
                    f"{horizon_seconds}s; the outcome was already observable",
                )
            )
        else:
            checks.append(
                _ok(
                    "l0.commit_before_horizon",
                    f"{elapsed}s < horizon {horizon_seconds}s (cross-chain)",
                )
            )

    low, high = horizon_bounds
    if not low <= commitment.horizon_blocks <= high:
        checks.append(
            _bad(
                "l0.horizon_bounds",
                FailureCode.BLOCK_ORDER_INVALID,
                f"horizon {commitment.horizon_blocks} outside [{low}, {high}]",
            )
        )
    else:
        checks.append(_ok("l0.horizon_bounds", f"{commitment.horizon_blocks} blocks"))

    return level_result("L0", checks)


# ----------------------------------------------------------------------- L1


def check_data_integrity(
    commitment: Commitment,
    *,
    manifest: DatasetManifest,
    bundle: Bundle,
    data: ChainReader,
    independent: ChainReader,
    max_envelopes: int = 0,
    cache: dict[Any, Any] | None = None,
) -> tuple[LevelResult, IntegrityStats]:
    """L1 — is the committed dataset the chain's history at that height?

    ``data`` is the provider used for canonical headers; ``independent`` is the
    *second* provider used to re-fetch every envelope. When an envelope disagrees
    with ``independent``, the verifier asks ``data`` as a tiebreaker:

    * both agree with the envelope → content confirmed, continue;
    * ``independent`` differs but ``data`` matches → ``PROVIDER_DIVERGENCE``:
      two nodes disagree, which is news about the infrastructure, not about the
      operator (plan.md §G R8);
    * both differ from the envelope → ``HASH_MISMATCH``: the committed bytes are
      not what the chain says.

    This triage is the only place in the system where a mismatch is *not* treated
    as tampering, and it exists because a false accusation of tampering is worse
    than a missed one for this project's claim.

    **Scale.** Every file's digest is checked, but re-fetching every envelope is an
    RPC call per envelope per provider. A real window here is ~55,000 envelopes, so
    per-signal full re-fetch is hours of work; ``max_envelopes`` bounds it and the
    returned :class:`IntegrityStats` says exactly how much was checked. Sampling is
    a weaker claim than a full re-fetch and is reported as such, never silently.

    ``cache`` carries block headers across signals in one batch run; the same block
    is read by many envelopes and there is no reason to ask twice.
    """
    checks: list[Check] = []

    recomputed = manifest.computed_root()
    if recomputed != manifest.dataset_root:
        checks.append(
            _bad(
                "l1.manifest_root_internal",
                FailureCode.HASH_MISMATCH,
                f"manifest declares {manifest.dataset_root}, recomputes {recomputed}",
            )
        )
    else:
        checks.append(_ok("l1.manifest_root_internal", manifest.dataset_root))

    if manifest.dataset_root != commitment.dataset_root:
        checks.append(
            _bad(
                "l1.dataset_root_onchain",
                FailureCode.HASH_MISMATCH,
                f"manifest root {manifest.dataset_root} != committed {commitment.dataset_root}",
            )
        )
    else:
        checks.append(_ok("l1.dataset_root_onchain"))

    envelopes: list[tuple[str, dict]] = []
    files_ok = 0
    missing: list[str] = []
    mismatched: list[str] = []
    content_only = 0

    for entry in manifest.files:
        try:
            raw = bundle.read(entry.path)
        except Exception as exc:  # MissingArtifact or transport
            missing.append(f"{entry.path}: {exc}")
            continue
        payload = _parse_json(raw)
        if not _file_digest_matches(payload, raw, entry.sha256):
            mismatched.append(
                f"{entry.path}: declared {entry.sha256[:18]}…, file digest "
                f"{sha256_hex(raw)[:18]}…, envelope hash "
                f"{(_envelope_hash(payload) or '—')[:18]}…"
            )
            continue
        files_ok += 1
        if isinstance(payload, dict) and payload.get("schema_version") == "data-envelope/1.0":
            envelopes.append((entry.path, payload))
        else:
            # A non-envelope artifact (e.g. the metrics table) is content-addressed
            # only: it has no chain answer to re-fetch. Its digest is inside
            # dataset_root, so it is still committed before the signal.
            content_only += 1

    # One aggregate check per concern, not one per file: a 55k-envelope dataset
    # would otherwise produce a 55k-line report, which nobody can read and which
    # hides the one line that matters.
    if missing:
        checks.append(
            _bad(
                "l1.files_present",
                FailureCode.MISSING_MANIFEST,
                f"{len(missing)} file(s) unavailable; first: " + "; ".join(missing[:3]),
            )
        )
    if mismatched:
        checks.append(
            _bad(
                "l1.file_digests",
                FailureCode.HASH_MISMATCH,
                f"{len(mismatched)} file(s) do not match the manifest; first: "
                + "; ".join(mismatched[:3]),
            )
        )
    if not missing and not mismatched:
        checks.append(
            _ok(
                "l1.file_digests",
                f"{files_ok} files match "
                f"({len(envelopes)} envelopes, {content_only} content-addressed artifacts)",
            )
        )

    total = len(envelopes)
    selected = select_envelopes(envelopes, manifest.dataset_root, max_envelopes)
    # Aggregate per-envelope outcomes instead of appending two checks per
    # envelope. A real window is ~55,000 envelopes, so the naive form produced
    # ~110,000 lines per signal: unreadable, and it buries the one line that
    # matters. Passing envelopes collapse to one count; failures keep a few
    # examples per failure class, because the class (not the file) is the finding.
    verified = 0
    failure_counts: Counter[FailureCode] = Counter()
    failure_examples: dict[FailureCode, list[str]] = {}
    for path, payload in selected:
        envelope = artifacts.validate_envelope(payload, where=f"envelope {path}")
        envelope_checks = _check_envelope(
            envelope, commitment, manifest, data, independent, cache=cache
        )
        failures = [check for check in envelope_checks if not check.ok]
        if not failures:
            verified += 1
            continue
        for check in failures:
            failure_counts[check.code] += 1
            examples = failure_examples.setdefault(check.code, [])
            if len(examples) < _MAX_FAILURE_EXAMPLES:
                examples.append(check.detail or check.name)

    if verified:
        checks.append(
            _ok(
                "l1.envelopes_verified",
                f"{verified}/{len(selected)} envelopes re-fetched and matched",
            )
        )
    for code, count in failure_counts.items():
        examples = failure_examples[code]
        checks.append(
            _bad(
                f"l1.envelope_{code.value.lower()}",
                code,
                f"{count} envelope check(s) failed with {code.value}; first: "
                + "; ".join(examples),
            )
        )

    if total == 0:
        checks.append(
            _bad(
                "l1.envelopes_present",
                FailureCode.MISSING_MANIFEST,
                "manifest lists no data envelopes",
            )
        )
    elif len(selected) < total:
        checks.append(
            _ok(
                "l1.envelopes_present",
                f"re-fetched {len(selected)} of {total} envelopes — deterministic sample "
                f"keyed by dataset_root, not chosen by the operator",
            )
        )
    else:
        checks.append(_ok("l1.envelopes_present", f"all {total} envelopes re-fetched"))

    stats = IntegrityStats(
        envelopes_total=total,
        envelopes_checked=len(selected),
        files_checked=files_ok,
        sampled=len(selected) < total,
        advice=(
            f"{total} envelopes: full re-fetch is honest but slow. Pass --max-envelopes "
            f"to verify a deterministic sample instead, and report the sample size."
            if total > _UNSAMPLED_WARNING_THRESHOLD and max_envelopes <= 0
            else ""
        ),
    )
    return level_result("L1", checks), stats


@dataclass(frozen=True)
class IntegrityStats:
    """How much of the dataset L1 actually re-fetched.

    Reported next to every verdict. A verifier that quietly checked 1% of the data
    and printed "L1 PASS" would be making a claim it did not test.
    """

    envelopes_total: int
    envelopes_checked: int
    files_checked: int
    sampled: bool
    advice: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "envelopes_total": self.envelopes_total,
            "envelopes_checked": self.envelopes_checked,
            "files_checked": self.files_checked,
            "sampled": self.sampled,
            "advice": self.advice,
        }


#: Above this many envelopes, a full re-fetch is minutes-to-hours per signal.
_UNSAMPLED_WARNING_THRESHOLD = 1_000

#: How many failing-envelope details are kept per failure class. The count is
#: always reported; the examples exist so a reader can see *what kind* of answer
#: broke without the report growing with the dataset.
_MAX_FAILURE_EXAMPLES = 3


def select_envelopes(
    envelopes: list[tuple[str, dict]], dataset_root: str, max_envelopes: int
) -> list[tuple[str, dict]]:
    """All envelopes, or a deterministic sample of them.

    ``max_envelopes <= 0`` means "check everything" — the only setting that gives a
    *proof* rather than a probabilistic statement, so it is the default.

    Sampling is keyed by ``(dataset_root, path)`` and sorted, which makes it:

    * **reproducible** — every third party draws the same sample;
    * **not operator-controlled** — which envelopes get checked is decided by the
      committed root, so an operator cannot arrange for the dirty ones to be skipped;
    * **disclosed** — the count is in the report and in the E1 table.
    """
    if max_envelopes <= 0 or max_envelopes >= len(envelopes):
        return list(envelopes)
    ordered = sorted(
        envelopes, key=lambda item: sha256_payload({"root": dataset_root, "path": item[0]})
    )
    return ordered[:max_envelopes]


def _check_envelope(
    envelope: DataEnvelope,
    commitment: Commitment,
    manifest: DatasetManifest,
    data: ChainReader,
    independent: ChainReader,
    *,
    cache: dict[Any, Any] | None = None,
) -> list[Check]:
    checks: list[Check] = []

    if envelope.chain_id != manifest.chain_id:
        return [
            _bad(
                "l1.envelope_chain",
                FailureCode.HASH_MISMATCH,
                f"{envelope.method}@{envelope.block_number} on chain {envelope.chain_id}",
            )
        ]

    if envelope.block_number > manifest.cutoff_block:
        # The leakage positive control lands here: an envelope read after the
        # cutoff is inside the committed dataset but outside the declared window.
        return [
            _bad(
                "l1.envelope_after_cutoff",
                FailureCode.PIT_VIOLATION,
                f"{envelope.method} read block {envelope.block_number} > cutoff "
                f"{manifest.cutoff_block}",
            )
        ]

    try:
        header = _header(envelope.block_number, data, cache)
    except DataUnavailable as exc:
        return [_bad("l1.envelope_block_header", FailureCode.DATA_UNAVAILABLE, str(exc))]

    if header.hash != envelope.block_hash:
        checks.append(
            _bad(
                "l1.envelope_block_hash",
                FailureCode.HASH_MISMATCH,
                f"block {envelope.block_number}: envelope {envelope.block_hash} != canonical "
                f"{header.hash}",
            )
        )
    elif header.timestamp != envelope.block_timestamp:
        checks.append(
            _bad(
                "l1.envelope_block_timestamp",
                FailureCode.HASH_MISMATCH,
                f"block {envelope.block_number}: envelope ts {envelope.block_timestamp} != "
                f"header ts {header.timestamp}",
            )
        )
    else:
        checks.append(_ok("l1.envelope_block_header", f"block {envelope.block_number}"))

    expected = sha256_payload(envelope.response)
    try:
        refetched = independent.call_at(envelope.method, envelope.params, envelope.block_number)
    except DataUnavailable as exc:
        # One provider down is an infrastructure fact, not a verdict. Prefer to
        # report it than to claim a confirmation we do not have.
        try:
            first = data.call_at(envelope.method, envelope.params, envelope.block_number)
        except DataUnavailable:
            return [*checks, _bad("l1.refetch", FailureCode.DATA_UNAVAILABLE, str(exc))]
        if sha256_payload(first) == expected:
            checks.append(
                _bad(
                    "l1.independent_refetch",
                    FailureCode.DATA_UNAVAILABLE,
                    f"second provider could not serve block {envelope.block_number}: {exc}",
                )
            )
        else:
            checks.append(
                _bad(
                    "l1.refetch",
                    FailureCode.HASH_MISMATCH,
                    f"neither the first provider nor the envelope matches at block "
                    f"{envelope.block_number}",
                )
            )
        return checks

    if sha256_payload(refetched) == expected:
        checks.append(_ok("l1.refetch", f"block {envelope.block_number}"))
        return checks

    # Disagreement: ask the first provider before naming a cause. A provider that
    # cannot answer this method at all (flashbots, for example, whitelists block
    # headers but not eth_call) leaves the cause unattributable; that is an
    # infrastructure finding, not evidence of tampering.
    try:
        first = data.call_at(envelope.method, envelope.params, envelope.block_number)
    except ChainError:
        first = None
    if first is not None and sha256_payload(first) == expected:
        checks.append(
            _bad(
                "l1.refetch",
                FailureCode.PROVIDER_DIVERGENCE,
                f"providers disagree at block {envelope.block_number}; the envelope matches "
                f"the first provider, so this is infrastructure, not tampering",
            )
        )
    else:
        checks.append(
            _bad(
                "l1.refetch",
                FailureCode.HASH_MISMATCH,
                f"committed response does not match either provider at block "
                f"{envelope.block_number}",
            )
        )
    return checks


# ----------------------------------------------------------------------- L2


def check_pipeline(
    commitment: Commitment,
    *,
    plan: SignalPlan,
    table: MetricsTable,
    executor_version: str,
    local_code_hash: str,
) -> tuple[LevelResult, ExecutionResult | None]:
    """L2 — is the signal the deterministic output of the stated plan?

    The verifier refuses to replay with an executor whose digest is not the
    committed one. Silently using today's code would turn "the signal is
    reproducible" into "some version of our code produces some signal", which is
    exactly the vacuity the determinism layer was built to avoid.
    """
    checks: list[Check] = []

    if commitment.code_hash != local_code_hash:
        return (
            level_result(
                "L2",
                [
                    _bad(
                        "l2.code_hash_known",
                        FailureCode.CODE_VERSION_UNKNOWN,
                        f"committed {commitment.code_hash}, available {local_code_hash} "
                        f"({executor_version})",
                    )
                ],
            ),
            None,
        )
    checks.append(_ok("l2.code_hash_known", f"{executor_version} = {local_code_hash}"))

    plan_digest = plan.plan_hash()
    if plan_digest != commitment.plan_hash:
        checks.append(
            _bad(
                "l2.plan_hash",
                FailureCode.PIPELINE_REPLAY_FAILED,
                f"plan hashes to {plan_digest}, committed {commitment.plan_hash}",
            )
        )
        return level_result("L2", checks), None
    checks.append(_ok("l2.plan_hash"))

    if plan.created_at_block.block_number != commitment.data_cutoff_block:
        checks.append(
            _bad(
                "l2.plan_cutoff",
                FailureCode.PIPELINE_REPLAY_FAILED,
                f"plan was created at {plan.created_at_block.block_number}, "
                f"commitment cutoff is {commitment.data_cutoff_block}",
            )
        )
        return level_result("L2", checks), None
    if plan.created_at_block.block_hash != commitment.data_cutoff_block_hash:
        checks.append(
            _bad(
                "l2.plan_cutoff_hash",
                FailureCode.PIPELINE_REPLAY_FAILED,
                "plan binds a different cutoff block hash than the commitment",
            )
        )
        return level_result("L2", checks), None
    checks.append(_ok("l2.plan_cutoff"))

    if plan.horizon_blocks != commitment.horizon_blocks:
        checks.append(
            _bad(
                "l2.plan_horizon",
                FailureCode.PIPELINE_REPLAY_FAILED,
                f"plan horizon {plan.horizon_blocks} != committed {commitment.horizon_blocks}",
            )
        )
        return level_result("L2", checks), None
    checks.append(_ok("l2.plan_horizon"))

    if table.as_of_block != commitment.data_cutoff_block:
        checks.append(
            _bad(
                "l2.table_cutoff",
                FailureCode.PIPELINE_REPLAY_FAILED,
                f"table ends at {table.as_of_block}, commitment cutoff is "
                f"{commitment.data_cutoff_block}",
            )
        )
        return level_result("L2", checks), None
    checks.append(_ok("l2.table_cutoff"))

    if table.asset != plan.asset:
        checks.append(
            _bad(
                "l2.table_asset",
                FailureCode.PIPELINE_REPLAY_FAILED,
                f"table asset {table.asset!r} != plan asset {plan.asset!r}",
            )
        )
        return level_result("L2", checks), None
    checks.append(_ok("l2.table_asset"))

    try:
        result = execute(plan, table, executor_version)
    except ExecutorError as exc:
        checks.append(
            _bad("l2.replay", FailureCode.PIPELINE_REPLAY_FAILED, f"executor rejected: {exc}")
        )
        return level_result("L2", checks), None
    except Exception as exc:  # noqa: BLE001 - a replay crash is a pipeline failure
        checks.append(
            _bad(
                "l2.replay",
                FailureCode.PIPELINE_REPLAY_FAILED,
                f"replay raised {type(exc).__name__}: {exc}",
            )
        )
        return level_result("L2", checks), None
    checks.append(
        _ok("l2.replay", f"status={result.status} direction={result.direction.value}")
    )
    return level_result("L2", checks), result


# ----------------------------------------------------------------------- L3


def check_signal(
    commitment: Commitment,
    *,
    plan: SignalPlan,
    signal: SignalRecord,
    replay: ExecutionResult,
) -> LevelResult:
    """L3 — is the published record the one that was committed, and the replayed one?

    ``signal_hash`` is recomputed from the record, ``signal_id`` is re-derived
    from the *commitment's* own fields (so a contract that encoded the tuple
    differently from ``schemas.canon`` is caught here rather than discovered
    later), and every decision-bearing field is compared with the replay.
    """
    checks: list[Check] = []

    if signal.signal_id != commitment.signal_id:
        checks.append(
            _bad(
                "l3.signal_id",
                FailureCode.SIGNAL_MISMATCH,
                f"record {signal.signal_id} != committed {commitment.signal_id}",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.signal_id"))

    derived = derive_signal_id(
        plan_hash=commitment.plan_hash,
        dataset_root_hash=commitment.dataset_root,
        asset=signal.asset,
        direction=signal.direction.value,
        entry_block=commitment.entry_block,
    )
    if derived != commitment.signal_id:
        checks.append(
            _bad(
                "l3.signal_id_derivation",
                FailureCode.SIGNAL_MISMATCH,
                f"re-deriving from the commitment gives {derived}; the on-chain key is "
                f"{commitment.signal_id}. The contract's packed encoding and "
                f"schemas.canon disagree.",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.signal_id_derivation"))

    digest = signal_hash(signal)
    if digest != commitment.signal_hash:
        checks.append(
            _bad(
                "l3.signal_hash",
                FailureCode.SIGNAL_MISMATCH,
                f"record hashes to {digest}, committed {commitment.signal_hash}",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.signal_hash"))

    bindings = {
        "plan_hash": (signal.plan_hash, commitment.plan_hash),
        "dataset_root": (signal.dataset_root, commitment.dataset_root),
        "cutoff_block": (signal.cutoff_block, commitment.data_cutoff_block),
        "entry_block": (signal.entry_block, commitment.entry_block),
        "horizon_blocks": (signal.horizon_blocks, commitment.horizon_blocks),
    }
    for field, (actual, expected) in bindings.items():
        if actual != expected:
            checks.append(
                _bad(
                    f"l3.binding_{field}",
                    FailureCode.SIGNAL_MISMATCH,
                    f"record {field} {actual!r} != commitment {expected!r}",
                )
            )
            return level_result("L3", checks)
    checks.append(_ok("l3.bindings"))

    if signal.plan_hash != plan.plan_hash():
        checks.append(
            _bad(
                "l3.signal_plan",
                FailureCode.SIGNAL_MISMATCH,
                "record and plan disagree on plan_hash",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.signal_plan"))

    if replay.direction is not signal.direction:
        checks.append(
            _bad(
                "l3.replay_direction",
                FailureCode.SIGNAL_MISMATCH,
                f"replay says {replay.direction.value}, record says {signal.direction.value}",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.replay_direction", signal.direction.value))

    if replay.status == "DATA_INCOMPLETE" and signal.confidence != 0.0:
        checks.append(
            _bad(
                "l3.replay_status",
                FailureCode.SIGNAL_MISMATCH,
                "replay is DATA_INCOMPLETE but the record claims non-zero confidence",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.replay_status", replay.status))

    if replay.confidence != signal.confidence:
        checks.append(
            _bad(
                "l3.replay_confidence",
                FailureCode.SIGNAL_MISMATCH,
                f"replay confidence {replay.confidence!r} != record {signal.confidence!r}",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.replay_confidence"))

    replayed_evidence = [(item.feature, item.value) for item in replay.evidence]
    committed_evidence = [(item.feature, item.value) for item in signal.evidence]
    if replayed_evidence != committed_evidence:
        checks.append(
            _bad(
                "l3.replay_evidence",
                FailureCode.SIGNAL_MISMATCH,
                f"replay evidence {replayed_evidence} != record {committed_evidence}",
            )
        )
        return level_result("L3", checks)
    checks.append(_ok("l3.replay_evidence", f"{len(committed_evidence)} items"))

    return level_result("L3", checks)


def _parse_json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _envelope_hash(payload: Any) -> str | None:
    if not isinstance(payload, dict) or payload.get("schema_version") != "data-envelope/1.0":
        return None
    try:
        return DataEnvelope.model_validate(payload).envelope_hash()
    except Exception:  # noqa: BLE001 - a malformed envelope is simply a mismatch
        return None


def _file_digest_matches(payload: Any, raw: bytes, declared: str) -> bool:
    """Two producers, two digest conventions, both content-addressed.

    ``verifier.demo`` commits ``sha256(file bytes)``; ``data.cas`` (Track B)
    commits the *envelope's* canonical hash, which deliberately excludes
    ``provider`` and ``fetched_at``. Both are strong content digests, and the
    published B7 datasets use the second — so rejecting it would make every
    real dataset fail L1 with ``HASH_MISMATCH``. Accept either; the root still
    binds whichever one the manifest declared.
    """
    declared = declared.lower()
    if sha256_hex(raw) == declared:
        return True
    envelope = _envelope_hash(payload)
    return envelope is not None and envelope == declared


def cross_check_note(provider_a: ChainReader, provider_b: ChainReader) -> Mapping[str, str]:
    """Describe the provider pair for the report.

    Two pointers to the same object make divergence structurally undetectable, and
    two readers over one recorded capture prove nothing about provider
    independence. Both cases are reported explicitly rather than silently claimed
    as a second opinion.
    """
    same_object = provider_a is provider_b or (
        provider_a.name == provider_b.name and provider_a.chain_id == provider_b.chain_id
    )
    same_capture = (
        isinstance(provider_a, RecordedChain)
        and isinstance(provider_b, RecordedChain)
        and _capture_body(provider_a) == _capture_body(provider_b)
    )
    return {
        "provider_a": provider_a.name,
        "provider_b": provider_b.name,
        "independent": "false" if same_object else "true",
        "same_capture": "true" if same_capture else "false",
    }


def _capture_body(reader: RecordedChain) -> tuple[Any, Any, Any]:
    """The parts of a capture that decide its answers (not its label)."""
    payload = reader.to_dict()
    return payload["blocks"], payload["calls"], payload["logs"]


def _header(number: int, reader: ChainReader, cache: dict[Any, Any] | None) -> BlockHeader:
    """Block header with an optional cross-signal cache.

    A dataset reads the same height many times; without this every envelope would
    cost a header RPC even though the answer cannot change within a run.
    """
    if cache is None:
        return reader.header(number)
    key = ("header", reader.name, reader.chain_id, number)
    if key not in cache:
        cache[key] = reader.header(number)
    return cache[key]
