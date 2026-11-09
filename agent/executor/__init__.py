"""Deterministic executor — **interface frozen at Gate 0 (G4), revised for A5**.

Contract
--------
``execute(plan, metrics, version) -> ExecutionResult`` is a **pure function**:

* same ``(plan, metrics, version)`` ⇒ byte-identical ``ExecutionResult`` on any
  machine, at any time, forever (this is what makes verifier level L2 possible);
* no network, no clock, no randomness, no environment variables, no filesystem
  writes. ``tests/test_executor_purity.py`` enforces this by static import scan;
* ``metrics`` is a read-only table already pinned to the dataset cutoff; the
  executor must never fetch anything.

**Revision (2026-11-09).** Gate 0 had written ``-> SignalRecord``, but that
return type is unimplementable purely: ``SignalRecord`` needs the dataset root,
the entry block (a future value chosen by the runner) and an observation
timestamp, none of which is a function of ``(plan, metrics)``. The decision and
the record are now separate:

* ``execute`` returns ``ExecutionResult`` (status, direction, confidence,
  evidence, plan_hash, cutoff, executor version);
* ``build_signal_record(result, plan, dataset_id=..., dataset_root=...,
  entry_block=..., signal_timestamp=...)`` attaches identity and derives
  ``signal_id``.

The call shape C5/B10 depend on — ``execute(plan, metrics, version)`` — is
unchanged. See ``docs/impl_log.md`` §5.6.

Why the version is a parameter and not a global: the verifier replays an
historical signal with the version recorded in that signal. A global constant
would silently upgrade old signals on the next code change.
"""

from __future__ import annotations

from pathlib import Path

from schemas.canon import code_hash

from .evaluate import execute
from .protocols import MetricsTable
from .record import build_signal_record
from .result import ExecutionResult, ExecutorError, Status

#: Bump on any change to numeric semantics. Never bump for formatting.
EXECUTOR_VERSION = "executor/1.0"

_PACKAGE_DIR = Path(__file__).resolve().parent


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


__all__ = [
    "EXECUTOR_VERSION",
    "ExecutionResult",
    "ExecutorError",
    "MetricsTable",
    "Status",
    "build_signal_record",
    "compute_code_hash",
    "execute",
]
