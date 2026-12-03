"""Generate an *example* run-record set that exercises ``eval.replay`` end to end.

    python scripts/make_example_records.py
    python -m eval.replay --runs eval/results/example/runs \
        --out eval/results/example --synthetic

**This produces synthetic data.** Its purpose is to prove that the evaluation code
runs, that the table renders, and that the four configurations line up in the shape
the experiment expects (C reuses B; L is the leaky positive control). It exists so
that I2 can be executed the day the real runs land, with no untested code left.

The numbers are generated from fixed seeds and mean nothing. Every output carries
``"synthetic": true``, the directory is named ``example``, and
``eval/results/README.md`` says so in one line — three independent signals that
these are not results, because one forgotten label is how a fixture ends up in a
report.

The structural properties are the real content:

* A has no commitment at all, so ``V_commit(A) = 0`` by construction;
* C's records are B's records plus a commit block and gas — the same ``signal_id``,
  the same direction, the same outcome;
* L's records are committed and verified, and the verifier flags them
  (``PIT_VIOLATION``), which is what makes its detection rate measurable.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

ASSETS = ("WETH", "WBTC")
#: 2023 Q4 and 2025 Q4, one signal per asset per week = 13 * 2 = 26 per window.
WEEK_BLOCKS_2023 = 18_223_165
WEEK_BLOCKS_2025 = 23_450_444
BLOCKS_PER_WEEK = 50_400
BLOCKS_PER_DAY = 7_200
HORIZON = 7_200


def _records(config: str, window: str, base_block: int, start_day: int, seed: int) -> list[dict]:
    # `hash()` is salted per process, which would make the fixture different on
    # every run; use the letters of the config name instead.
    rng = random.Random(sum(ord(ch) for ch in config) * 1_000 + seed)
    probe = random.Random(f"{config}-{window}-{seed}")
    # Hit probabilities are set so that the *shape* of the expected result is
    # visible (L looks better in-sample; C matches B exactly). They are invented.
    if config == "A":
        p_hit = 0.58 if window == "IS" else 0.47
    elif config == "L":
        p_hit = 0.66 if window == "IS" else 0.48
    else:
        p_hit = 0.54 if window == "IS" else 0.49

    out = []
    index = 0
    for week in range(13):
        for asset in ASSETS:
            index += 1
            cutoff = base_block + week * BLOCKS_PER_WEEK + (0 if asset == "WETH" else 3_600)
            entry = cutoff + 12
            direction = "BUY" if probe.random() < 0.6 else "SELL"
            hit = probe.random() < p_hit
            move = (0.012 if hit else -0.011) * (1 if direction == "BUY" else -1)
            move *= 0.4 + probe.random()
            forward = f"{move:.6f}"

            record = {
                "schema_version": "run-record/1.0",
                "run_id": f"example-{window.lower()}",
                "config": config,
                "window": window,
                "asset": asset,
                "cutoff_block": cutoff,
                "entry_block": entry,
                "horizon_blocks": HORIZON,
                "direction": direction,
                "status": "OK",
                "forward_return": forward,
                "verdict": "",
                "failure_code": "",
                "signal_id": "",
                "committed_at_block": None,
                "cutoff_timestamp": (start_day + week * 7) * 86_400,
                "commit_timestamp": None,
                "gas_used": None,
                "trial_index": None,
            }
            if config in ("B", "C", "L"):
                record["signal_id"] = f"0x{probe.getrandbits(256):064x}"
                record["trial_index"] = index
            if config in ("C", "L"):
                record["committed_at_block"] = cutoff + 4_000 + rng.randrange(0, 500)
                record["commit_timestamp"] = record["cutoff_timestamp"] + 12 * 4_200
                record["gas_used"] = 120_000 + rng.randrange(0, 40_000)
            if config == "C":
                # Only an on-chain commitment can pass L0, so B has no verdict at
                # all: it never ran through the verifier. C is the anchored copy.
                roll = probe.random()
                if roll < 0.94:
                    record["verdict"] = "complete"
                elif roll < 0.97:
                    record["verdict"] = "partial"
                    record["failure_code"] = "PIPELINE_REPLAY_FAILED"
                else:
                    record["verdict"] = "failed"
                    record["failure_code"] = "HASH_MISMATCH"
            if config == "L":
                record["verdict"] = "failed"
                record["failure_code"] = "PIT_VIOLATION"
            out.append(record)
    return out


def build() -> dict[str, list[dict]]:
    runs: dict[str, list[dict]] = {}
    for config in ("A", "B", "C", "L"):
        runs[config] = []
        for window, base, start_day in (
            ("IS", WEEK_BLOCKS_2023, 19_700),
            ("OOS", WEEK_BLOCKS_2025, 20_440),
        ):
            runs[config].extend(_records(config, window, base, start_day, seed=7))
    # C must be *B's artifacts*: same signal ids, same directions, same outcomes.
    # Its verification verdicts stay its own, because only C is anchored.
    by_id = {(r["window"], r["asset"], r["cutoff_block"]): r for r in runs["B"]}
    for record in runs["C"]:
        source = by_id[(record["window"], record["asset"], record["cutoff_block"])]
        record["signal_id"] = source["signal_id"]
        record["direction"] = source["direction"]
        record["forward_return"] = source["forward_return"]
    return runs


def main() -> int:
    root = REPO / "eval" / "results" / "example" / "runs"
    for config, records in build().items():
        target = root / config
        target.mkdir(parents=True, exist_ok=True)
        for index, record in enumerate(records):
            path = target / f"{index:03d}.json"
            path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"{config}: {len(records)} records -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
