# Interim Report — Q&A Preparation (English)

Answer bank for the 3-minute presentation. Grouped by theme; each answer is 2–4 sentences and honest about what the project does and does not establish. Speak the **bold** line first, then elaborate only if prompted.

---

## 1. Problem & motivation

**Q: Why is this a real problem? Aren't backtests always "could have seen it"?**
We target one specific failure: a model whose weights may encode the future, or a pipeline that silently reads *latest* data, produces a backtest that cannot be reproduced live. What's new is that we make "when did the agent know this" a **provable, block-pinned fact** instead of an assumption.

**Q: Isn't this solvable with a database timestamp or a log?**
A timestamp is self-reported and can be backdated; a log is whatever the operator wrote. We bind the claim to the blockchain's clock and to data any third party can re-fetch at a pinned height — that's what an internal log cannot give you.

**Q: Who is hurt by look-ahead contamination?**
Anyone who trusts an AI signal. In our framing, the "customer" is a third party who must decide whether to believe a research agent's recommendation — and today they cannot tell *when* the information behind it became available.

**Q: What's the one-line problem?**
AI research agents produce trading signals, but no one can prove the data they used was available *before* the signal — so the results can't be trusted or reproduced.

---

## 2. Core idea & architecture

**Q: Walk me through one signal, end to end.**
(1) A dataset is fetched and pinned to a cutoff block, each query stamped with block hash + height. (2) The model picks one of seven strategy templates and a threshold — a typed plan. (3) A deterministic executor turns that plan into a signal. (4) The signal's hashes are committed on-chain before the outcome. (5) An independent verifier replays all four levels from public data.

**Q: What exactly goes on-chain?**
Only hashes — dataset root, plan hash, signal hash, code hash, and the block references. The bulky artifacts (plan JSON, data, metrics table) stay off-chain and are content-addressed; the chain proves they existed before a block.

**Q: Why force the model into a typed plan / DSL instead of free text?**
Two reasons. It makes the executor's output deterministic, so a third party can replay it bit-for-bit; and it stops the model from inventing metrics, operators, or windows that don't exist. Free text can't be replayed or verified.

**Q: Why a deterministic executor, not just "run the model's code"?**
Verification needs *replay*: same plan + same data must give the same signal forever. A deterministic pure function guarantees that; a normal Python service with clocks, network, or randomness does not.

**Q: What are L0–L3?**
L0 temporal ordering (cutoff < entry < horizon; commit before horizon); L1 data integrity (re-fetch every envelope on a *second* provider and match hashes); L2 pipeline replay (re-run the executor and match the plan hash); L3 signal consistency (the committed signal matches the replay).

---

## 3. Verification — the hard part

**Q: What does "verifiable" actually prove?**
It proves the signal was produced from data available *at or before* the declared cutoff, by a specific deterministic program, and committed before the outcome. That's it. It does **not** prove the reasoning was good, the strategy is profitable, or the model's weights don't memorize the future.

**Q: What does it NOT prove? (Be ready for this.)**
It does not prove profitability, sound reasoning, or absence of memorized future knowledge. We state these explicitly rather than letting the word "verified" overreach.

**Q: How do you know the verifier itself isn't just wrong?**
We inject deliberate faults — a positive control (config L) that leaks post-cutoff data — and measure the verifier's detection rate. We also separate infrastructure failures (provider divergence) from tampering, so we don't cry "fraud" on a flaky RPC.

**Q: What happens when the two providers disagree?**
The verifier asks the first provider. If it matches the committed data, we report `PROVIDER_DIVERGENCE` — an infrastructure problem, not tampering. Only if *both* disagree with the committed data do we flag `HASH_MISMATCH`. False-accusing someone of fraud is worse for the project's credibility than a missed check.

**Q: A single-language verifier just replays the same bug, right?**
Partly true — that's a known limitation we record. A cross-language implementation would risk JCS/numeric divergence, which is the exact failure replay is meant to rule out. We chose bit-exact replay in one language and a full independent-reproduction harness instead.

**Q: How do you detect cheating / leakage?**
With config L: a deliberately dirty run whose declared cutoff is unchanged but which contains one post-cutoff read, fully committed. The verifier must flag it. Our synthetic measurement is 100% detection, 0% false positive on the clean control.

**Q: What does anchoring cost?**
Gas (~120–180k per commit) and a few blocks of latency. Config C reuses config B's artifacts byte-for-byte, so quality difference from anchoring is expected to be zero — non-zero would be a bug, not a property.

---

## 4. The model / AI side

**Q: Which model and why?**
Qwen2.5-7B-Instruct. The plan's first choice (Llama-3.1) was gated and we couldn't get access; Qwen is the documented fallback and its published knowledge cutoff makes our 2023-in / 2025-out window defensible.

**Q: Why only seven templates — isn't that limiting?**
Deliberately. A bounded hypothesis space makes `plan_hash` enumerable, which is what makes the trial count auditable and lets a third party enumerate what the agent *could* have chosen. Expressiveness is a cost we acknowledge and would measure (A8) if we had time.

**Q: Does the model ever compute numbers? What about hallucination?**
Never. The model only picks a template, a direction, and a threshold from a catalog; every number is computed by the executor from the pinned table. Hallucination is contained to picking the wrong template — which still yields a *valid, replayable* plan, not a corrupt one.

**Q: Temperature 0 — is that enough for reproducibility?**
It removes sampling randomness, and we record the prompt hash and model ID with every run. We only require the *executor* to be bit-exact; the LLM's plan is recorded and replayed, not re-generated.

**Q: Could the model's weights already contain the future?**
Yes, and we cannot exclude it. That's why the OOS window and the leak control are only *indirect* observations, and why we state memorization as a declared, unexcludable threat rather than pretending the pipeline removes it.

---

## 5. Data

**Q: Where does the data come from?**
Raw JSON-RPC from Ethereum mainnet at pinned heights — swap logs, pool state, Aave borrow rates — for WETH and WBTC. Aggregators are used only for cross-checks, never as a committed source.

**Q: How do you trust the pinned block data itself? (reorg / archive RPC)**
Each envelope stores the block hash, and L1 re-fetches on an independent provider and compares. Reorgs are handled by a finality-depth check in L0; archive availability is treated as a *separate, reported* failure (`DATA_UNAVAILABLE`) rather than a silent pass.

**Q: What are the assets and windows, and why?**
WETH and WBTC (two liquid Uniswap pools). In-sample 2023 Q4 (inside the model's knowledge cutoff), out-of-sample 2025 Q4 (after it). Two-year separation is a known confounder we report as such.

**Q: How much data?**
Two published datasets, ~54,800 block-pinned envelopes each, content-addressed and downloadable with a checksummed `dataset_root`.

---

## 6. On-chain / contract

**Q: Which chain, and why testnet?**
Sepolia testnet. It's a research project with no real funds; a testnet gives us the real commit timing and a public ledger without custody or money at risk. The design is chain-agnostic.

**Q: Why one atomic commit instead of a three-step state machine?**
Because the operator generates data, plan, and signal off-chain; three transactions only prove the operator sent three messages, not that the artifacts were produced in order. The information-carrying facts are `cutoff < entry < horizon_end` and `commit < horizon_end`, which one commit already proves.

**Q: How is the signal ID derived, and why `encodePacked`?**
`keccak256(abi.encodePacked(planHash, datasetRoot, keccak256(asset), direction, entryBlock))`. We hash the asset first so every field is static-width — that removes the classic off-chain/on-chain encoding mismatch. Verified byte-for-byte against Solidity.

**Q: Replay commitments vs live — what's the difference?**
In replay the commitment is simulated and can land *after* the entry block. Only live runs support the strong claim `commit ≤ entry`. We report the two separately and never pool them.

---

## 7. Results & evaluation

**Q: What are your headline numbers so far?**
End-to-end on real data + a real model passed all four verification levels. In a full-window replay, the committed config reuses the base config on 104/104 signals, and 100% of signals are fully verifiable.

**Q: Are those hit rates from the LLM or a rule baseline?**
The 104-signal replay and its hit rates come from the **rule baseline** (a frozen two-condition rule selected on in-sample). The LLM has run end-to-end and verified for a single signal so far; scaling it to the full window is the immediate next step.

**Q: Is 73% in-sample hit rate good?**
We don't claim it's an edge. It's a paper number, gross of fees, with a wide confidence interval (N=52 per window, fewer after HOLDs). We report it as a sanity check that the pipeline produces real signals, not as evidence of profitability.

**Q: What does the IS/OOS gap tell you?**
For the rule baseline it's small (73.3% → 66.7%) and the confidence interval is wide, so we make no significance claim. The point of the comparison is the *verifiability* and *cost* story, not forecasting.

---

## 8. Critiques — the ones you should expect

**Q: Isn't "verified" circular if you verify your own data?**
No — the verifier reads public chain data and a public manifest with an *independent* provider, and re-runs a deterministic executor. The operator is not the source of the check; the manifest availability is the one trust point we state openly.

**Q: Don't you just shift trust from the agent to the RPC provider?**
Partially — that's why L1 uses a *second, independent* provider and why provider disagreement is a first-class, separately-reported outcome. We've narrowed "trust" to "two RPC nodes + manifest availability", and we say so.

**Q: Why should I trust the manifest is available tomorrow?**
Availability and integrity are separate codes in our report. Content-addressing + public hosting is our mitigation, but manifest availability remains an explicit, documented trust assumption — not something we hide.

**Q: Is your A-vs-B comparison confounded?**
Yes, and we say it. Config A differs from B in *both* the output contract and PIT enforcement; the third arm that would separate them (A') was cut from the three-week scope. Our clean comparisons are B-vs-C (anchoring) and B-vs-L (leakage).

**Q: This only proves existence of hashes, not correct usage — so what's the point?**
Correct. The point is to *draw the boundary precisely*: the chain proves temporal order and provenance; the deterministic replay proves the signal is a function of the declared inputs. We measure how far that evidence reaches — and where it stops — instead of claiming more than it gives.

---

## 9. Scope, practicality & next

**Q: Is this a product or research?**
Research. The deliverable is a *construction plus a measurement* of the verifiability boundary and its cost, not a trading system. No profitability claim, no mainnet, no custody.

**Q: What's left before the deadline?**
Live Sepolia deployment, scaling the replay to LLM-generated signals across both windows, and writing the full English report. The code for all three tracks is already built and tested.

**Q: Would this generalize to other assets or chains?**
Yes — the pipeline is chain-agnostic and the metric set already covers two assets. New chains need new providers and a new manifest; the verification ladder is unchanged.

**Q: What's related work / who else does this?**
Look-ahead-benchmark-style work on contamination, and provenance/commitment systems on-chain. Our contribution is the *combination* — point-in-time data + deterministic replay + on-chain commitment + a verifier with a positive leak control — plus the explicit cost decomposition.

---

## 10. Ethics & safety

**Q: Is this financial advice?**
No. It's a research artifact; nothing it emits is a recommendation to trade, and all returns are paper, gross of fees and slippage.

**Q: Is there real money or custody involved?**
No. Commitments are on Sepolia testnet; there is no mainnet transaction, no funds, and no key material beyond the operator's local signer.

**Q: Could this harm anyone?**
The main risks we guard against are epistemic: an over-trusted "AI signal". We reduce that by making the trust boundary explicit and by reporting failures (including our own) rather than hiding them. We see that as the responsible direction.
