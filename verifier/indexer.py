"""Rebuilding the commitment ledger from logs.

The indexer is deliberately dumb: it scans ``[deploy_block, head]`` for one event
topic, decodes each log, and stamps it with the *header* of the block that carried
it. That timestamp is the clock the whole argument rests on, so it is read from
the chain rather than copied out of the event.

Two consequences worth stating:

* the scan is bounded below by the deployment block. Without that bound a
  re-scan on a network that reuses addresses could pick up a stranger's event, and
  the report would attribute it to this study;
* the scan is capped at ``head - finality``. A commitment in a block that could
  still be reorganised is not evidence yet, and indexing it would make the
  verifier's chronological claim depend on a block that may not exist tomorrow.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .chain import ChainReader, DataUnavailable
from .commitment import SIGNAL_COMMITTED_TOPIC0, decode_commit_signal_log
from .types import Commitment

__all__ = ["EventIndexer", "ScanResult", "load_events", "save_events"]


@dataclass(frozen=True)
class ScanResult:
    commitments: tuple[Commitment, ...]
    from_block: int
    to_block: int
    logs_seen: int
    duplicates: int

    def __len__(self) -> int:
        return len(self.commitments)


class EventIndexer:
    """Scan one contract's ``SignalCommitted`` events."""

    def __init__(self, reader: ChainReader, address: str, *, from_block: int) -> None:
        if not address.startswith("0x") or len(address) != 42:
            raise ValueError(f"not an address: {address!r}")
        if from_block < 0:
            raise ValueError("from_block must be >= 0")
        self.reader = reader
        self.address = address
        self.from_block = from_block
        self._headers: dict[int, int] = {}

    def _timestamp(self, block_number: int) -> int:
        if block_number not in self._headers:
            self._headers[block_number] = self.reader.header(block_number).timestamp
        return self._headers[block_number]

    def scan(self, to_block: int) -> ScanResult:
        if to_block < self.from_block:
            raise ValueError(f"to_block {to_block} < from_block {self.from_block}")
        logs = self.reader.logs(
            address=self.address,
            from_block=self.from_block,
            to_block=to_block,
            topics=[SIGNAL_COMMITTED_TOPIC0],
        )
        ordered = sorted(logs, key=_log_order)

        seen: set[str] = set()
        duplicates = 0
        commitments: list[Commitment] = []
        for log in ordered:
            fields = decode_commit_signal_log(log)
            if fields["signal_id"] in seen:
                # A second commit for the same id should be impossible (the
                # contract rejects it). If it happens anyway, keep the first and
                # count it: silently overwriting would hide a real anomaly.
                duplicates += 1
                continue
            seen.add(fields["signal_id"])
            block_number = _quantity(log.get("blockNumber"))
            commitments.append(
                Commitment(
                    **fields,
                    committed_at_block=block_number,
                    committed_at_timestamp=self._timestamp(block_number),
                )
            )
        return ScanResult(
            commitments=tuple(commitments),
            from_block=self.from_block,
            to_block=to_block,
            logs_seen=len(logs),
            duplicates=duplicates,
        )


def _log_order(log: dict[str, Any]) -> tuple[int, int]:
    return (_quantity(log.get("blockNumber")), _quantity(log.get("logIndex")))


def _quantity(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    text = str(value)
    return int(text, 16) if text.startswith(("0x", "0X")) else int(text)


# ----------------------------------------------------------------- persistence


def save_events(path: Path | str, commitments: list[Commitment]) -> Path:
    """One JSON object per line, in commit order. Append-only by convention."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as sink:
        for commitment in commitments:
            sink.write(json.dumps(commitment.to_dict(), sort_keys=True) + "\n")
    return target


def load_events(path: Path | str) -> list[Commitment]:
    target = Path(path)
    if not target.is_file():
        raise DataUnavailable(f"no events file at {target}")
    out = []
    for line in target.read_text("utf-8").splitlines():
        if line.strip():
            out.append(Commitment.from_dict(json.loads(line)))
    return out
