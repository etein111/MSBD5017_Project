"""``tool_calls.jsonl`` — the audit trail of what the agent was allowed to see.

One line per tool invocation, **including rejected ones**. A file that only
records successes cannot answer the question the verifier asks ("did it ever try
to look past the cutoff?"), and plan.md §C.4 requires the ``allowed=false``
count to appear in the report.

Field set is frozen at Gate 0 (plan.md §C.4):

    seq, tool, args, as_of_block, allowed, request_hash, response_hash

Rejections additionally carry ``reason``. No timestamps: the journal must be
reproducible byte-for-byte from the same inputs, and the block height already
provides ordering that matters.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TextIO

from schemas.canon import FloatInPayload, NonCanonicalType, sha256_hex, sha256_payload

_FALLBACK_ERRORS = (FloatInPayload, NonCanonicalType, TypeError, ValueError)


def _request_hash(request: Any) -> str:
    """Hash the request, surviving the very inputs that cause rejections.

    A rejected request can itself be unhashable — a float block tag, a ``None``
    where a number belongs. The journal must still record it (a rejection that
    leaves no trace is indistinguishable from a rejection that never happened),
    so on failure every non-canonical leaf is replaced by its ``repr``. That
    keeps the hash deterministic and only affects rejection lines; allowed
    requests are float-free by the time they get here, because the envelope
    validator enforces it.
    """
    try:
        return sha256_payload(request)
    except _FALLBACK_ERRORS:
        return sha256_payload(_repr_non_json(request))


def _repr_non_json(node: Any) -> Any:
    if isinstance(node, bool) or node is None or isinstance(node, (int, str)):
        return node
    if isinstance(node, float):
        return {"$repr": repr(node)}
    if isinstance(node, dict):
        return {str(k): _repr_non_json(v) for k, v in node.items()}
    if isinstance(node, (list, tuple)):
        return [_repr_non_json(v) for v in node]
    return {"$repr": repr(node)}


class ToolCallJournal:
    """Append-only JSONL writer with a monotonic ``seq``."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh: TextIO = self.path.open("w", encoding="utf-8", newline="\n")
        self._seq = 0
        self.rejected = 0
        self.allowed = 0

    # ------------------------------------------------------------------ write

    def _emit(self, entry: dict[str, Any]) -> dict[str, Any]:
        self._fh.write(json.dumps(entry, sort_keys=True) + "\n")
        self._fh.flush()
        return entry

    def record_allowed(
        self,
        *,
        tool: str,
        args: dict[str, Any],
        as_of_block: int,
        request: Any,
        raw_response: bytes,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._seq += 1
        self.allowed += 1
        entry: dict[str, Any] = {
            "seq": self._seq,
            "tool": tool,
            "args": args,
            "as_of_block": as_of_block,
            "allowed": True,
            "request_hash": _request_hash(request),
            "response_hash": sha256_hex(raw_response),
        }
        if extra:
            entry.update(extra)
        return self._emit(entry)

    def record_rejected(
        self,
        *,
        tool: str,
        args: dict[str, Any],
        as_of_block: int,
        request: Any,
        reason: dict[str, Any],
    ) -> dict[str, Any]:
        self._seq += 1
        self.rejected += 1
        return self._emit(
            {
                "seq": self._seq,
                "tool": tool,
                "args": args,
                "as_of_block": as_of_block,
                "allowed": False,
                "request_hash": _request_hash(request),
                "response_hash": None,
                "reason": reason,
            }
        )

    # ------------------------------------------------------------------- misc

    @property
    def seq(self) -> int:
        return self._seq

    def close(self) -> None:
        if not self._fh.closed:
            self._fh.close()

    def __enter__(self) -> ToolCallJournal:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def read_entries(self) -> list[dict[str, Any]]:
        """Re-read the file (used by tests and by the verifier)."""
        if not self.path.exists():
            return []
        return [
            json.loads(line)
            for line in self.path.read_text("utf-8").splitlines()
            if line.strip()
        ]
