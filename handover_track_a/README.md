# Handover — Track A (Agent & Deterministic Pipeline)

**Project:** MSBD5017 Topic 2 — *Blockchain-Native AI Research Agent for On-Chain Crypto Quantitative Analysis*
**Owner of this material:** Ye Chuan (Track A)
**Date:** 2026-11-26
**Audience:** a colleague who has not worked on this project before.

---

## Read in this order

| # | File | What you get | Time |
|---|---|---|---|
| 1 | [`01_project_background.md`](01_project_background.md) | The problem, the idea, the experiment design | 10 min |
| 2 | [`02_track_a_engineering.md`](02_track_a_engineering.md) | What Track A built, code map, how to run it | 15 min |
| 3 | [`03_results.md`](03_results.md) | Every measured number, and what it does not prove | 10 min |
| 4 | [`04_glossary.md`](04_glossary.md) | Terms used everywhere (PIT, envelope, L0–L3, config A/B/C/L) | 5 min |
| 5 | [`05_presentation/`](05_presentation/) | The 2-minute agent deck, script, Q&A, plain-words explainer | as needed |
| 6 | [`06_artifacts/`](06_artifacts/) | Raw result tables and one fully traced example run | reference |

If you only have five minutes: read this README and `03_results.md`.

---

## What the project is, in three sentences

An AI agent reads on-chain market data and recommends a trade signal. The
project makes that signal **verifiable**: the data is pinned to a specific
block, the signal is computed by a deterministic program, and its hashes are
committed on-chain *before* the outcome is known. A third party can then replay
the pipeline from public data and check that the signal could only have used
information available at or before its declared cutoff.

The research claim is **not** "the agent makes money". It is: *can a signal be
verified, what exactly does that prove, and what does the discipline cost?*

---

## The division of labour

| Track | Who | Builds | Key artifact |
|---|---|---|---|
| **A** (this handover) | Ye Chuan | Agent, metrics, deterministic executor, orchestration | `SignalPlan`, `ExecutionResult`, `SignalRecord` |
| B | Zhang Xinjie | Block-pinned data, content-addressed datasets, publication | `DataEnvelope`, `DatasetManifest` |
| C | Zhang Pei | Smart contract, four-level verifier, evaluation | `SignalLedger.sol`, `verifier/` |

Tracks meet at two frozen schemas: A↔B through `DataEnvelope`, A↔C through
`SignalRecord` / `ChainCommit`.

---

## Track A status at a glance

| Item | Status |
|---|---|
| A0 model service (vLLM + guided JSON) | ✅ 20/20 schema pass; unguided 0/20 |
| A1 point-in-time tool layer | ✅ out-of-range queries rejected 100% |
| A2 metrics (9 definitions, fixed-point) | ✅ hand-computed checks |
| A3 `MetricsTable` (deterministic) | ✅ stable hash |
| A4 planner (7 templates, guided choice) | ✅ 20/20 accepted |
| A5 deterministic executor | ✅ pure, bit-exact |
| A6 config matrix A/B/C/L + prompt ablation | ✅ `regime-v2` promoted |
| I1 end-to-end orchestration | ✅ one command, real data + real model |
| Full-window replay (A/B/C, 104 each) | ✅ measured |
| Agent extensions (codegen, CLI, tuning) | ✅ shipped |

**Tests:** 512 passed, 3 skipped (`python -m pytest`).

---

## Three commands to see it work

**1. Offline demo — no GPU, no keys, no network (~15 s).**

```bash
.venv/bin/python scripts/i1_demo.py --out runs/demo
```

Writes configs A, B and C on a synthetic dataset and prints the verifier's
verdict for C (expected `complete`). Then:

```bash
.venv/bin/python -m eval.replay --runs runs/demo --out runs/demo/eval --synthetic
```

**2. One traced real run** (needs the published dataset, a GPU, and a vLLM
server — see `02_track_a_engineering.md` §5):

```bash
.venv/bin/python scripts/i1_gpu_demo.py --dataset <dataset dir> --out runs/traced \
    --config C --source llm --model-url http://127.0.0.1:8100/v1
```

Leaves 17 JSON files under `runs/traced/<run_id>/steps/` — dataset, prompt,
raw model answer, plan, executor result, signal, commit arguments, verifier
checks. One such set is copied into `06_artifacts/example_run/`.

**3. Tests.**

```bash
.venv/bin/python -m pytest
```

---

## Where things live

```
agent/
  tools/        point-in-time tool layer (the only path to the chain)
  metrics/      9 metric definitions + deterministic MetricsTable
  planner/      7 templates, PlanChoice, prompt, build_plan, codegen
  executor/     pure execute(plan, table, version)
  profiles/     configuration matrix A/B/C/L
  orchestrator.py  compose: plan → execute → record → chain commit → run dir
  cli.py        plan-to-code / execute for reviewers and bots
agent/llm/      vLLM client
scripts/        demos, replay runners, slurm jobs, preflight
docs/impl_log.md  the full engineering log (detailed, in Chinese)
```

The detailed implementation log is `docs/impl_log.md` — §5.9 and §5.10 cover I1
and the results in this folder.

---

## What is done, and what is not

**Done and measured**

- The pipeline runs end-to-end on real Ethereum data with a real model.
- 104 signals per configuration over two windows (IS 2023 Q4 / OOS 2025 Q4),
  each fully verifiable when committed (config C: `V_complete = 1.000`).
- Config C reuses config B's artifacts on 104/104 signals, so anchoring changes
  no signal (H2 supported).
- Prompt ablation shows the model's choice does respond to the regime once the
  prompt asks it to.

**Measured, and negative — report them as they are**

- PIT enforcement did **not** narrow the IS–OOS gap (H3 unsupported).
- The LLM's hit rate is **below** the frozen rule baseline (57.6% vs 73.3% IS).
- Tuning candidates fire only 3–11 times, so the tuning numbers are noise.

**Not done**

- Live Sepolia commitments and daily signals (I3) — Zhang Pei / Zhang Xinjie.
- Verification against two live RPC endpoints (C7); current runs verify against
  a recorded chain (`same_capture = true`).
- Any profitability claim. None is made.

---

## If you are picking this up

1. Read `01` and `02`, then run the offline demo.
2. Open `06_artifacts/example_run/` and read `04_table.json` → `07_model_response.json`
   → `08_plan.json` → `15_verification.json`. That is the whole system on one signal.
3. For a change, the safest entry points are `agent/orchestrator.py`
   (composition) and `scripts/i1_replay_all.py` (batch). Both are covered by
   `tests/test_orchestrator.py` and `tests/test_i1_gpu_demo.py`.
4. Keep `docs/impl_log.md` updated; it is the project's memory.
