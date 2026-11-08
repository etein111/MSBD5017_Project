"""Point-in-time context and block resolution.

The whole PIT guarantee reduces to one rule enforced here: **a request is
admissible only if it names a concrete block number that is <= the cutoff.**
Everything else — "latest", "safe", "pending", "finalized" — is rejected by
construction, because a request whose answer depends on *when you asked* cannot
be replayed by a third party.

This module has no I/O, so it is exhaustively testable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import PITViolation

#: Tags that make an answer depend on wall-clock time or on the node's opinion
#: of finality. Neither is replayable.
FORBIDDEN_TAGS = frozenset({"latest", "pending", "safe", "finalized", "earliest"})

_HEX_RE = re.compile(r"^0x[0-9a-fA-F]+$")
_DEC_RE = re.compile(r"^[0-9]+$")

#: Methods whose block range lives in ``fromBlock``/``toBlock`` rather than in a
#: single block tag. Only ``eth_getLogs`` in our set.
RANGE_METHODS = frozenset({"eth_getLogs"})


@dataclass(frozen=True)
class PITContext:
    """The cutoff a run is pinned to.

    ``block_hash`` is optional because the tool layer may be constructed before
    the header is fetched; when present it lets the journal bind the cutoff to a
    specific chain state rather than to a height that could be reorged.
    """

    chain_id: int
    as_of_block: int
    block_hash: str | None = None

    def __post_init__(self) -> None:
        if self.as_of_block < 0:
            raise ValueError("as_of_block must be >= 0")
        if self.chain_id < 1:
            raise ValueError("chain_id must be >= 1")


def parse_block(value: object, *, tool: str, field: str, cutoff: int) -> int:
    """Turn a block reference into an integer height, or raise ``PITViolation``.

    Accepts an int, a decimal string, or a hex string. Anything else — including
    every tag in ``FORBIDDEN_TAGS`` — is a violation. The error names the field
    so the journal entry is self-explanatory.
    """
    if isinstance(value, bool):  # bool is an int; refuse it explicitly
        raise PITViolation(tool=tool, requested=value, cutoff=cutoff, reason=f"{field}:bool")

    if isinstance(value, int):
        height = value
    elif isinstance(value, str):
        if value.lower() in FORBIDDEN_TAGS:
            raise PITViolation(
                tool=tool, requested=value, cutoff=cutoff, reason=f"{field}:unpinned_tag"
            )
        if _HEX_RE.match(value):
            height = int(value, 16)
        elif _DEC_RE.match(value):
            height = int(value, 10)
        else:
            raise PITViolation(
                tool=tool, requested=value, cutoff=cutoff, reason=f"{field}:unparseable"
            )
    else:
        raise PITViolation(
            tool=tool,
            requested=value,
            cutoff=cutoff,
            reason=f"{field}:type={type(value).__name__}",
        )

    if height < 0:
        raise PITViolation(tool=tool, requested=value, cutoff=cutoff, reason=f"{field}:negative")
    if height > cutoff:
        raise PITViolation(
            tool=tool, requested=value, cutoff=cutoff, reason=f"{field}:after_cutoff"
        )
    return height


def resolve_block(params: dict, *, tool: str, cutoff: int) -> int:
    """Validate the block reference(s) in ``params`` and return the envelope height.

    For ``eth_getLogs`` this checks the log range (see ``check_log_range``) and
    returns ``toBlock`` — the envelope is stamped at the last block the answer
    could have observed. For everything else it reads ``params["tag"]``.
    """
    if tool in RANGE_METHODS:
        return check_log_range(params, tool=tool, cutoff=cutoff)

    if "tag" not in params:
        raise PITViolation(tool=tool, requested=None, cutoff=cutoff, reason="tag:missing")
    return parse_block(params["tag"], tool=tool, field="tag", cutoff=cutoff)


def check_log_range(params: dict, *, tool: str, cutoff: int) -> int:
    """``eth_getLogs`` must be bounded and must end at or before the cutoff.

    An unbounded ``fromBlock`` is rejected too: ``0x0..cutoff`` is a legal but
    ruinous query that a free-tier provider will throttle, and silently widening
    the window changes what the answer means.
    """
    start_raw = params.get("fromBlock")
    end_raw = params.get("toBlock")
    if start_raw is None or end_raw is None:
        raise PITViolation(
            tool=tool, requested=params, cutoff=cutoff, reason="range:unbounded"
        )

    start = parse_block(start_raw, tool=tool, field="fromBlock", cutoff=cutoff)
    end = parse_block(end_raw, tool=tool, field="toBlock", cutoff=cutoff)
    if start > end:
        raise PITViolation(
            tool=tool, requested=params, cutoff=cutoff, reason="range:inverted"
        )
    return end
