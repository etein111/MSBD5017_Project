"""Validate dataset and commitment timing against canonical chain headers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from schemas.manifest import DatasetManifest

FINALITY_DEPTH = 64


@dataclass(frozen=True)
class BlockHeader:
    block_hash: str
    timestamp: int


# The caller supplies canonical headers by chain ID and height. An absent header
# returns None; transport errors should propagate to the caller for retry.
HeaderLookup = Callable[[int, int], BlockHeader | None]


@dataclass(frozen=True)
class Commitment:
    chain_id: int
    block_number: int
    block_hash: str
    entry_block: int  # Height on the dataset chain.
    horizon_end_block: int  # Height on the dataset chain.


@dataclass(frozen=True)
class PITIssue:
    code: str
    detail: str


@dataclass(frozen=True)
class PITResult:
    issues: tuple[PITIssue, ...]

    @property
    def ok(self) -> bool:
        return not self.issues


def _check_dataset(
    manifest: DatasetManifest,
    headers: HeaderLookup,
    reference_block: int,
    finality_depth: int,
) -> tuple[BlockHeader | None, BlockHeader | None, list[PITIssue]]:
    if reference_block < 0 or finality_depth < 1:
        raise ValueError("reference block must be nonnegative and finality depth positive")
    cutoff = manifest.cutoff_block
    issues = []
    if manifest.end_block > cutoff or cutoff > reference_block:
        issues.append(PITIssue("PIT_VIOLATION", "dataset extends beyond the permitted block"))
    elif reference_block - cutoff < finality_depth:
        issues.append(PITIssue("NOT_FINALIZED", "cutoff has insufficient confirmation depth"))

    cutoff_header = headers(manifest.chain_id, cutoff) if cutoff <= reference_block else None
    if cutoff_header is None and cutoff <= reference_block:
        issues.append(PITIssue("DATA_UNAVAILABLE", "cutoff block header is missing"))
    elif cutoff_header is not None and cutoff_header.block_hash != manifest.cutoff_block_hash:
        issues.append(PITIssue("HASH_MISMATCH", "cutoff block hash is outside the canonical chain"))

    reference = headers(manifest.chain_id, reference_block)
    if reference is None:
        issues.append(PITIssue("DATA_UNAVAILABLE", "reference block header is missing"))
    elif cutoff_header is not None and reference.timestamp < cutoff_header.timestamp:
        issues.append(PITIssue("BLOCK_ORDER_INVALID", "reference timestamp precedes cutoff"))
    return cutoff_header, reference, issues


def check_dataset(
    manifest: DatasetManifest,
    headers: HeaderLookup,
    *,
    reference_block: int,
    finality_depth: int = FINALITY_DEPTH,
) -> PITResult:
    """Check a manifest before commitment, using a reference on its data chain."""
    _, _, issues = _check_dataset(manifest, headers, reference_block, finality_depth)
    return PITResult(tuple(issues))


def check_pit(
    manifest: DatasetManifest,
    commitment: Commitment,
    headers: HeaderLookup,
    *,
    data_reference_block: int | None = None,
    finality_depth: int = FINALITY_DEPTH,
    mode: Literal["live", "replay"] = "live",
) -> PITResult:
    """Check dataset finality as of a canonical commitment and validate signal timing.

    For cross-chain commitments, supply a reference height on the data chain
    with a timestamp at or before the commitment. A conservative earlier
    reference is sufficient if it already provides the required depth.
    Replay permits post-horizon commitments and checks dataset chronology only.
    """
    if mode not in ("live", "replay"):
        raise ValueError("mode must be live or replay")
    if commitment.block_number < 0:
        raise ValueError("commitment block must be nonnegative")
    same_chain = manifest.chain_id == commitment.chain_id
    if same_chain:
        if data_reference_block is not None and data_reference_block != commitment.block_number:
            raise ValueError("same-chain reference must match the commitment block")
        data_reference_block = commitment.block_number
    elif data_reference_block is None:
        return PITResult((PITIssue("DATA_UNAVAILABLE", "data-chain reference block is required"),))

    cutoff, reference, issues = _check_dataset(
        manifest, headers, data_reference_block, finality_depth
    )
    commit = reference if same_chain else headers(commitment.chain_id, commitment.block_number)
    if commit is None:
        if not same_chain:
            issues.append(PITIssue("DATA_UNAVAILABLE", "commitment block header is missing"))
    elif commit.block_hash != commitment.block_hash:
        issues.append(PITIssue("HASH_MISMATCH", "commitment block is outside the canonical chain"))

    if commit is not None:
        if cutoff is not None and cutoff.timestamp >= commit.timestamp:
            issues.append(PITIssue("BLOCK_ORDER_INVALID", "cutoff must precede commitment in time"))
        if reference is not None and reference.timestamp > commit.timestamp:
            issues.append(PITIssue("NOT_FINALIZED", "finality reference is after the commitment"))

    entry, horizon = commitment.entry_block, commitment.horizon_end_block
    if not manifest.cutoff_block <= entry < horizon:
        issues.append(PITIssue("BLOCK_ORDER_INVALID", "expected cutoff <= entry < horizon"))
    elif mode == "live":
        if same_chain and commitment.block_number > entry:
            issues.append(PITIssue("BLOCK_ORDER_INVALID", "live commitment is after entry"))
        elif not same_chain:
            entry_header = headers(manifest.chain_id, entry)
            if entry_header is None:
                issues.append(PITIssue("DATA_UNAVAILABLE", "entry block header is missing"))
            elif commit is not None and commit.timestamp > entry_header.timestamp:
                issues.append(PITIssue("BLOCK_ORDER_INVALID", "live commitment is after entry"))
    return PITResult(tuple(issues))
