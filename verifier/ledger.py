"""The bridge from a `SignalRecord` to a `commitSignal` call.

Why this module exists. Two teams each hold half of the same wire format:

* Track A produces a `SignalRecord` and an `AnchorReceipt` (``agent/profiles/anchoring.py``,
  four fields: dataset_root, plan_hash, signal_id, plus mode/commit_block/timestamp);
* Track C's contract needs eleven arguments, including the data cutoff block, its
  block hash, the entry block, the horizon end and the manifest URI.

Neither side should re-derive the other's half by hand. This module is the single
place that turns "we produced this signal" into "these are the exact arguments the
ledger takes", so a mismatch is a compile/test error rather than a runtime
discovery on Sepolia.

What the *receipt* is, and is not
--------------------------------
``AnchorReceipt`` is Track A's record of an anchoring attempt in ``recorded`` mode
(the offline stand-in used by A6). Once the real chain is in play, **the receipt is
the ``SignalCommitted`` event itself**: it carries the same four hashes plus the
block references, it is immutable, and it is indexed by ``signal_id``. The off-chain
receipt therefore only needs to gain ``mode="chain"``, ``commit_block`` and the
header timestamp — no new fields, because anything else is recoverable from the
event. That is the format confirmation Track C owes Track A.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from schemas import DatasetManifest, SignalRecord
from schemas.canon import strip0x

from .commitment import commit_signal_calldata, signal_hash

__all__ = ["ChainCommit", "LedgerSubmitter", "build_chain_commit"]


@dataclass(frozen=True)
class ChainCommit:
    """The eleven arguments of ``commitSignal``, plus the two hashes they imply."""

    signal_id: str
    dataset_root: str
    plan_hash: str
    signal_hash: str
    code_hash: str
    data_chain_id: int
    data_cutoff_block: int
    data_cutoff_block_hash: str
    entry_block: int
    horizon_end_block: int
    manifest_uri: str

    def calldata(self) -> bytes:
        """Selector + ABI-encoded arguments, exactly as the ledger expects them."""
        return commit_signal_calldata(
            signal_id=self.signal_id,
            dataset_root=self.dataset_root,
            plan_hash=self.plan_hash,
            signal_hash_value=self.signal_hash,
            code_hash=self.code_hash,
            data_chain_id=self.data_chain_id,
            data_cutoff_block=self.data_cutoff_block,
            data_cutoff_block_hash=self.data_cutoff_block_hash,
            entry_block=self.entry_block,
            horizon_end_block=self.horizon_end_block,
            manifest_uri=self.manifest_uri,
        )

    def as_event(self) -> dict[str, Any]:
        """The ``SignalCommitted`` payload, for logging and for the recorded anchor."""
        return {
            "signal_id": self.signal_id,
            "dataset_root": self.dataset_root,
            "plan_hash": self.plan_hash,
            "signal_hash": self.signal_hash,
            "code_hash": self.code_hash,
            "data_chain_id": self.data_chain_id,
            "data_cutoff_block": self.data_cutoff_block,
            "data_cutoff_block_hash": self.data_cutoff_block_hash,
            "entry_block": self.entry_block,
            "horizon_end_block": self.horizon_end_block,
            "manifest_uri": self.manifest_uri,
        }

    def to_dict(self) -> dict[str, Any]:
        return self.as_event()


def build_chain_commit(
    record: SignalRecord,
    *,
    manifest: DatasetManifest,
    code_hash: str,
    horizon_end_block: int,
    manifest_uri: str,
) -> ChainCommit:
    """Assemble the ledger arguments, checking every binding the contract will check.

    The checks mirror ``SignalLedger.commitSignal``'s ``require`` statements on the
    off-chain side, so a mistake surfaces here (in a test) instead of as a reverted
    transaction on Sepolia — where the gas is free but the failure is silent to
    anyone reading the run log later.
    """
    if not manifest_uri:
        raise ValueError("manifest_uri must be non-empty")
    if horizon_end_block <= record.entry_block:
        raise ValueError(
            f"horizon_end_block {horizon_end_block} must follow entry {record.entry_block}"
        )
    if record.cutoff_block >= record.entry_block:
        raise ValueError(
            f"cutoff {record.cutoff_block} must precede entry {record.entry_block}"
        )
    if record.dataset_root != manifest.dataset_root:
        raise ValueError(
            f"record dataset_root {record.dataset_root} != manifest {manifest.dataset_root}"
        )
    if record.dataset_id != manifest.dataset_id:
        raise ValueError(
            f"record dataset_id {record.dataset_id!r} != manifest {manifest.dataset_id!r}"
        )
    if manifest.cutoff_block != record.cutoff_block:
        raise ValueError(
            f"manifest cutoff {manifest.cutoff_block} != record cutoff {record.cutoff_block}"
        )
    if len(strip0x(code_hash)) != 64:
        raise ValueError(f"code_hash is not a 32-byte digest: {code_hash!r}")

    return ChainCommit(
        signal_id=record.signal_id,
        dataset_root=record.dataset_root,
        plan_hash=record.plan_hash,
        signal_hash=signal_hash(record),
        code_hash=code_hash,
        data_chain_id=manifest.chain_id,
        data_cutoff_block=record.cutoff_block,
        data_cutoff_block_hash=manifest.cutoff_block_hash,
        entry_block=record.entry_block,
        horizon_end_block=horizon_end_block,
        manifest_uri=manifest_uri,
    )


@runtime_checkable
class LedgerSubmitter(Protocol):
    """What the operator needs from a wallet, and nothing else.

    Kept a protocol so the whole pipeline can run in tests and on a laptop without
    a key: ``RecordingAnchor`` in Track A and a real signer on Sepolia are
    interchangeable from the caller's point of view.
    """

    def submit(self, commit: ChainCommit) -> dict[str, Any]:
        """Send ``commitSignal``; return ``{"tx_hash": ..., "block": ..., "trial_index": ...}``."""
        ...
