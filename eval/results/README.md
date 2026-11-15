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
  leakage/                  E4 injection sweep (real bundles, when available)
    injection.json
```

## Commands

| what | command |
|---|---|
| example (synthetic) | `python scripts/make_example_records.py && python -m eval.replay --runs eval/results/example/runs --out eval/results/example --synthetic` |
| real replay (I2) | `python -m eval.replay --runs runs/replay --out eval/results/replay` |
| E4 injection | `python -c "from eval.injection import run_injection; ..."` or the runner under `eval/` |

`runs/` is gitignored: the raw run directories are large and belong on the machine
that produced them. What is committed is the *summary*, plus the seeds and the exact
command, which is enough to regenerate it.

## What is **not** in here

* Prices and outcomes: they live with the run records (`forward_return`) and, for
  recomputation, in the oracle files produced after each horizon ends
  (`eval/outcomes.py`). They are deliberately not part of any bundle — a bundle that
  contained post-cutoff prices would be a leak.
* Per-signal verification reports: those go to `runs/<run>/reports/` and are summarised
  into `summary.json` here. One worked example is checked in under
  `runs/demo/report.json`… which is gitignored, so reproduce it with
  `python -m verifier.cli demo`.
