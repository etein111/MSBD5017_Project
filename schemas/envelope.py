"""DataEnvelope — the atomic unit of PIT provenance.

One envelope = one RPC answer + the exact block it was read at. The envelope is
what makes "the agent could only have seen this" checkable: it names a block
number *and* that block's hash, so a re-fetch at the same height on a different
chain fork is detectable.

Frozen interface (Gate 0 / G2). Changes require ``schema_version`` bump.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .canon import sha256_payload

SCHEMA_VERSION = "data-envelope/1.0"

#: Only pinned-height reads are admissible. ``eth_blockNumber`` and any
#: ``latest``/``pending`` tag are excluded by construction: a query whose answer
#: depends on wall-clock time cannot be replayed.
ALLOWED_METHODS = Literal[
    "eth_call",
    "eth_getLogs",
    "eth_getBlockByNumber",
    "eth_getCode",
    "eth_getStorageAt",
    "eth_getTransactionReceipt",
]


class DataEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["data-envelope/1.0"] = SCHEMA_VERSION
    chain_id: int = Field(..., ge=1)
    block_number: int = Field(..., ge=0)
    block_hash: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")
    block_timestamp: int = Field(..., ge=0, description="unix seconds, from the block header")
    method: ALLOWED_METHODS
    params: dict[str, Any] = Field(..., description="the RPC params verbatim")
    response: Any = Field(..., description="the RPC result verbatim")
    provider: str = Field(..., min_length=1)
    fetched_at: str = Field(..., description="ISO-8601 UTC, observation metadata")

    @field_validator("params")
    @classmethod
    def _no_float_params(cls, value: dict[str, Any]) -> dict[str, Any]:
        _assert_float_free(value, "$.params")
        return value

    @field_validator("response")
    @classmethod
    def _no_float_response(cls, value: Any) -> Any:
        _assert_float_free(value, "$.response")
        return value

    # ---------------------------------------------------------------- hashing

    def hashed_payload(self) -> dict[str, Any]:
        """The bytes that identify this envelope.

        ``provider`` and ``fetched_at`` are **excluded**: they are observations
        about the fetch, not about the chain. Including them would make the same
        chain state hash differently depending on who collected it — which would
        destroy the "third party can re-derive it" property.
        """
        return {
            "schema_version": self.schema_version,
            "chain_id": self.chain_id,
            "block_number": self.block_number,
            "block_hash": self.block_hash,
            "block_timestamp": self.block_timestamp,
            "method": self.method,
            "params": self.params,
            "response": self.response,
        }

    def envelope_hash(self) -> str:
        return sha256_payload(self.hashed_payload())


def _assert_float_free(node: Any, path: str) -> None:
    if isinstance(node, bool) or isinstance(node, (int, str)) or node is None:
        return
    if isinstance(node, float):
        # JSON-RPC returns hex strings for every quantity; a float here means a
        # decoder already lost the exact value.
        raise ValueError(f"float at {path}: RPC payloads must stay exact (hex string or int)")
    if isinstance(node, dict):
        for key, value in node.items():
            _assert_float_free(value, f"{path}.{key}")
        return
    if isinstance(node, list):
        for index, value in enumerate(node):
            _assert_float_free(value, f"{path}[{index}]")
        return
    raise ValueError(f"non-JSON type at {path}: {type(node).__name__}")
