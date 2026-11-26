# MSBD5017 · Verifiable Point-in-Time Discipline for an LLM Trading Agent

Three-week course project (2026-11-09 → 2026-11-29). The research question:

> Given on-chain commitment records, a publicly retrievable dataset manifest and
> public chain history, can a third party independently verify that an AI research
> agent produced a signal using only information available at or before its declared
> cutoff block — and what does enforcing that verifiability cost in signal quality and
> system resources?

`plan.md` is the execution plan; `Q3_project_scope.md` is the one-page scope. This
README is the orientation: what runs, how to run it, and which document says what.

## What is in here

| directory | what it is | owner |
|---|---|---|
| `schemas/` | The four frozen schemas + canonicalisation (JCS, SHA-256, packed `signal_id`). Every hash in the system goes through here. | Track A |
| `agent/` | PIT-guarded tool layer, metrics, planner (7B model, guided JSON), **deterministic executor**, profiles A/B/C/L. | Track A |
| `data/` | Block-pinned fetcher, CAS, manifest builder, PIT validator, publishing. | Track B |
| `contracts/` | `SignalLedger.sol`, its tests, the Sepolia deploy script. | Track C |
| `verifier/` | Four-level verifier (L0–L3), event indexer, failure taxonomy, reproduction harness, CLI. | Track C |
| `eval/` | Verifiability funnel, IS/OOS leakage signature, cost, leakage injection, run-record format. | Track C |
| `docs/` | Trust model, reproduction instructions, deployment record, per-track implementation logs. | all |
| `report/` | English report sections, drafted in parallel with the experiments. | all |

## Quick start (Python 3.11)

```bash
python -m pip install -e ".[dev]"
python -m pytest -q                                  # full suite
python -m verifier.cli demo --out runs/demo          # end-to-end verifier demo
```

The demo is **synthetic** and says so; it exercises the verifier, it is not a result.

```bash
cd contracts && forge install foundry-rs/forge-std --no-commit && forge test -vv
```

Foundry is only needed for the Solidity tests; the Python suite does not depend on it.

## The one-paragraph version of the design

A tool layer is the only path from the agent to the chain, and it refuses any read
past the declared cutoff — every call, allowed or rejected, is journaled. Each answer
becomes a `DataEnvelope` naming the exact block and block hash it was read at; a
manifest hashes the envelopes into a `dataset_root`. The model may only emit a typed
`SignalPlan`; a pure Python executor turns the plan into a signal, so replay is
bit-exact. `SignalLedger` on Sepolia timestamps the four hashes and the block
references, and a third party with the bundle and two independent RPCs can check four
things: the timeline (L0), the data (L1), the replay (L2), and the record (L3).

What that does **not** prove — that the data was used, that the reasoning is sound,
that the model's weights contain no memory of the future — is written down in
[`docs/trust_model.md`](docs/trust_model.md), which is the most important document in
the repository.

## Where to read next

| I want… | read |
|---|---|
| the plan and its rationale | [`plan.md`](plan.md) |
| what each verification level proves and does not | [`docs/trust_model.md`](docs/trust_model.md) |
| to reproduce a signal as a third party | [`docs/reproduction.md`](docs/reproduction.md) |
| the Sepolia deployment record | [`docs/sepolia_deployment.md`](docs/sepolia_deployment.md) |
| Track C's implementation log and open items | [`docs/track_c_handover.md`](docs/track_c_handover.md) |
| Track A's implementation log | [`docs/impl_log.md`](docs/impl_log.md) |
| the contract's operator manual | [`contracts/README.md`](contracts/README.md) |
| what lives in `eval/results/` | [`eval/results/README.md`](eval/results/README.md) |

## Scope limits, stated once

Paper trading only. No real funds, no on-chain execution, no profitability claim, no
zkML/TEE/DAO/tokenisation. Two assets (ETH/WBTC), one horizon (7,200 blocks ≈ 24 h),
in-sample 2023 Q4 and out-of-sample 2025 Q4 plus a nine-day live window (2026-11-18 to 11-26, 34 Sepolia commitments). Results are
effect sizes with bootstrap intervals; no significance claims are made.
