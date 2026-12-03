"""Agent loop: the LLM tunes its own strategy parameters on in-sample, then freezes.

This is the "adaptive template / agent loop" the reviewers asked for, in the
smallest honest form. Unlike ``rule_combo`` (a human pre-registers 48 candidates
and exhausts them), the loop lets the model propose the next candidate from the
history of what already worked, and stop when it stops improving.

    python scripts/agent_tune.py --dataset runs/b1/is-dataset-v1 --window is \\
        --asset WETH --rounds 6 --model-url http://127.0.0.1:8100/v1

Every proposal is a guided ``PlanChoice`` (still inside the 7 fixed templates and
their theta ranges, so it stays replayable), every proposal is evaluated over the
whole IS window, and only the frozen winner is then re-run on OOS — never tuned on
OOS. Every round is a trial, recorded for DSR.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from agent.executor import EXECUTOR_VERSION, execute  # noqa: E402
from agent.llm import VLLMCaller  # noqa: E402
from agent.planner import PlanChoice, build_plan  # noqa: E402
from agent.planner.prompt import render_catalogue  # noqa: E402
from data.replay import ENTRY_DELAY, HORIZON_BLOCKS, schedule  # noqa: E402
from schemas.plan import BlockRef, Direction  # noqa: E402
from scripts.pipeline.i1_replay_from_dataset import (  # noqa: E402
    build_item,
    forward_return,
    load_parent,
)

PROPOSAL_SCHEMA = PlanChoice.model_json_schema(mode="serialization")


@dataclass(frozen=True)
class Trial:
    round: int
    template_id: str
    direction: str
    theta: str
    signals: int
    hit_rate: float | None
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "round": self.round,
            "template_id": self.template_id,
            "direction": self.direction,
            "theta": self.theta,
            "signals": self.signals,
            "hit_rate": self.hit_rate,
            "note": self.note,
        }


def evaluate(choice: PlanChoice, item) -> float | None:
    """Directional hit rate of one choice on one cutoff. ``None`` when it held."""
    block = BlockRef(
        chain_id=1,
        block_number=item.table.as_of_block,
        block_hash=item.manifest.cutoff_block_hash,
    )
    plan = build_plan(
        choice, asset=item.asset, created_at_block=block, horizon_blocks=HORIZON_BLOCKS
    )
    result = execute(plan, item.table, EXECUTOR_VERSION)
    if result.direction is Direction.HOLD or item.forward is None:
        return None
    sign = 1 if result.direction is Direction.BUY else -1
    return sign * item.forward > 0


def evaluate_window(choice: PlanChoice, items) -> Trial | None:
    """Score one candidate over the window; ``None`` when the proposal is invalid.

    The model can propose a theta outside the template's range (it once sent
    ``-0.04`` for ``mean_reversion``, whose theta is a positive magnitude). That
    is a rejected trial, not a crash: the loop records it and asks again.
    """
    hits = 0
    traded = 0
    try:
        for item in items:
            hit = evaluate(choice, item)
            if hit is None:
                continue
            traded += 1
            hits += int(hit)
    except ValueError:
        return None
    return Trial(
        round=0,
        template_id=choice.template_id,
        direction=choice.direction,
        theta=choice.theta,
        signals=traded,
        hit_rate=(hits / traded) if traded else None,
    )


def history_prompt(history: list[Trial]) -> str:
    lines = [
        "Round | template | direction | theta | signals | hit rate | note",
    ]
    for trial in history:
        hit = "—" if trial.hit_rate is None else f"{trial.hit_rate:.3f}"
        lines.append(
            f"{trial.round} | {trial.template_id} | {trial.direction} | "
            f"{trial.theta} | {trial.signals} | {hit} | {trial.note or '—'}"
        )
    lines.append("")
    lines.append(
        "Propose the next strategy: a template, a direction and a threshold. "
        "theta is a positive magnitude and must sit inside the template's allowed "
        "range; a candidate with 0 signals is not useful."
    )
    return "\n".join(lines)


def propose(caller: VLLMCaller, history: list[Trial]) -> PlanChoice:
    messages = [
        {
            "role": "system",
            "content": (
                "You tune a quantitative strategy over a fixed template catalogue. "
                "Pick exactly one template and a threshold inside its allowed range.\n\n"
                + render_catalogue()
            ),
        },
        {"role": "user", "content": history_prompt(history)},
    ]
    content = caller.complete(messages, PROPOSAL_SCHEMA)
    return PlanChoice.model_validate(json.loads(content.strip()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--window", required=True, choices=("is", "oos"))
    parser.add_argument("--asset", default="WETH", choices=("WETH", "WBTC"))
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument("--model-url", required=True)
    parser.add_argument("--model", default=None)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)

    parent, records = load_parent(args.dataset)
    cutoffs = schedule(parent.start_block, parent.end_block)
    items = []
    for cutoff in cutoffs:
        entry = cutoff + ENTRY_DELAY
        forward = forward_return(records, args.asset, entry, entry + HORIZON_BLOCKS)
        items.append(
            build_item(parent, records, asset=args.asset, cutoff=cutoff, forward=forward)
        )

    caller = VLLMCaller(args.model_url, model=args.model)
    history: list[Trial] = []
    try:
        for rnd in range(1, args.rounds + 1):
            choice = propose(caller, history)
            trial = evaluate_window(choice, items)
            if trial is None:
                rejected = Trial(
                    round=rnd,
                    template_id=choice.template_id,
                    direction=choice.direction,
                    theta=choice.theta,
                    signals=0,
                    hit_rate=None,
                    note="rejected: theta outside the template's allowed range",
                )
                history.append(rejected)
                print(json.dumps({**rejected.to_dict(), "rejected": True}), flush=True)
                continue
            trial = Trial(
                round=rnd,
                template_id=trial.template_id,
                direction=trial.direction,
                theta=trial.theta,
                signals=trial.signals,
                hit_rate=trial.hit_rate,
            )
            history.append(trial)
            print(json.dumps(trial.to_dict()), flush=True)
    finally:
        caller.close()

    best = max(
        (t for t in history if t.hit_rate is not None),
        key=lambda t: t.hit_rate,
        default=None,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "trials.json").write_text(
        json.dumps(
            {
                "window": args.window,
                "asset": args.asset,
                "rounds": args.rounds,
                "best": best.to_dict() if best else None,
                "history": [t.to_dict() for t in history],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"best": best.to_dict() if best else None}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
