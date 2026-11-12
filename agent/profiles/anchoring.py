"""The anchoring boundary.

A6 ships the *recording* anchor: it emits the receipt a chain commit would,
without a wallet or a network. Track C's ``SignalLedger.commitSignal`` plugs in
at I1/C as another ``Anchor`` against the same receipt shape, so the indexer and
the verifier do not have to change when the real chain arrives.

``anchor`` is the one place in the profile runner allowed to read the wall
clock: its output is an observation ("when was this committed"), not a decision,
so the purity rule that governs ``execute`` does not apply here.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .spec import ProfileError

_HEX64 = re.compile(r"^0x[0-9a-f]{64}$")
_MODES = frozenset({"recorded", "chain"})


@dataclass(frozen=True)
class AnchorReceipt:
    """What one commit produced. ``signal_id`` is the on-chain key."""

    profile: str
    dataset_root: str
    plan_hash: str
    signal_id: str
    mode: str
    commit_block: int | None
    timestamp: str

    def __post_init__(self) -> None:
        if not self.profile:
            raise ProfileError("receipt profile must be non-empty")
        for name in ("dataset_root", "plan_hash", "signal_id"):
            if not _HEX64.match(getattr(self, name)):
                raise ProfileError(f"receipt {name} is not a 0x-prefixed 32-byte hash")
        if self.mode not in _MODES:
            raise ProfileError(f"receipt mode {self.mode!r} not in {sorted(_MODES)}")
        if self.commit_block is not None and self.commit_block < 0:
            raise ProfileError("commit_block must be >= 0")
        if not self.timestamp:
            raise ProfileError("receipt timestamp must be non-empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "dataset_root": self.dataset_root,
            "plan_hash": self.plan_hash,
            "signal_id": self.signal_id,
            "mode": self.mode,
            "commit_block": self.commit_block,
            "timestamp": self.timestamp,
        }


@runtime_checkable
class Anchor(Protocol):
    """Commit the identifying hashes of one signal."""

    def commit(
        self, *, profile: str, dataset_root: str, plan_hash: str, signal_id: str
    ) -> AnchorReceipt: ...


def _utc_now() -> datetime:
    return datetime.now(UTC)


class RecordingAnchor:
    """Writes receipts to a JSONL file instead of a chain.

    The file stands in for the ``SignalCommitted`` event stream: one line per
    signal, in commit order. It is append-only, so recording the same artifacts
    twice leaves two receipts rather than rewriting history — the verifier sees
    exactly what happened.
    """

    def __init__(
        self, path: Path | str, *, clock: Callable[[], datetime] | None = None
    ) -> None:
        self.path = Path(path)
        self._clock = clock or _utc_now

    def commit(
        self, *, profile: str, dataset_root: str, plan_hash: str, signal_id: str
    ) -> AnchorReceipt:
        receipt = AnchorReceipt(
            profile=profile,
            dataset_root=dataset_root,
            plan_hash=plan_hash,
            signal_id=signal_id,
            mode="recorded",
            commit_block=None,
            timestamp=self._clock().strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as sink:
            sink.write(json.dumps(receipt.to_dict(), sort_keys=True) + "\n")
        return receipt

    def read_receipts(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [
            json.loads(line)
            for line in self.path.read_text("utf-8").splitlines()
            if line.strip()
        ]


__all__ = ["Anchor", "AnchorReceipt", "RecordingAnchor"]
