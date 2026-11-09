"""Deterministic executor — **interface frozen at Gate 0 (G4)**.

Contract
--------
``execute(plan, metrics, version) -> SignalRecord`` is a **pure function**:

* same ``(plan, metrics, version)`` ⇒ byte-identical ``SignalRecord`` on any
  machine, at any time, forever (this is what makes verifier level L2 possible);
* no network, no clock, no randomness, no environment variables, no filesystem
  writes. ``tests/test_executor_purity.py`` enforces this by static import scan;
* ``metrics`` is a read-only table already pinned to the dataset cutoff; the
  executor must never fetch anything.

Why the version is a parameter and not a global: the verifier replays an
historical signal with the version recorded in that signal. A global constant
would silently upgrade old signals on the next code change.

Implementation status: STUB. The signature and the code-hash rule are final;
the body lands in A5 (2026-11-20 ~ 11-22).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol, runtime_checkable

from schemas.canon import code_hash
from schemas.plan import SignalPlan
from schemas.signal import SignalRecord

#: Bump on any change to numeric semantics. Never bump for formatting.
EXECUTOR_VERSION = "executor/1.0"

_PACKAGE_DIR = Path(__file__).resolve().parent


@runtime_checkable
class MetricsTable(Protocol):
    """Read-only view the executor is allowed to touch.

    Concrete implementation (A3) owns column order, dtypes and determinism; the
    executor only sees this narrow surface so that a change in table storage
    cannot change a signal.
    """

    asset: str
    as_of_block: int

    def series(self, metric: str, window_blocks: int) -> Sequence[int]:
        """Integers only — the table never exposes floats (see canon._walk)."""
        ...

    def value(self, metric: str, window_blocks: int) -> int: ...


def execute(plan: SignalPlan, metrics: MetricsTable, version: str) -> SignalRecord:
    """Run ``plan`` against ``metrics``. Pure."""
    raise NotImplementedError("A5: executor body lands 2026-11-20 (see docs/impl_log.md)")


def compute_code_hash(version: str = EXECUTOR_VERSION) -> str:
    """Digest of the executor sources, used as the on-chain ``codeHash``.

    Covers every ``*.py`` under ``agent/executor/`` in sorted path order. A
    comment-only edit still changes the digest — that is intentional and cheap;
    the alternative (AST normalisation) buys nothing at this scale.
    """
    sources = []
    for path in sorted(_PACKAGE_DIR.rglob("*.py")):
        sources.append((path.relative_to(_PACKAGE_DIR).as_posix(), path.read_bytes()))
    return code_hash(version, sources)
