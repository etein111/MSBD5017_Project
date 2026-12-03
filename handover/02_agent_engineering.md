# 02 · the agent engineering

Everything in this file is the agent (agent + deterministic pipeline + orchestration).
Track B owns data acquisition and datasets; Track C owns the contract and the
verifier. the agent *consumes* both.

## 1. Interfaces (frozen; change only with a schema version bump)

| Type | Where | Role |
|---|---|---|
| `DataEnvelope` | `schemas/envelope.py` | one RPC answer at one pinned block (B's output) |
| `DatasetManifest` | `schemas/manifest.py` | the index over a dataset; carries `dataset_root` (B) |
| `PlanChoice` | `agent/planner/choice.py` | what the model may emit: template, direction, theta |
| `SignalPlan` | `schemas/plan.py` | the typed strategy (the canonical artifact) |
| `ExecutionResult` | `agent/executor/result.py` | the decision: status, direction, confidence, evidence |
| `SignalRecord` | `schemas/signal.py` | the committed record; carries `signal_id` |
| `ChainCommit` | `verifier/ledger.py` | the eleven `commitSignal` arguments (C) |

Two hashes matter:

- `plan_hash` = SHA-256 over JCS of the plan, excluding `plan_id` and
  `reasoning_text`.
- `signal_id` = keccak256 over `abi.encodePacked(planHash, datasetRoot,
  keccak256(asset), direction, entryBlock)`.

## 2. The pipeline, in code

`agent/orchestrator.py` is the composition layer and the best place to start.

```
SignalRequest  ──▶ produce_signal(source)
                     │  source.plan(table)  → SignalPlan      (rule or LLM)
                     │  execute(plan, table, EXECUTOR_VERSION) → ExecutionResult
                     │  build_signal_record(...)                → SignalRecord
                     │  build_chain_commit(record, manifest)    → ChainCommit
                     ▼
                  SignalRun ──▶ write_run_directory(...)
                                   <out>/<config>/<run_id>.json       run record
                                   <out>/commits/<config>/<run_id>.json
                                   <out>/bundles/<config>/<run_id>/   the bundle
```

Two structural rules:

- `produce_signal` reads only the PIT and output knobs, never the anchoring
  knob. That is what makes **config C's artifacts identical to B's**.
- `write_bundle` requires the metrics table in `manifest.files[]` and checks
  every file against its digest. It accepts both digest conventions in the
  repo (Track B commits the envelope's canonical hash; the demo commits file
  bytes).

## 3. Plan sources (the "rule → LLM" seam)

| Source | Code | What it does |
|---|---|---|
| `RuleSource` | `agent/orchestrator.py` | a frozen two-condition rule selected on IS (48 candidates) |
| `LLMSource` | `agent/orchestrator.py` | a typed profile (B/C/L) from `agent/profiles` |
| `ReuseSource` | `scripts/pipeline/i1_replay_all.py` | config C: returns B's plan **and record** unchanged |

All three return a `PlannedSignal`; nothing downstream knows which ran.

## 4. The agent's decision surface

The model chooses exactly three things:

```json
{ "template_id": "...", "direction": "BUY|SELL", "theta": "<decimal string>" }
```

Seven templates, each with fixed features, transforms, conditions and a theta
range (`agent/planner/templates.py`):

| template | BUY trigger | θ range |
|---|---|---|
| `flow_pressure` | net-flow z-score > θ | 0.5–3.0 |
| `volume_spike` | volume z-score > θ | 0.5–3.0 |
| `trend_follow` | 12h momentum > θ | 0.2%–5% |
| `mean_reversion` | 24h momentum < −θ | 0.2%–5% |
| `liquidity_shock` | liquidity drop > θ **and** volume z > 1 | 5%–50% |
| `carry_regime` | borrow rate < θ **and** momentum > 0 | 1%–15% |
| `confirmed_breakout` | 24h momentum > θ **and** volume z > 1 | 0.5%–10% |

`build_plan` materialises a template into a `SignalPlan`; SELL mirrors the
comparators and negates the right-hand side. `parse_theta` rejects values
outside the template's range. The executor — never the model — decides whether
the plan triggers.

## 5. Scripts

| Script | Purpose | Needs |
|---|---|---|
| `scripts/pipeline/i1_demo.py` | synthetic A/B/C demo + real verifier | CPU only |
| `scripts/pipeline/i1_gpu_demo.py` | one real run, every step traced | GPU + vLLM + a dataset |
| `scripts/pipeline/i1_replay_all.py` | every cutoff × asset in one process; `--reuse-b` for C | CPU (rule) or GPU (LLM) |
| `scripts/pipeline/i1_replay_a.py` | config A (free text) over a window | GPU + vLLM |
| `scripts/pipeline/i1_replay_from_dataset.py` | cut a B9 replay point from a published B3 dataset; computes the forward return | CPU |
| `scripts/pipeline/i1_fetch_real.py` | fallback: fetch a recent window from a public archive RPC | CPU + network |
| `scripts/pipeline/agent_tune.py` | agent loop: model proposes parameters, evaluated over IS | GPU + vLLM |
| `scripts/preflight.py` | CPU checks before any GPU spend | CPU |
| `agent/cli.py` | `plan-to-code`, `execute` | CPU |

Slurm jobs: `scripts/slurm/i1_gpu.slurm` (single traced run), `scripts/slurm/i1_llm_replay.slurm`
(full-window LLM replay), `scripts/slurm/i1_a_tune.slurm` (A + tuning), `scripts/slurm/i1_tune.slurm`
(tuning only). All assume the SuperPOD layout described in §7.

### Typical commands

```bash
# 1) Build a replay point from a published dataset (CPU)
python scripts/pipeline/i1_replay_from_dataset.py \
  --dataset runs/b1/is-dataset-v1 --window is --asset WETH --index 0 --out runs/one

# 2) Full-window rule replay (CPU), then anchor C from B
python scripts/pipeline/i1_replay_all.py --dataset runs/b1/is-dataset-v1 --window is \
  --config B --source rule --out runs/replay
python scripts/pipeline/i1_replay_all.py --reuse-b runs/replay --window is --out runs/replay

# 3) Evaluate
python -m eval.replay --runs runs/replay --out runs/replay/eval

# 4) Full-window LLM replay (GPU; see the slurm job for the vLLM setup)
sbatch scripts/slurm/i1_llm_replay.slurm

# 5) Render a plan as readable code / execute it
python -m agent.cli plan-to-code plan.json
python -m agent.cli execute plan.json metrics_table.json
```

## 6. Tests

```bash
python -m pytest                          # 512 passed, 3 skipped
python -m pytest tests/test_orchestrator.py tests/test_i1_gpu_demo.py -q
```

The tests that matter most for this track:

| File | Covers |
|---|---|
| `tests/test_executor_purity.py` | executor imports no network/clock/random; signatures frozen |
| `tests/test_executor.py` | numeric semantics, property tests, record assembly |
| `tests/test_planner.py` | templates, theta ranges, hash stability, SELL mirroring |
| `tests/test_orchestrator.py` | composition, digest conventions, run-directory layout, end-to-end verify |
| `tests/test_profiles.py` | the A/B/C/L matrix and "C reuses B" |
| `tests/test_i1_gpu_demo.py` | trace steps, recorded chain, B arm unanchored |
| `tests/test_agent_extras.py` | codegen, CLI, tuning evaluation |

## 7. Environment

- Python 3.11+; local dev venv uses 3.12.
- Dependencies: `pydantic`, `rfc8785`, `pycryptodome`, `eth-abi`, `httpx`.
- SuperPOD layout: code at `/scratch/mscbdtspod2026/cyeah/m5017/code`, model at
  `.../models/Qwen2.5-7B-Instruct`, datasets at `.../runs/b1/`.
- Two conda envs in the slurm jobs: `retool` runs vLLM, `m5017` runs the client.
- **The cluster code directory has no git repo**; it is updated by rsync.
- Run `scripts/preflight.py` before any `sbatch`; it checks schemas, grammars,
  the request shape, the dry runs, the model weights, and the slurm header.

## 8. Known sharp edges

- vLLM needs `guided_decoding_backend` set **server-side**; a request-level
  field is rejected (finding F4).
- The first model call pays for CUDA-graph capture (~8 s). Both batch scripts
  warm up before timing.
- Manifest digests have two conventions in this repo (see §2). Anything that
  hashes file bytes must handle envelope-hash digests too.
- `RecordingSubmitter` simulates the commitment. It is not a wallet; live
  submission is Track C's `LedgerSubmitter`.
