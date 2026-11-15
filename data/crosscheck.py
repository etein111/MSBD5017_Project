"""Compare stored B1 envelopes with a second provider (B5).

A difference is classified, never treated as tampering by itself:

* ``match``        the consensus fields and the response are identical;
* ``format``       the same chain facts in a different representation
                   (hex case, extra or missing non-consensus log fields);
* ``value``        a consensus field or the response differs;
* ``unavailable``  the second provider could not answer the query.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from agent.tools.context import parse_block, resolve_block
from schemas.envelope import DataEnvelope

#: Log fields fixed by consensus. Anything else (``blockTimestamp`` and the
#: like) is provider decoration and only counts as a format difference.
LOG_FIELDS = (
    "address", "blockHash", "blockNumber", "data", "logIndex", "removed",
    "topics", "transactionHash", "transactionIndex",
)

#: ``(method, params, block_number) -> result``; header lookup returns ``(hash, timestamp)``.
Call = Callable[[str, dict, int], object]
Header = Callable[[int], tuple[str, int]]


@dataclass(frozen=True)
class Comparison:
    index: int
    method: str
    block_number: int
    status: str
    details: tuple[str, ...] = field(default=())


def _lower(value: object) -> object:
    if isinstance(value, str):
        return value.lower()
    if isinstance(value, list):
        return [_lower(item) for item in value]
    return value


def _log_key(log: dict) -> tuple:
    return (int(log["blockNumber"], 16), int(log["logIndex"], 16))


def compare_logs(primary: Sequence[dict], secondary: Sequence[dict]) -> tuple[str, list[str]]:
    """Compare two log arrays for the same range; return (status, details)."""
    details: list[str] = []
    first = {_log_key(log): log for log in primary}
    second = {_log_key(log): log for log in secondary}
    if len(first) != len(primary) or len(second) != len(secondary):
        return "value", ["duplicate block/logIndex in a response"]
    if first.keys() != second.keys():
        missing = len(first.keys() - second.keys())
        extra = len(second.keys() - first.keys())
        return "value", [f"log sets differ: {missing} only in primary, {extra} only in secondary"]
    status = "match"
    for key in sorted(first):
        a, b = first[key], second[key]
        for name in LOG_FIELDS:
            if name not in a or name not in b:
                if name in a or name in b:
                    return "value", [f"log {key} lacks consensus field {name} on one side"]
                continue
            if a[name] == b[name]:
                continue
            if _lower(a[name]) == _lower(b[name]):
                status = "format"
                details.append(f"log {key} {name}: hex case")
            else:
                return "value", [f"log {key} {name} differs"]
        extra = sorted(set(a) ^ set(b))
        if extra:
            status = "format"
            details.append(f"log {key}: non-consensus fields {extra}")
    return status, sorted(set(details))


def _split_log_ranges(params: dict, height: int, page: int) -> list[tuple[dict, int]]:
    start = parse_block(params["fromBlock"], tool="eth_getLogs", field="fromBlock", cutoff=height)
    return [
        ({**params, "fromBlock": hex(first), "toBlock": hex(min(height, first + page - 1))},
         min(height, first + page - 1))
        for first in range(start, height + 1, page)
    ]


def compare_envelope(
    index: int, envelope: DataEnvelope, call: Call, header: Header, *, log_page: int
) -> Comparison:
    """Re-read one envelope from the second provider and classify the result."""
    method, params = envelope.method, envelope.params
    height = resolve_block(params, tool=method, cutoff=envelope.block_number)
    details: list[str] = []
    try:
        block_hash, timestamp = header(height)
        if method == "eth_getLogs":
            response: object = []
            for sub, sub_height in _split_log_ranges(params, height, log_page):
                part = call(method, sub, sub_height)
                if not isinstance(part, list):
                    raise ValueError("eth_getLogs did not return an array")
                response.extend(part)
        else:
            response = call(method, params, height)
    except Exception as exc:  # noqa: BLE001 - every provider failure is a recorded outcome
        return Comparison(index, method, height, "unavailable", (f"{type(exc).__name__}: {exc}",))

    if block_hash.lower() != envelope.block_hash or timestamp != envelope.block_timestamp:
        return Comparison(index, method, height, "value", ("block header differs",))
    if method == "eth_getLogs":
        status, details = compare_logs(envelope.response, response)
    elif response == envelope.response:
        status = "match"
    elif _lower(response) == _lower(envelope.response):
        status, details = "format", ["hex case"]
    else:
        status, details = "value", ["response differs"]
    return Comparison(index, method, height, status, tuple(details))


def sample_indices(total_logs: int, total: int, count: int, seed: int) -> list[int]:
    """Pick ``count`` envelope ids, half from log pages and half from state calls."""
    if not 0 < total_logs < total:
        raise ValueError("expected both log and state envelopes")
    rng = random.Random(seed)
    logs = count // 2
    picks = rng.sample(range(total_logs), min(logs, total_logs))
    picks += rng.sample(range(total_logs, total), min(count - logs, total - total_logs))
    return sorted(picks)
