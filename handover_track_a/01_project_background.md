# 01 · Project background

## 1. The problem

People now use large language models as research analysts: the model reads
market data, forms a view, and recommends a trade. In crypto this is easy to
build and easy to backtest — and the backtest is often worthless.

Two things go wrong, and neither is visible from the outside:

1. **The pipeline leaks the future.** A query silently asks for the *latest*
   data instead of the data as of the decision moment. The backtest then uses
   information that did not exist when the signal was supposed to be made.
2. **The model already knows the answer.** The model's training data may extend
   past the backtest window, so its "prediction" is closer to recall.

In both cases the reported performance is not reproducible in live trading, and
a reader has no way to tell a clean result from a contaminated one.

## 2. The research question

> **Given an on-chain commitment, a public dataset manifest, and public chain
> history, can a third party verify that an AI agent produced a signal using
> only information available at or before its declared cutoff — and what does
> enforcing that cost in signal quality and system resources?**

The project therefore treats **verifiability as a measured quantity**, not as a
claim. It also states, up front, the boundary: an on-chain commitment proves a
hash existed before a block. It does not prove the data was used, that the
reasoning was sound, or that the model's weights contain no future knowledge.

## 3. The idea

Make every signal a **deterministic function of declared inputs**, and commit
those inputs' hashes before the outcome.

| Step | Mechanism |
|---|---|
| Pin the data | every RPC read names a block height; the envelope stores the block hash |
| Type the output | the model picks a template + direction + threshold, never computes a number |
| Compute deterministically | a pure executor turns the plan into a signal, bit-for-bit |
| Commit first | signal hashes go on-chain before the horizon ends |
| Verify independently | a four-level verifier re-checks from public data |

## 4. The four verification levels

| Level | Question | Needs | Proves |
|---|---|---|---|
| **L0** timing | could the data have preceded the commit? | event + block headers | cutoff < entry < horizon, commit < horizon, finality |
| **L1** data integrity | is the committed dataset the chain's? | manifest + a second RPC | each envelope re-fetches to the same hash |
| **L2** pipeline replay | is the signal the plan's output? | plan + executor + code hash | re-running `execute` reproduces the decision |
| **L3** signal consistency | is the committed signal the computed one? | signal JSON | `signal_id` / `signal_hash` match |

Only when all four pass is a signal "completely verifiable" (`V_complete`).

## 5. The configuration matrix (the experiment)

The comparison has to isolate one variable at a time.

| Config | PIT enforced | Output contract | On-chain anchor |
|---|---|---|---|
| **A** | no | free text | no |
| **B** | yes | typed `SignalPlan` | no |
| **C** | yes | typed `SignalPlan` | **yes — reuses B's artifacts** |
| **L** | **deliberately violated** | typed `SignalPlan` | yes |

- **A** is current practice.
- **B** isolates PIT enforcement.
- **C** must not re-decide: it anchors B's exact bytes, so **B vs C isolates
  anchoring** and the expected quality difference is zero.
- **L** is a positive control: a run that is known dirty, used to measure
  whether the verifier actually catches leakage.

`A'` (typed output without PIT), which would separate the output contract from
PIT, was cut from the three-week scope; the report states that A-vs-B is
therefore confounded.

## 6. Two windows, and why

The model is Qwen2.5-7B-Instruct, whose documented knowledge cutoff is roughly
2024.

- **In-sample (IS) = 2023 Q4** — inside the training period, so a model that
  memorised the period would look good here.
- **Out-of-sample (OOS) = 2025 Q4** — after the cutoff, so memorisation cannot
  help.

Both windows are Q4 to control for seasonality. The two-year separation is a
known confounder (market structure changed), which is why the IS–OOS gap is
reported descriptively and the causal claim rests on the deliberate-leak
control (config L), not on the gap.

## 7. What the project claims, and what it refuses to claim

**Claims**

1. A construction that makes an AI signal reproducible and verifiable from
   public data.
2. A measured boundary: what each verification level does and does not prove.
3. A cost decomposition: what PIT, the output contract, and anchoring each cost.
4. A positive control proving the verifier is not vacuous.

**Refuses**

- No profitability claim. Returns are paper, gross of fees and slippage.
- No claim that the reasoning is sound; L2 replays the plan, not the model.
- No claim that the weights contain no future knowledge.
- No real funds, no mainnet, no custody.
