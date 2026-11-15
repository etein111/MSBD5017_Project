"""Run records: the one input format the evaluation harness accepts.

A *run record* is one signal, written by the I1 orchestrator as the signal is
produced. Keeping it a flat, explicit file has three consequences the evaluation
needs:

* the numbers in the report can be recomputed from files that are checked into
  the repository, instead of from a live system;
* the IS/OOS split is a field (``window``), not a filename convention, so an
  accidental pooling of the two is a visible bug rather than a plausible one;
* returns are decimal **strings**, never floats. Everything in this project that
  ends up in a report or a hash is exact; ``0.1 + 0.2`` is not.

This module defines the format and nothing else. Computing anything from it
belongs to ``eval.verifiability`` / ``eval.leakage`` / ``eval.cost``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

__all__ = [
    "CONFIGS",
    "WINDOWS",
    "SignalOutcome",
    "load_records",
    "load_run_dir",
]

SCHEMA_VERSION = "run-record/1.0"

CONFIGS: tuple[str, ...] = ("A", "B", "C", "L")
WINDOWS: tuple[str, ...] = ("IS", "OOS", "live")

Window = Literal["IS", "OOS", "live"]


@dataclass(frozen=True)
class SignalOutcome:
    """One signal's decision, its realised outcome, and its verification verdict."""

    run_id: str
    config: str
    window: str
    asset: str
    cutoff_block: int
    entry_block: int
    horizon_blocks: int
    direction: str
    status: str
    forward_return: Decimal | None
    #: ``complete`` / ``partial`` / ``failed``, or empty when the signal was never
    #: verified (config A has no commitment, so it cannot be).
    verdict: str = ""
    failure_code: str = ""
    signal_id: str = ""
    committed_at_block: int | None = None
    cutoff_timestamp: int | None = None
    commit_timestamp: int | None = None
    gas_used: int | None = None
    trial_index: int | None = None

    # ------------------------------------------------------------- derived
    @property
    def directional(self) -> bool:
        return self.direction in ("BUY", "SELL")

    @property
    def realized_direction(self) -> int:
        if self.forward_return is None or self.forward_return == 0:
            return 0
        return 1 if self.forward_return > 0 else -1

    @property
    def called_direction(self) -> int:
        if self.direction == "BUY":
            return 1
        if self.direction == "SELL":
            return -1
        return 0

    @property
    def hit(self) -> bool | None:
        """Directional hit. ``None`` for HOLD (an abstention is not a miss)."""
        if not self.directional or self.forward_return is None:
            return None
        return self.called_direction == self.realized_direction

    @property
    def day(self) -> int:
        """UTC day index, used as the bootstrap cluster.

        Signals on the same day share market conditions and are strongly
        correlated; resampling individual signals would understate the interval.
        """
        if self.cutoff_timestamp is None:
            return self.cutoff_block // 7_200  # ~1 day of 12 s blocks
        return self.cutoff_timestamp // 86_400

    @property
    def latency_blocks(self) -> int | None:
        if self.committed_at_block is None:
            return None
        return self.committed_at_block - self.cutoff_block

    @property
    def latency_seconds(self) -> int | None:
        if self.commit_timestamp is None or self.cutoff_timestamp is None:
            return None
        return self.commit_timestamp - self.cutoff_timestamp

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "config": self.config,
            "window": self.window,
            "asset": self.asset,
            "cutoff_block": self.cutoff_block,
            "entry_block": self.entry_block,
            "horizon_blocks": self.horizon_blocks,
            "direction": self.direction,
            "status": self.status,
            "forward_return": None if self.forward_return is None else str(self.forward_return),
            "verdict": self.verdict,
            "failure_code": self.failure_code,
            "signal_id": self.signal_id,
            "committed_at_block": self.committed_at_block,
            "cutoff_timestamp": self.cutoff_timestamp,
            "commit_timestamp": self.commit_timestamp,
            "gas_used": self.gas_used,
            "trial_index": self.trial_index,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> SignalOutcome:
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise ValueError(
                f"unknown run-record schema {payload.get('schema_version')!r}; "
                f"expected {SCHEMA_VERSION!r}"
            )
        config = payload["config"]
        if config not in CONFIGS:
            raise ValueError(f"unknown config {config!r}; expected one of {CONFIGS}")
        window = payload["window"]
        if window not in WINDOWS:
            raise ValueError(f"unknown window {window!r}; expected one of {WINDOWS}")
        if payload["direction"] not in ("BUY", "SELL", "HOLD"):
            raise ValueError(f"unknown direction {payload['direction']!r}")

        raw_return = payload.get("forward_return")
        if raw_return is None:
            forward = None
        else:
            try:
                forward = Decimal(str(raw_return))
            except InvalidOperation as exc:
                raise ValueError(f"forward_return is not a decimal: {raw_return!r}") from exc

        return cls(
            run_id=str(payload["run_id"]),
            config=config,
            window=window,
            asset=str(payload["asset"]),
            cutoff_block=int(payload["cutoff_block"]),
            entry_block=int(payload["entry_block"]),
            horizon_blocks=int(payload["horizon_blocks"]),
            direction=payload["direction"],
            status=str(payload.get("status", "OK")),
            forward_return=forward,
            verdict=str(payload.get("verdict", "")),
            failure_code=str(payload.get("failure_code", "")),
            signal_id=str(payload.get("signal_id", "")),
            committed_at_block=_opt_int(payload.get("committed_at_block")),
            cutoff_timestamp=_opt_int(payload.get("cutoff_timestamp")),
            commit_timestamp=_opt_int(payload.get("commit_timestamp")),
            gas_used=_opt_int(payload.get("gas_used")),
            trial_index=_opt_int(payload.get("trial_index")),
        )


def _opt_int(value: Any) -> int | None:
    return None if value is None else int(value)


def load_records(path: Path | str) -> list[SignalOutcome]:
    """One file (a JSON list) or a directory tree of ``*.json`` records."""
    target = Path(path)
    if target.is_file():
        payload = json.loads(target.read_text("utf-8"))
        items = payload if isinstance(payload, list) else [payload]
        return [SignalOutcome.from_dict(item) for item in items]
    if not target.is_dir():
        raise FileNotFoundError(target)
    out: list[SignalOutcome] = []
    for file in sorted(target.rglob("*.json")):
        payload = json.loads(file.read_text("utf-8"))
        items = payload if isinstance(payload, list) else [payload]
        out.extend(SignalOutcome.from_dict(item) for item in items)
    return out


def load_run_dir(root: Path | str) -> dict[str, list[SignalOutcome]]:
    """``<root>/<config>/*.json`` -> ``{config: records}``.

    Missing configs are simply absent: A' was cut from the 3-week plan, and a
    config that was never run must not appear as an empty row in a table.
    """
    base = Path(root)
    if not base.is_dir():
        raise FileNotFoundError(base)
    out: dict[str, list[SignalOutcome]] = {}
    for config in CONFIGS:
        directory = base / config
        if directory.is_dir():
            records = load_records(directory)
            if records:
                out[config] = records
    return out
