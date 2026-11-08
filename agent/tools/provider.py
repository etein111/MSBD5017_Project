"""RPC provider boundary.

The tool layer never talks HTTP itself. It depends on this narrow protocol, so
that:

* Track B can implement the real provider (retries, rate limits, pagination)
  without the tool layer knowing;
* tests can replay recorded answers with zero network;
* the verifier can swap in a *different* provider to reproduce independently —
  which is the whole point of C7.

``raw`` matters: the journal hashes the exact bytes the node returned, not a
re-serialisation. Re-encoding on our side would make the hash depend on our JSON
writer and quietly weaken "this is what the chain said".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class ProviderResponse:
    result: Any
    raw: bytes


@runtime_checkable
class Provider(Protocol):
    """One pinned-height JSON-RPC call."""

    name: str

    def call(self, method: str, params: dict, block_number: int) -> ProviderResponse:
        """Execute ``method`` as of ``block_number``.

        Implementations must send the height explicitly (never ``latest``) and
        return the untouched response bytes.
        """
        ...


class BlockHeaderSource(Protocol):
    """Supplies the block hash and timestamp a ``DataEnvelope`` is stamped with."""

    def header(self, block_number: int) -> tuple[str, int]:
        """Return ``(block_hash, block_timestamp)`` for a pinned height."""
        ...
