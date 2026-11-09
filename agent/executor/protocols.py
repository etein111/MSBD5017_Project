"""The narrow read-only view the executor is allowed to touch.

Kept in its own module so ``evaluate`` can import it without a cycle through
``agent.executor.__init__``.

``interval`` was added when the body landed: a window in the DSL is measured in
**blocks**, and the table's series is sampled every ``interval`` blocks. Without
it the executor would have to guess the sample count of a 3600-block window,
and a guess is not something a bit-exact replay may contain.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable


@runtime_checkable
class MetricsTable(Protocol):
    """Read-only view the executor is allowed to touch.

    Concrete implementation (A3) owns column order, dtypes and determinism; the
    executor only sees this narrow surface so that a change in table storage
    cannot change a signal.
    """

    asset: str
    as_of_block: int
    interval: int

    def series(self, metric: str, window_blocks: int) -> Sequence[int]:
        """Integers only — the table never exposes floats (see canon._walk)."""
        ...

    def value(self, metric: str, window_blocks: int) -> int: ...


__all__ = ["MetricsTable"]
