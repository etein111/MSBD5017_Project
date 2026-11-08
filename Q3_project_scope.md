# Question 3 — Project Scope (One-Page Summary)

**Course:** MSBD5017 Blockchain
**Name:** Ye Chuan (叶川) · **Student ID:** 21317834
**Date:** 25 September 2026
**Status:** Preliminary — may be revised in subsequent milestones

---

## 1. Team members

| Name | Student ID | Primary responsibility |
|------|-----------|------------------------|
| Ye Chuan (叶川) | 21317834 | Agent design: tool layer, on-chain metric mining, analysis pipeline |
| Zhang Xinjie (张歆洁) | 21360788 | Data: point-in-time snapshots, dataset manifests, provenance |
| Zhang Pei (张沛) | 21321823 | Verification: anchoring contract, third-party reproduction harness, evaluation |

*All three members confirmed. Roles are provisional and may rotate as the work is integrated.*

---

## 2. Chosen topic

**Track – Trade, Topic 2: Blockchain-Native AI Research Agent for On-Chain Crypto Quantitative Analysis.**
*(Source: MSBD5017 Course Project Tracks — Data · Trade · Token.)*

The track's stated aim is to distinguish blockchain-based trading systems from centralised quantitative platforms through **on-chain auditability and verifiable strategy credibility**. This project treats that auditability claim as the object of study rather than an assumption.

---

## 3. Core research question

> **Can a third party verify, from on-chain records alone, that an AI research agent used only information available at the time it produced a signal — and what does enforcing that verifiability cost the signals it produces?**

**The gap this addresses.** The 2026 literature has established that LLM financial agents are contaminated by look-ahead bias and memorised outcomes, and it has proposed several mitigations: Point-in-Time models, decoding-time correction, leakage-safe tool registries with trial-count deflation, and determinism harnesses (see §6). **Every one of these is an off-chain, single-operator technique.** They require the reader to *trust the researcher's assertion* that leakage was controlled. None makes the control independently checkable by a third party. This project tests whether on-chain commitment can close that gap.

**Measured quantities**

1. **Verifiability rate** — the fraction of signals that a third party, given only the on-chain record, can independently reconstruct. Our target is that the input dataset snapshot and the analysis steps are committed *before* the signal is counted, so their timing is attested by block time rather than by the operator.
2. **Leakage signature** — the in-sample versus out-of-sample performance gap, following Look-Ahead-Bench's dual-period design. If the agent is leaking future information, in-sample performance should exceed out-of-sample. We test whether enforced commitment narrows that gap.
3. **Cost of discipline** — whether the anchoring requirement degrades signal quality relative to an unconstrained agent on identical data.

---

## 4. Project boundaries

**In scope**

- **On-chain data only** — transactions, liquidity, capital flow, and protocol behaviour, from public RPC endpoints and indexers. No news, social, or other off-chain feeds. This keeps the provenance claim achievable: every input is independently retrievable.
- **Two agent configurations on identical data**, so the comparison is controlled:
  - **A (unconstrained):** produces signals with no commitment requirement.
  - **B (anchored):** must commit a dataset manifest hash, an analysis-step hash, and the signal on-chain before the signal is counted.
- **A bounded signal space** — directional calls on a fixed, small asset set over a fixed horizon. The horizon must be long enough that ground truth is observable on-chain within the course period.
- **Baseline heuristics** on the same data, so any claim is relative to a stated baseline rather than to the market.
- **A third-party reproduction harness** — verification performed from the on-chain record alone, by a team member who did not produce the signal.
- **Paper trading only.**

**Out of scope**

- **Real funds, real orders, or any on-chain execution of positions.** This topic produces *insights and strategy recommendations*; execution and tokenised fund shares belong to a different topic in the same track.
- **Any claim of profitability.** Signals are reported against the stated baselines only, never against the market.
- High-frequency or intraday horizons.
- Claims about assets not in the fixed signal set.
- Generalisation to non-crypto markets.

---

## 5. Planned deliverable

1. **Agent and tool layer** — an LLM agent with tools for mining on-chain metrics, plus its analysis pipeline.
2. **Anchoring contract and public verifier** — commits dataset manifests, analysis steps, and signals; anyone can check the record.
3. **Reproduction harness** — attempts independent re-derivation of each signal from the on-chain record, and reports the verifiability rate.
4. **Evaluation** — in-sample versus out-of-sample results for both configurations and the baselines, with the leakage signature reported explicitly and any trials-count deflation stated.
5. **A short report** (roughly 8–10 pages) on what was and was not verifiable, and what the anchoring discipline cost.

---

## 6. Preliminary references

**Core literature — the gap this project addresses** *(all verified via the arXiv API)*

- Benhenda, M. — *Look-Ahead-Bench: a Standardized Benchmark of Look-ahead Bias in Point-in-Time LLMs for Finance*, arXiv**:**2601.13770. Dual-period in-sample/out-of-sample design; reports severe alpha decay out-of-sample.
- Gençay, E. — *What survives honest evaluation? Leakage-safe, search-aware assessment of LLM-driven trading strategy discovery*, arXiv:2608.27734. Rejects every LLM-discovered strategy under leakage-safe evaluation with trial-count deflation.
- Li, W. W., Wang, M., Ma, T. — *Summoning the Oracle to Slay It: Mitigating Look-Ahead Bias in Financial Backtesting with Large Language Models*, arXiv:2605.24564. Names "parametric look-ahead bias" as living inside model weights, invisible to pipeline audits.
- Khatchadourian, R. — *Replayable Financial Agents: A Determinism-Faithfulness Assurance Harness for Tool-Using LLM Agents*, arXiv:2601.15322. Trajectory-level reproducibility for tool-using agents in regulated financial workflows.

**Data and infrastructure**

- x402 is not relevant here; the pipeline instead depends on public Ethereum RPC endpoints, block explorers, and an indexer or query service (Dune or an equivalent) for point-in-time snapshots.
- Ethereum/EVM finality and block timestamps, used as the attestation clock.

**Methodological commitments.** Given the literature above, we adopt three constraints and state them up front: (a) every input must be retrievable at a block height attested *before* the signal is produced; (b) we report in-sample and out-of-sample results separately and never pool them; (c) we state what our verification does **not** prove — it shows that the agent's *stated inputs* were committed in time, not that its reasoning is sound, and not that its signal has predictive value.
