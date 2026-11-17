# 1. Introduction

*Draft section R1 (Zhang Pei). Target: 1.5 pages of the 8–10 page report. Measured
numbers live in R4 and `eval/results/`; this section states scope, not results.*

---

Large language models are now used as research analysts: they read data, form a view,
and recommend a position. In finance, the credibility of such a recommendation depends
on something the model cannot supply — evidence about *when* the information it used
became available. A model that recommends buying an asset because it "remembers" the
asset rising three months later produces a backtest that cannot be reproduced in live
trading, and no amount of prompt engineering fixes an evaluation that was contaminated
before the first token was generated.

That contamination has two distinct sources, and the 2025–2026 literature has treated
them separately. The first is the **pipeline**: a snapshot taken after the fact, a
dataframe silently re-indexed to the latest release, a tool that answers `latest`
instead of the pinned height. Look-Ahead-Bench [1] standardises a dual-period
in-sample/out-of-sample design to expose it; FinCAD [3] names the second source,
**parametric look-ahead**, which lives inside the model's weights and is invisible to
any audit of the code or the data. Against both, the literature offers mitigations:
point-in-time models, decoding-time correction, leakage-safe tool registries with
trial-count deflation [2], and determinism harnesses for tool-using agents [4].

Every one of those mitigations is an **off-chain, single-operator technique**. Applying
it correctly is a claim the researcher makes about their own work. A reader who wants
to check that claim has nothing to check: the data snapshot, the prompts, the excluded
trials and the analysis steps all live on the researcher's machine, and the researcher
is the only witness that the control was applied before the signal was produced. This
is the gap we address. It is not a gap in *method* — the methods are sound — but in
*attestation*. The question is whether the discipline can be made checkable by someone
who does not trust the operator.

Blockchains are the obvious candidate for that attestation, and also the obvious trap.
A hash written to a public chain proves that some bytes existed before a block. It does
not prove that those bytes were the data the agent read, that the agent's reasoning was
sound, or that the model's weights contain no memory of the outcome. Projects that
present "the dataset hash is on-chain" as auditability conflate a timestamp with a
proof. We therefore treat the boundary itself as the object of study: build the
strongest construction that is honest at this scale, measure how far it reaches, and
say precisely where it stops.

## 1.1 Research question

> Given on-chain commitment records, a publicly retrievable dataset manifest and
> public chain history, can a third party independently verify that an AI research
> agent produced a signal using only information available at or before its declared
> cutoff block — and what does enforcing that verifiability cost in signal quality and
> system resources?

## 1.2 Approach in one paragraph

A tool layer is the only path from the agent to the chain, and it rejects any read
beyond the declared cutoff, journaling every attempt. Each answer becomes a
content-addressed `DataEnvelope` naming the exact block and block hash it was read at;
a manifest hashes the envelopes into a `dataset_root`. A 7B open-weight model, guided
by a JSON grammar, may only emit a typed `SignalPlan`; a pure Python executor turns the
plan into a signal, so the decision is reproducible byte-for-byte and the model's
non-determinism is confined to the choice of plan. A Solidity contract on Sepolia
timestamps the four hashes and the block references before the outcome becomes
observable. A third party then runs four checks — timeline, data, replay, record — and
the fraction of signals surviving each level is the measurement.

## 1.3 Contributions

1. **A verifiable construction for point-in-time provenance.** Provenance is recorded
   per RPC answer, not per dataset: `(chain_id, block_number, block_hash, query, response_hash)`.
   A block height gives an independent time coordinate, so a third party can re-fetch
   at that height on their own node and compare. This is strictly stronger than
   committing a single dataset hash, which attests nothing about *when* the data was
   obtainable.
2. **A deterministic execution layer that makes replay meaningful.** The model is
   restricted to a typed plan; the executor is a versioned pure function. `signalHash`
   can therefore be recomputed bit-exactly, which removes the usual hole in
   "reproducible LLM agent" claims — that the model itself is not reproducible.
3. **A four-level verification ladder with a stated boundary.** L0 temporal, L1 data
   integrity, L2 pipeline replay, L3 signal consistency, each with an explicit
   "proves / does not prove" row (`docs/trust_model.md`). We report what on-chain
   commitment cannot substitute for: the data being used, the reasoning being sound,
   and the weights being free of memory.
4. **A leakage positive control rather than a self-report.** We build a run that is
   knowingly dirty — an envelope read after the declared cutoff, fully committed — and
   measure the verifier's detection rate against it. A verifier that has only ever been
   shown clean inputs has not been tested.
5. **A cost decomposition.** Point-in-time enforcement, the output contract and
   on-chain anchoring are measured separately where the design allows: B vs C
   (anchoring alone, since C reuses B's artifacts) and B vs L (leakage alone). The
   A-vs-B comparison that would isolate PIT enforcement from the output contract is
   **not measured**: A needs one live model call per signal, and the GPU budget
   covered a single end-to-end LLM signal. We therefore do not claim a
   decomposition; we report the clean B-vs-C contrast and name A as untested. The
   on-chain trial counter makes the `N` used for deflation auditable for committed
   trials, where a self-reported `N` cannot be.

## 1.4 What this report will and will not show

It will show whether third-party verification of point-in-time inputs is achievable at
course scale, and what the discipline costs in signal quality, gas and latency. It will
**not** claim profitability, will not claim the agent's reasoning is sound, and — with
roughly 100 signals for the anchored configurations — will not make significance claims.
Two scope limits are stated once here and repeated wherever they matter: the 104-signal
replay exercises the pipeline with a deterministic **rule plan**, not with 104 model
calls (the LLM produced one complete signal end to end), and config A was not run at
scale, so the A-vs-B decomposition is untested. Results are reported as effect sizes with
day-clustered bootstrap intervals, and the in-sample minus out-of-sample gap is presented
as a descriptive (in this replay, rule-selection) signature, never as causal evidence;
the causal evidence is the injected-leak experiment.

## 1.5 Section status

| part | status |
|---|---|
| motivation, gap, research question | final |
| contributions | final; the measured numbers (104 rule-plan signals, `V_complete = 1.000`, E4 detection 1.000 / false-positive 0.000) are in R4 |
| trusted-boundary framing | final; consistent with `docs/trust_model.md` |
| scope statement (§1.4) | final; the two limits — rule plans at scale and config A not run — are repeated in R4 §5.1–§5.3 and §5.6 |

---

### References cited in this section

[1] Benhenda, M. *Look-Ahead-Bench: a Standardized Benchmark of Look-ahead Bias in
Point-in-Time LLMs for Finance.* arXiv:2601.13770 (preprint, 2026-01).
[2] Gençay, E. *What survives honest evaluation? Leakage-safe, search-aware assessment
of LLM-driven trading strategy discovery.* arXiv:2608.27734 (preprint, 2026-08).
[3] Li, W. W., Wang, M., Ma, T. *Summoning the Oracle to Slay It: Mitigating Look-Ahead
Bias in Financial Backtesting with Large Language Models.* arXiv:2605.24564
(EMNLP 2026 Main; cite v2).
[4] Khatchadourian, R. *Replayable Financial Agents: A Determinism-Faithfulness
Assurance Harness for Tool-Using LLM Agents.* arXiv:2601.15322 (ICLR 2026 workshop;
**cite v4 only** — v2's correlation coefficients were withdrawn by the authors).
