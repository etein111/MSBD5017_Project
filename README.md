# Verifiable Point-in-Time Discipline for an LLM Trading Agent

A blockchain-native AI research agent for on-chain crypto quantitative analysis. It turns a large
language model into a trading-signal source whose every output can be **independently verified**:
proven to have used only data available at or before its declared cutoff block, committed on-chain
before the outcome, and replayed bit-for-bit by any third party.

Three-week course project (2026-11-09 → 2026-11-29), MSBD5017 Topic 2.

---

## What it does

**The problem.** LLM "research agents" read market data and recommend trades, but nothing proves
*when* the data became available. A model whose weights remember the future — or a pipeline that
silently reads `latest` — produces backtests that look great and fail live. No one can audit *when*
an agent knew what it knew, so the signal cannot be trusted.

**The answer.** Five locks, in order:

```mermaid
flowchart LR
    subgraph data["① data · point-in-time"]
        RPC["archive RPC"] --> ENV["DataEnvelope<br/>block + hash"]
        ENV --> ROOT["manifest<br/>dataset_root"]
    end
    subgraph agent["② agent · deterministic"]
        ROOT --> TBL["MetricsTable"]
        TBL --> LLM["LLM planner<br/>template + direction + θ"]
        LLM --> PLAN["typed SignalPlan"]
        PLAN --> EXEC["pure executor"]
    end
    subgraph verify["③ verification · on-chain"]
        EXEC --> SIG["signal + hashes"]
        SIG --> LED["SignalLedger<br/>(Sepolia)"]
        LED --> VER["L0–L3 verifier"]
    end
    VER -.->|"re-fetch on a 2nd RPC"| ENV
```

1. **Point-in-time data** — every read is pinned to a block and its hash; reads past the cutoff are
   refused and journaled.
2. **A typed plan, not prose** — the model only picks one of seven strategy templates, a direction
   and a threshold; it never computes a number, so it cannot invent metrics.
3. **A deterministic executor** — a pure Python function turns the plan into a signal, so the same
   input always gives byte-identical output.
4. **An on-chain commitment** — the signal's hashes go on `SignalLedger` (Sepolia) *before* the
   outcome is known.
5. **A four-level verifier** — any third party with the public bundle and two independent RPCs
   re-checks the timeline (L0), the data (L1), the replay (L2) and the record (L3).

The core research question this answers:

> Given on-chain commitment records, a publicly retrievable dataset manifest and public chain
> history, can a third party independently verify that an AI agent produced a signal using only
> information available at or before its cutoff block — and what does enforcing that verifiability
> cost in signal quality and system resources?

---

## Why it matters (the contributions)

1. **Verifiable PIT provenance.** Each data read is a `DataEnvelope` naming the exact block and
   block hash it was read at — a third party can re-fetch at that height on a different provider and
   compare. Stronger than committing "a dataset hash": the block height is an independent time
   coordinate.
2. **A deterministic execution layer.** The LLM emits only a typed `SignalPlan`; a versioned pure
   executor produces the signal, so `signal_id` can be recomputed bit-exactly. This closes the
   "LLM output is not reproducible" hole.
3. **A layered verification boundary.** Four levels, each with an explicit "proves / does not
   prove" table (`docs/trust_model.md`), so the report says *how deep the evidence goes* rather than
   a single "verified" stamp.
4. **A leak positive-control.** Configuration L deliberately injects post-cutoff data and is fully
   committed; the verifier must catch it (measured 100% detection, 0% false positive). We test the
   verifier instead of only reporting "our system passed".
5. **A cost decomposition.** PIT enforcement, the output contract and anchoring are measured
   separately (configs A / B / C / L), so the project quantifies *what verifiability costs*, not just
   that it is possible.

---

## What it runs on

| layer | choice |
|---|---|
| Data chain | Ethereum mainnet (archive RPC, WETH & WBTC on Uniswap V3) |
| Commitment chain | Sepolia testnet (`SignalLedger.sol`) |
| Model | Qwen2.5-7B-Instruct via vLLM, guided JSON, temperature 0 |
| Language | Python 3.11 (schemas, agent, verifier, eval) + Solidity 0.8.26 (contract) |

---

## Repository layout

| directory | what it is | owner |
|---|---|---|
| `schemas/` | The four frozen schemas + canonicalisation (JCS, SHA-256, packed `signal_id`). Every hash in the system goes through here. | agent |
| `agent/` | PIT-guarded tool layer, metrics, planner (7 templates, guided JSON), deterministic executor, profiles A/B/C/L, orchestrator, CLI. | agent |
| `data/` | Block-pinned fetcher, content-addressed store, manifest builder, PIT validator, quality checks, publishing. | data |
| `contracts/` | `SignalLedger.sol`, its Foundry tests, the Sepolia deploy script. | verification |
| `verifier/` | Four-level verifier (L0–L3), event indexer, failure taxonomy, reproduction harness, CLI. | verification |
| `eval/` | Verifiability funnel, IS/OOS leakage signature, cost, leakage injection, effect size, regime stratification. | verification |
| `docs/` | Trust model, reproduction, deployment record, handoffs, implementation logs. Indexed in `docs/README.md`. | all |
| `report/` | The English report, R1–R5. | all |

The **agent → data → verification** split is the project's natural module boundary: the agent
produces the signal, the data layer provides its point-in-time inputs, and the verifier checks the
result.

---

## Results at a glance

| result | value |
|---|---|
| Full-window replay (per config) | 104 signals (IS 2023 Q4 + OOS 2025 Q4) |
| Config C reuses B | 104 / 104 identical `signal_id`s |
| `V_complete` (fully verified) | **1.000** for the anchored config |
| LLM directional hit rate | IS 57.6% · OOS 46.2% (weakness concentrated in the volatile regime) |
| Rule baseline | IS 73.3% · OOS 66.7% |
| Live run (I3) | 34 Sepolia commitments, all `complete`, 6/13 directional hits |
| Test suite | 520 passed |

The model does not pick one fixed rule — it chose four different templates in each window, which
is direct evidence that it adapts to the market rather than replaying a preset strategy:

```mermaid
pie showData
    title LLM template choices, in-sample (52 signals)
    "carry_regime" : 19
    "mean_reversion" : 13
    "trend_follow" : 12
    "volume_spike" : 8
```

All returns are paper, gross of fees; effect sizes with bootstrap intervals, no significance
claims. The full numbers and their caveats are in `report/R4_results.md` and `docs/impl_log.md` §5.10.

---

## Quick start (Python 3.11)

```bash
python -m pip install -e ".[dev]"
python -m pytest -q                                  # full suite
python -m verifier.cli demo --out runs/demo          # end-to-end verifier demo (synthetic)
```

The demo is **synthetic** and says so — it exercises the verifier, it is not a result.

```bash
cd contracts && forge install foundry-rs/forge-std --no-commit && forge test -vv
```

Foundry is only needed for the Solidity tests; the Python suite does not depend on it.

## Where to read next

| I want… | read |
|---|---|
| the plan and its rationale | [`plan.md`](plan.md) |
| what each verification level proves and does not | [`docs/trust_model.md`](docs/trust_model.md) |
| the index of every document in `docs/` | [`docs/README.md`](docs/README.md) |
| to reproduce a signal as a third party | [`docs/reproduction.md`](docs/reproduction.md) |
| the Sepolia deployment record | [`docs/sepolia_deployment.md`](docs/sepolia_deployment.md) |
| the completion ledger (who did what, with evidence) | [`docs/remaining_todo.md`](docs/remaining_todo.md) |
| the contract's operator manual | [`contracts/README.md`](contracts/README.md) |

## Scope limits, stated once

Paper trading only. No real funds, no on-chain execution, no profitability claim, no
zkML/TEE/DAO/tokenisation. Two assets (WETH/WBTC), one horizon (7,200 blocks ≈ 24 h), in-sample
2023 Q4 and out-of-sample 2025 Q4 plus a nine-day live window (2026-11-18 to 11-26, 34 Sepolia
commitments). What the verifier does **not** prove — that the data was used, that the reasoning is
sound, that the model's weights contain no memory of the future — is stated in `docs/trust_model.md`.
