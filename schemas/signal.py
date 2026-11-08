"""SignalRecord — the artifact whose existence is attested on-chain.

Only ``signal_id`` goes on-chain (plus the plan hash, dataset root and the block
references); the record itself lives in the run directory and is republished by
the verifier. Everything in this record that is *decision-bearing* is already
covered by ``signal_id``, so the record can be regenerated and compared.

Note the float fields (``confidence``, ``evidence[].value``) are deliberately
**outside** every hash: they are report-facing, and letting a float into a hash
is exactly the non-determinism this project is trying to eliminate.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .canon import signal_id as derive_signal_id
from .plan import Direction

SCHEMA_VERSION = "signal/1.0"


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    feature: str = Field(..., min_length=1)
    value: float
    unit: str | None = None


class SignalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["signal/1.0"] = SCHEMA_VERSION
    signal_id: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")
    asset: str = Field(..., min_length=1, max_length=16)
    direction: Direction
    horizon_blocks: int = Field(..., gt=0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence: list[Evidence] = Field(default_factory=list)
    dataset_id: str = Field(..., min_length=1)
    cutoff_block: int = Field(..., ge=0)
    entry_block: int = Field(..., ge=0)
    signal_timestamp: str = Field(..., description="ISO-8601 UTC, observation metadata")
    plan_hash: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")
    dataset_root: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")
    executor_version: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def _check_pit_and_id(self) -> "SignalRecord":
        if self.entry_block < self.cutoff_block:
            raise ValueError("entry_block must be >= cutoff_block (no trading on unseen data)")
        expected = self.expected_signal_id()
        if expected != self.signal_id:
            raise ValueError(
                f"signal_id mismatch: field says {self.signal_id}, derivation says {expected}"
            )
        return self

    def expected_signal_id(self) -> str:
        return derive_signal_id(
            plan_hash=self.plan_hash,
            dataset_root_hash=self.dataset_root,
            asset=self.asset,
            direction=self.direction.value,
            entry_block=self.entry_block,
        )

    def onchain_fields(self) -> dict[str, Any]:
        """The subset that must match the emitted ``SignalCommitted`` event."""
        return {
            "signal_id": self.signal_id,
            "plan_hash": self.plan_hash,
            "dataset_root": self.dataset_root,
            "asset": self.asset,
            "direction": self.direction.value,
            "entry_block": self.entry_block,
            "horizon_blocks": self.horizon_blocks,
        }
