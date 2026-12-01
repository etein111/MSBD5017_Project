# 03 · Results

All numbers below were produced by this repository, on real Ethereum data
(WETH / WBTC) with Qwen2.5-7B-Instruct. Returns are paper, gross of fees and
slippage, and no significance claim is made. Raw tables are in `06_artifacts/`.

## 1. Full-window replay, 104 signals per configuration

Windows: **IS = 2023 Q4** (blocks 18.2M–18.9M), **OOS = 2025 Q4** (23.45M–24.14M).
26 cutoffs × 2 assets per window.

| config | signals | committed | V_commit | V_partial | V_complete | IS hit | OOS hit | gap [95% CI] |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| **A** free text | 104 | 0 | 0.000 | 0.000 | 0.000 | 62.5% | 50.0% | +12.5 pts [−18.1, +43.1] |
| **B** LLM plan | 104 | 0 | 0.000 | 0.000 | 0.000 | 57.6% | 46.2% | +11.4 pts [−17.3, +39.1] |
| **C** B + anchor | 104 | 104 | **1.000** | **1.000** | **1.000** | 57.6% | 46.2% | +11.4 pts |
| rule baseline | 104 | — | — | — | — | 73.3% | 66.7% | +6.7 pts |

### What this supports

- **H2 supported — anchoring is free.** C reuses B's artifacts on **104/104**
  `signal_id`s. Every committed signal passes all four levels. The quality
  difference from anchoring is exactly zero, as designed.
- **The agent adapts.** Over the window the LLM used four different templates
  (IS: carry 19 / mean-reversion 13 / trend 12 / volume 8; OOS: trend 16 /
  carry 15 / mean-reversion 11 / volume 10), with theta spread from 0.002 to
  1.72 — not one fixed rule and not the template defaults.

### What it does not support — say this plainly

- **H3 is not supported.** PIT enforcement should narrow the IS–OOS gap; it
  did not. A's gap is 12.5 points, B's is 11.4, and the confidence intervals
  overlap heavily. Either leakage is not the main driver of the gap, or the
  sample is too small to see it.
- **The LLM underperforms the frozen rule baseline** (57.6% vs 73.3% IS). This
  is reported as measured. It does not weaken the verifiability claim, but it
  does block any "the AI is better" story.

## 2. One traced real run (the system on a single signal)

WETH, cutoff block 18,259,265, Qwen2.5-7B, ~8 s.

| Step | Value |
|---|---|
| model saw | momentum@3600 = 2.53%, momentum@7200 = 3.31%, volume_z = 1.65 |
| model answered | `trend_follow`, BUY, θ = 0.01 (7.85 s) |
| plan | `momentum(12h) > 1%`, `plan_hash 0x50addcaa…` |
| executor | BUY, confidence 0.015, evidence f1 = 0.0253 |
| signal | `signal_id 0x87021dc0…`, commit block 18,259,365 |
| verification | L0 ✓ L1 ✓ L2 ✓ L3 ✓ → **complete** |

The full 17-step trace is in `06_artifacts/example_run/`.

## 3. Prompt ablation — does the model read the data? (synthetic, 20 calls/variant)

| variant | accepted | distinct templates | verdict |
|---|---:|---:|---|
| baseline (A4 prompt) | 20/20 | 1 | collapse: `confirmed_breakout`/BUY every time |
| no-default | 20/20 | 1 | default-value anchoring **falsified** |
| regime-first | 14/20 | 3 | breaks collapse; quiet market rejected |
| **regime-v2** | **20/20** | **3** | promoted to production (`planner-prompt/1.1`) |

This is what justified the prompt used in every result above. Without it the
model ignored the data entirely.

## 4. Agent loop — the model tunes its own parameters (IS, WETH, 26 cutoffs)

| round | template | θ | signals | hit rate |
|---|---|---:|---:|---:|
| 1 | flow_pressure | 1.5 | 3 | 66.7% |
| 2 | volume_spike | 1.8 | 7 | 42.9% |
| 3 | trend_follow | 0.01 | 6 | 33.3% |
| 4 | mean_reversion | 0.005 | 11 | 27.3% |
| 5 | liquidity_shock | 0.1 | 6 | 33.3% |
| 6 | confirmed_breakout | 0.005 | 4 | 50.0% |

**Mechanism demo only.** Each candidate fires 3–11 times out of 26 cutoffs, so
the ranking is noise. The point is that the loop closes: propose → evaluate →
feed back → freeze.

## 5. Infrastructure numbers

| Metric | Value |
|---|---|
| verification checks per signal | L0 12, L1 5,792, L2 7, L3 9 |
| bundle size per signal | ~2,895 files, ~22 MB |
| model latency (warm) | ~0.3–0.5 s per call |
| model latency (first call, cold) | ~8 s (CUDA-graph capture) |
| full-window LLM replay (104 signals) | ~40 min on one H800, including vLLM startup |
| full-window rule replay (104 signals) | ~4 min on CPU |
| tests | 512 passed, 3 skipped |

## 6. Limitations to repeat whenever these numbers are quoted

1. **No profitability claim.** Paper returns, no fees, no slippage, no market
   impact, no capacity analysis.
2. **Small, correlated sample.** 52 signals per window per asset pair; signals
   on the same day share conditions. Intervals use a day-clustered bootstrap.
3. **Replay, not live.** Commitments are simulated; the settlement chain is a
   recorded one-block capture. Only a live run (I3) supports `commit ≤ entry`.
4. **Verification uses one capture.** L1 re-fetches from a second reader over
   the same recording (`same_capture = true`). Independent evidence needs two
   live RPC endpoints (C7).
5. **Memorised future knowledge cannot be excluded.** The OOS window and the
   leak control are indirect observations.
6. **A vs B is confounded** (output contract + PIT). The clean comparisons are
   B vs C (anchoring) and B vs L (leakage).
