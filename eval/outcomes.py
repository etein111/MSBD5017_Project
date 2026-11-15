"""Realised outcomes: where the forward return comes from, and why it is separate.

The forward return must **not** come from the dataset. A dataset that contains
post-cutoff prices would be a leak by construction, and a verifier that computed
outcomes from the committed bundle would happily certify that leak.

So outcomes come from their own source, fetched after the horizon ended:

``MappingOracle``
    A dict of ``block -> price``, for tests.
``JsonOracle``
    ``{"schema_version": "price-oracle/1.0", "prices": {"<block>": "<decimal>"}}``,
    written after the fact by the evaluation step. Prices are decimal strings for
    the same reason returns are: a float here would make two runs of the report
    disagree in the last digit.

The oracle is trusted for *price*, and only for price. A wrong outcome changes the
reported hit rate; it cannot make an unverifiable signal verifiable, because L0–L3
never look at this file.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Protocol, runtime_checkable

from eval.records import SignalOutcome

__all__ = [
    "JsonOracle",
    "MappingOracle",
    "PriceOracle",
    "forward_return",
    "realized_direction",
    "resolve_returns",
]

SCHEMA_VERSION = "price-oracle/1.0"


@runtime_checkable
class PriceOracle(Protocol):
    def price_at(self, block: int) -> Decimal:
        """USD price of the base asset at ``block``. Raises ``KeyError`` if absent."""
        ...


class MappingOracle:
    """In-memory prices, for tests and for small fixtures."""

    def __init__(self, prices: Mapping[int, Decimal | str | int]) -> None:
        self._prices = {int(block): Decimal(str(price)) for block, price in prices.items()}

    def price_at(self, block: int) -> Decimal:
        try:
            return self._prices[int(block)]
        except KeyError:
            raise KeyError(f"no price for block {block}") from None


class JsonOracle:
    """Price series published after the horizon ended."""

    def __init__(self, prices: Mapping[int, Decimal | str]) -> None:
        self._prices = {int(block): Decimal(str(price)) for block, price in prices.items()}

    @classmethod
    def load(cls, path: Path | str) -> JsonOracle:
        payload = json.loads(Path(path).read_text("utf-8"))
        if payload.get("schema_version") != SCHEMA_VERSION:
            raise ValueError(
                f"unknown price-oracle schema {payload.get('schema_version')!r}; "
                f"expected {SCHEMA_VERSION!r}"
            )
        return cls(payload["prices"])

    def price_at(self, block: int) -> Decimal:
        try:
            return self._prices[int(block)]
        except KeyError:
            raise KeyError(f"no price for block {block}") from None


def forward_return(oracle: PriceOracle, *, entry_block: int, horizon_end_block: int) -> Decimal:
    """``price(horizon_end) / price(entry) - 1``, gross of fees and slippage.

    The project reports paper-trading gross returns only (plan.md §D.3); nothing
    here models fills, so no number produced by this function may be presented as a
    tradable return.
    """
    if horizon_end_block <= entry_block:
        raise ValueError(
            f"horizon end {horizon_end_block} must follow entry {entry_block}"
        )
    entry = oracle.price_at(entry_block)
    if entry <= 0:
        raise ValueError(f"entry price must be positive, got {entry}")
    end = oracle.price_at(horizon_end_block)
    return end / entry - 1


def realized_direction(value: Decimal) -> int:
    """``1`` up, ``-1`` down, ``0`` unchanged — the sign of the realised move."""
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


def resolve_returns(
    records: list[SignalOutcome], oracle: PriceOracle
) -> tuple[list[SignalOutcome], list[SignalOutcome]]:
    """Fill in ``forward_return`` where the oracle can, and report what it could not.

    A signal whose horizon-end price is missing stays with ``forward_return=None``
    and is excluded from the performance numbers rather than dropped silently: the
    count of excluded signals is part of the report, because a convenient exclusion
    rule is exactly how a small sample gets inflated.
    """
    resolved: list[SignalOutcome] = []
    unresolved: list[SignalOutcome] = []
    for record in records:
        if record.forward_return is not None:
            resolved.append(record)
            continue
        try:
            value = forward_return(
                oracle,
                entry_block=record.entry_block,
                horizon_end_block=record.entry_block + record.horizon_blocks,
            )
        except (KeyError, InvalidOperation, ValueError):
            unresolved.append(record)
            continue
        resolved.append(replace(record, forward_return=value))
    return resolved, unresolved
