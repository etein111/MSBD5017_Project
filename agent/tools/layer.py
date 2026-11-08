"""The only path from the agent to the chain.

Every RPC in the system goes through ``ToolLayer.call``. The LLM never sees a
socket, a URL, or a provider object — it sees tool names and returned
``DataEnvelope``s. That single choke point is what makes the PIT claim checkable
rather than aspirational:

    1. the method must be on the closed whitelist;
    2. the block reference is resolved and range-checked against the cutoff
       (``context.resolve_block``);
    3. only then does anything leave the process;
    4. the call — allowed or rejected — is appended to ``tool_calls.jsonl``;
    5. the answer is wrapped in a ``DataEnvelope`` stamped with that block's
       hash and timestamp.

``strict=False`` is configuration **L** (the deliberately leaky positive
control): the guard is bypassed, the violation is still journaled and tagged
``leaky``. L exists so that the verifier's detection rate can be measured
against a run that is known to be dirty.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from schemas.envelope import ALLOWED_METHODS, DataEnvelope

from .context import PITContext, resolve_block
from .errors import PITViolation, UnknownMethod
from .journal import ToolCallJournal
from .provider import BlockHeaderSource, Provider

_ALLOWED = set(ALLOWED_METHODS.__args__)  # type: ignore[attr-defined]


class ToolLayer:
    def __init__(
        self,
        *,
        provider: Provider,
        headers: BlockHeaderSource,
        context: PITContext,
        journal: ToolCallJournal,
        strict: bool = True,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.provider = provider
        self.headers = headers
        self.context = context
        self.journal = journal
        self.strict = strict
        self._clock = clock or (lambda: datetime.now(UTC))
        self._header_cache: dict[int, tuple[str, int]] = {}

    # ------------------------------------------------------------------ api

    def call(self, tool: str, params: dict[str, Any]) -> DataEnvelope:
        """Execute one pinned-height query, or raise ``PITViolation``."""
        if tool not in _ALLOWED:
            raise UnknownMethod(f"{tool!r} is not on the tool whitelist: {sorted(_ALLOWED)}")

        request = {"method": tool, "params": params, "cutoff": self.context.as_of_block}
        leaky = False

        try:
            height = resolve_block(
                params, tool=tool, cutoff=self.context.as_of_block
            )
        except PITViolation as violation:
            if self.strict:
                self.journal.record_rejected(
                    tool=tool,
                    args=params,
                    as_of_block=self.context.as_of_block,
                    request=request,
                    reason=violation.as_journal_reason(),
                )
                raise
            # Configuration L: proceed, but the leak is on the record.
            leaky = True
            height = _fallback_height(params, default=self.context.as_of_block)

        response = self.provider.call(tool, params, height)
        block_hash, block_timestamp = self._header(height)

        envelope = DataEnvelope(
            chain_id=self.context.chain_id,
            block_number=height,
            block_hash=block_hash,
            block_timestamp=block_timestamp,
            method=tool,
            params=params,
            response=response.result,
            provider=self.provider.name,
            fetched_at=self._clock().strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

        self.journal.record_allowed(
            tool=tool,
            args=params,
            as_of_block=self.context.as_of_block,
            request=request,
            raw_response=response.raw,
            extra={"leaky": True} if leaky else None,
        )
        return envelope

    # -------------------------------------------------------------- helpers

    def _header(self, block_number: int) -> tuple[str, int]:
        if block_number not in self._header_cache:
            self._header_cache[block_number] = self.headers.header(block_number)
        return self._header_cache[block_number]

    def counts(self) -> dict[str, int]:
        return {
            "allowed": self.journal.allowed,
            "rejected": self.journal.rejected,
            "total": self.journal.seq,
        }


def _fallback_height(params: dict[str, Any], *, default: int) -> int:
    """Height to stamp in leaky mode when the guard was bypassed.

    Uses whatever block the caller named so the damage is visible in the
    envelope itself; falls back to the cutoff when nothing parseable was given.
    """
    raw = params.get("toBlock", params.get("tag"))
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        try:
            return int(raw, 16) if raw.startswith("0x") else int(raw, 10)
        except ValueError:
            return default
    return default


__all__ = ["ToolLayer"]
