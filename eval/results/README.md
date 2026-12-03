# `eval/results/` — where numbers live before they reach the report

Every table in the report must be reproducible from this directory with one command.
Two rules keep that true:

1. **Nothing here is hand-edited.** Files are written by
   `python -m eval.replay --runs <dir> --out <dir>` (or by the experiment scripts in
   `eval/`), and the command that produced each file is written in its `source` field.
2. **Synthetic output is labelled three times**: `"synthetic": true` in the JSON, a
   `SYNTHETIC` line in the markdown table, and a directory named `example/`. If any of
   the three is missing from a file you are about to quote, stop and regenerate it.

## Layout

```
eval/results/
  README.md                 this file
  example/                  SYNTHETIC — exercises the code, not a result
    runs/{A,B,C,L}/*.json   generated run records (gitignored; recreate with the script)
    summary.json            E1 + E2 + E3 per configuration
    table.md                the same numbers, rendered
  replay/                   REAL replay results (I2) — produced after I1
    summary.json
    table.md
  leakage/                  E4 injection sweep (real bundle)
    injection.json
  reproduction/             I5 clean-room spot check (aggregate + console log)
    summary.json
    run.log
  live/                     REAL I3 live commitments on Sepolia (rule plans)
    prices.json             slot0 prices at entry / horizon end, fetched after finality
    summary.json            one row per signal + aggregates
    table.md
```

## Commands

| what | command |
|---|---|
| example (synthetic) | `python scripts/tooling/make_example_records.py && python -m eval.replay --runs eval/results/example/runs --out eval/results/example --synthetic` |
| real replay (I2) | `python -m eval.replay --runs runs/replay-final --out eval/results/replay` |
| E4 injection, synthetic | `python -m eval.injection --synthetic` |
| E4 injection, real bundle | `python -m eval.injection --bundle runs/replay-final/bundles/C/<run_id> --dataset runs/b1/is-dataset-v1 --out eval/results/leakage/injection.json` |
| I3 live summary | `python -m scripts.live_summary --fetch-prices` (reads `runs/i3/<day>/`; drop `--fetch-prices` to rebuild from the committed `prices.json` only) |
| I5 clean-room spot check | `python scripts/tooling/c7_prepare.py --runs runs/replay-final --out runs/c7 --per-window 6 --stride 8` then `python -m verifier.cli reproduce ... --max-envelopes 16` (exact command in `docs/reproduction_report.md`) |

`leakage/injection.json` is the **real-bundle** measurement: a committed replay bundle
plus one envelope actually read past its cutoff from the published B7 dataset. It
carries `"synthetic": false` and names the bundle and dataset it came from. The
synthetic ladder still exists for unit tests and is not a result.

`runs/` is gitignored: the raw run directories are large and belong on the machine
that produced them. What is committed is the *summary*, plus the seeds and the exact
command, which is enough to regenerate it.

`live/` is built from the live run directories, not from run records: `eval.replay`
compares `committed_at_block` with mainnet heights, which is wrong when the commitment
is on Sepolia. The live table measures commit-before-entry against the mainnet head
read just before the send, and latency in seconds. Its `prices.json` is the one place
outcome prices are committed; they are read at exact mainnet heights only after each
horizon end is finalized, and never enter a bundle.

## What is **not** in here

* Prices and outcomes: they live with the run records (`forward_return`) and, for
  recomputation, in the oracle files produced after each horizon ends
  (`eval/outcomes.py`). They are deliberately not part of any bundle — a bundle that
  contained post-cutoff prices would be a leak.
* Per-signal verification reports: those go to `runs/<run>/reports/` and are summarised
  into `summary.json` here. One worked example is checked in under
  `runs/demo/report.json`… which is gitignored, so reproduce it with
  `python -m verifier.cli demo`.
