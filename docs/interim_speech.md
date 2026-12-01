# Interim Report — Speech Script

*~370 words · ~2.5 minutes at a measured pace.*

---

## Slide 1 — Team & Problem (≈ 45 s)

Good morning. I'm Ye Chuan; our team of three builds a blockchain-native AI research agent for on-chain crypto trading. I handle the agent and its deterministic pipeline; Zhang Xinjie builds the data and provenance; Zhang Pei builds the contract and verification.

The pain point: people now use LLMs as analysts — the model reads data, forms a view, recommends a trade. But a recommendation is only credible if you can prove when its information became available. If a model "remembers" an asset rose later, you get a backtest that looks great and fails live. Today no one can audit when an AI agent's data came from — so you can't trust the signal. That's what we're solving.

---

## Slide 2 — Solution (≈ 40 s)

Our solution has five parts.

First, point-in-time data: every read is pinned to a block and its hash. Second, a typed plan — the model picks one of seven templates and a threshold, never computes numbers. Third, a deterministic executor turns the plan into a signal bit-for-bit. Fourth, the hashes are committed on-chain before the outcome. Fifth, an independent four-level verifier re-checks everything from public data alone.

The key idea: we don't just claim the system is honest — we treat verifiability as a measured quantity, with a deliberate-leak control proving the verifier catches cheating.

---

## Slide 3 — Progress (≈ 50 s)

Where are we? All three tracks are built and the pipeline runs end-to-end.

On data, we published two real datasets — WETH and WBTC, in- and out-of-sample — about 55,000 block-pinned records each. On the agent, a seven-template planner driven by Qwen-2.5-7B plus a deterministic executor. On verification, the on-chain ledger contract and the four-level verifier — 486 tests passing.

And the whole pipeline ran on real data with a real model and passed all four levels. In a full-window replay, the committed config reuses the base config byte-for-byte on 104 of 104 signals — so anchoring adds zero signal change, and 100% of signals are fully verifiable. That answers our core question: a third party can verify the signal, and we now measure what that costs.

---

## Slide 4 — Next Steps (≈ 15 s)

The final stretch. We'll deploy live on Sepolia for real on-chain commitments and daily signals, scale the replay to LLM-generated signals across both windows, and write the full report.

Thank you — happy to take questions.
