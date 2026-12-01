"""A minimal CLI so the agent's plan is reviewable and callable from outside.

This is the "make it usable by a DeFi bot" surface, kept deliberately small:

    python -m agent.cli plan-to-code <plan.json>              # readable strategy
    python -m agent.cli execute <plan.json> <table.json>      # deterministic signal

``execute`` runs the *same* pure executor the verifier replays, so a bot or a
reviewer gets exactly the decision the pipeline commits — not a re-implementation.

**Audit scope.** ``execute`` proves one thing: the committed plan deterministically
produces the signal. It does **not** prove that the plan is sound, profitable, or
free of p-hacking; those are evaluation questions, not integrity questions.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

AUDIT_SCOPE = (
    "audit scope: execute() proves that the committed plan deterministically produces "
    "the signal. It does not prove the plan is sound, profitable, or free of "
    "p-hacking. Byte integrity and replayability are what the verifier attests; "
    "strategy quality is measured separately in eval/."
)

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agent.executor import EXECUTOR_VERSION, execute  # noqa: E402
from agent.metrics.table import MetricsTable  # noqa: E402
from agent.planner.codegen import plan_to_code  # noqa: E402
from schemas.plan import SignalPlan  # noqa: E402


def _load_plan(path: Path) -> SignalPlan:
    return SignalPlan.model_validate(json.loads(path.read_text("utf-8")))


def _load_table(path: Path) -> MetricsTable:
    from verifier.artifacts import table_from_payload

    return table_from_payload(json.loads(path.read_text("utf-8")))


def cmd_plan_to_code(args) -> int:
    plan = _load_plan(args.plan)
    sys.stdout.write(plan_to_code(plan))
    return 0


def cmd_execute(args) -> int:
    plan = _load_plan(args.plan)
    table = _load_table(args.table)
    result = execute(plan, table, EXECUTOR_VERSION)
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, epilog=AUDIT_SCOPE)
    sub = parser.add_subparsers(dest="command", required=True)
    code = sub.add_parser("plan-to-code", help="render a plan as readable strategy code")
    code.add_argument("plan", type=Path)
    code.set_defaults(func=cmd_plan_to_code)
    run = sub.add_parser("execute", help="execute a plan against a metrics table")
    run.add_argument("plan", type=Path)
    run.add_argument("table", type=Path)
    run.set_defaults(func=cmd_execute)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
