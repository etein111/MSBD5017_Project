"""G4 gate: the executor's *contract*, not its body.

L2 verification is only meaningful if `execute` is a pure function. Purity is
enforced here statically (no forbidden imports anywhere under
`agent/executor/`), so the rule cannot be broken by accident during A5.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

from agent import executor
from agent.executor import ExecutionResult, ExecutorError  # noqa: F401
from schemas import SignalRecord

EXECUTOR_DIR = Path(executor.__file__).resolve().parent

#: Anything that could make the output depend on something other than
#: (plan, metrics, version).
FORBIDDEN_IMPORTS = {
    "requests",
    "httpx",
    "urllib",
    "urllib3",
    "socket",
    "web3",
    "random",
    "secrets",
    "time",
    "datetime",
    "os",
    "subprocess",
    "multiprocessing",
    "threading",
    "asyncio",
}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text("utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_executor_package_has_no_impure_imports() -> None:
    offenders: dict[str, set[str]] = {}
    for path in EXECUTOR_DIR.rglob("*.py"):
        bad = _imported_modules(path) & FORBIDDEN_IMPORTS
        if bad:
            offenders[path.name] = bad
    assert not offenders, f"executor must stay pure; found {offenders}"


def test_execute_signature_is_frozen() -> None:
    """G4 revision (2026-11-09): returns ExecutionResult, arity unchanged."""
    sig = inspect.signature(executor.execute)
    assert list(sig.parameters) == ["plan", "metrics", "version"]
    assert sig.return_annotation in (ExecutionResult, "ExecutionResult")


def test_build_signal_record_signature_is_frozen() -> None:
    sig = inspect.signature(executor.build_signal_record)
    assert list(sig.parameters) == [
        "result",
        "plan",
        "dataset_id",
        "dataset_root",
        "entry_block",
        "signal_timestamp",
    ]
    assert sig.return_annotation in (SignalRecord, "SignalRecord")


def test_execute_is_callable_and_documented() -> None:
    assert callable(executor.execute)
    assert executor.execute.__doc__


def test_version_constant_present() -> None:
    assert executor.EXECUTOR_VERSION == "executor/1.0"


def test_code_hash_is_stable_and_version_sensitive() -> None:
    a = executor.compute_code_hash()
    b = executor.compute_code_hash()
    assert a == b
    assert a.startswith("0x") and len(a) == 66
    assert executor.compute_code_hash("executor/2.0") != a
