# 04 · Glossary

Terms that appear in the code, the results, and the report.

## Blockchain and data

**Block / block height** — Ethereum groups transactions into blocks, each with a
number and a hash. Numbers only increase, so "block 18,259,265" is both an
identifier and a point in time.

**PIT (point-in-time)** — the rule that a decision may only use data that
existed at or before its cutoff block. Enforced here by requiring every RPC
read to name a concrete height `<= cutoff`; tags like `latest` are rejected.

**Envelope (`DataEnvelope`)** — one RPC answer stamped with the block number,
block hash, timestamp, method and params. The atomic unit of Track B's data.

**Dataset manifest (`DatasetManifest`)** — the index over a dataset: the file
list, each file's digest, the cutoff block and its hash, and `dataset_root`.

**`dataset_root`** — a single hash over the manifest's file list. It is what
gets committed on-chain, so any later change to the data changes the root.

**Bundle** — the off-chain folder a verifier reads: `manifest.json`, the
envelope files, and `artifacts/{plan,signal,metrics_table}.json`.

**WETH / WBTC** — the wrapped versions of ETH and BTC that Uniswap pools trade.
Our datasets cover the WETH/USDC and WBTC/USDC pools.

## The agent

**Template** — one of seven fixed strategies (features, transforms, conditions,
theta range). The model chooses among them; it cannot edit them.

**`PlanChoice`** — what the model emits: `{template_id, direction, theta}`.
Everything else about the plan is fixed by the template.

**theta (θ)** — the single threshold the model fills in, inside the template's
allowed range.

**`SignalPlan`** — the typed strategy: features, transforms, conditions, action,
bound to a cutoff block. The canonical artifact; `plan_hash` covers it (minus
`plan_id` and `reasoning_text`).

**`ExecutionResult`** — the executor's decision: status, direction (BUY/SELL/
HOLD), confidence, evidence.

**`SignalRecord`** — the committed record; carries `signal_id`, the dataset
identity, the entry block and the executor version.

**`signal_id`** — keccak256 over `(plan_hash, dataset_root, keccak(asset),
direction, entry_block)`. The on-chain primary key.

**Deterministic executor** — a pure function `execute(plan, table, version)`;
same inputs always give the same bytes. This is what makes replay possible.

**HOLD** — the executor's abstention when conditions are not met (or data is
incomplete). Not a trade.

## Verification

**L0–L3** — the four verification levels: timing, data integrity, pipeline
replay, signal consistency.

**`V_commit`** — share of signals that have an on-chain commitment.

**`V_partial`** — share passing L0 and L1 (of committed signals).

**`V_complete`** — share passing L0–L3 (of committed signals).

**Failure codes** — ten classes such as `HASH_MISMATCH`, `NOT_FINALIZED`,
`PROVIDER_DIVERGENCE`, `PIPELINE_REPLAY_FAILED`, each tied to a level.

**`same_capture`** — a report flag saying both verifier providers read the same
recording, so L1 is a code-path check, not independent evidence.

## The experiment

**IS / OOS** — in-sample (2023 Q4, inside the model's training era) and
out-of-sample (2025 Q4, after it).

**Config A / B / C / L** — the four arms of the matrix: free text; typed plan;
typed plan + anchor; deliberate leak. See `01_project_background.md` §5.

**Rule baseline** — a frozen two-condition rule whose parameters were selected
on IS from 48 candidates and then left alone. The control the LLM is compared
against.

**Trial / `trialIndex`** — one strategy attempt. The on-chain counter makes the
number of trials auditable, which is what deflation (DSR) needs.

**DSR** — deflated Sharpe ratio: a performance statistic that penalises the
number of trials. It needs the trial count to be honest.

**Hit rate** — share of traded signals whose direction matched the realised
return. HOLDs are excluded, not counted as misses.

## Engineering

**Bundle digest conventions** — Track B commits the envelope's canonical hash
(excludes `provider` and `fetched_at`); the demo commits the file's bytes. Both
are accepted.

**Guided decoding** — the server constrains generation to a JSON schema. Used
for `PlanChoice`; not used for config A (free text by definition).

**Preflight** — the CPU check run before any GPU job (schemas, grammars,
request shape, dry runs, model weights, GPU budget).
