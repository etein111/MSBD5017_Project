"""Tool-layer errors.

``PITViolation`` is not an ordinary error — it is a *successful observation* of
the control working. The journal records it, the report counts it, and the only
configuration where it is expected is L (the deliberately leaky control).
"""

from __future__ import annotations


class ToolError(Exception):
    """Base class for tool-layer failures."""


class PITViolation(ToolError):
    """A query tried to reach past the dataset cutoff.

    Carries enough context to write the journal entry without re-deriving
    anything: which tool, what it asked for, what the cutoff was.
    """

    def __init__(self, *, tool: str, requested: object, cutoff: int, reason: str) -> None:
        self.tool = tool
        self.requested = requested
        self.cutoff = cutoff
        self.reason = reason
        super().__init__(f"{tool} requested {requested!r} beyond cutoff {cutoff} ({reason})")

    def as_journal_reason(self) -> dict[str, object]:
        return {
            "code": "PITViolation",
            "reason": self.reason,
            "requested": self.requested,
            "cutoff": self.cutoff,
        }


class UnknownMethod(ToolError):
    """The tool layer only exposes a closed set of RPC methods (plan.md §C.4)."""
