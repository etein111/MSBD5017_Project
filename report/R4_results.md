# 5. Experiments and results

*Draft section R4 (Zhang Pei). Target: 2.5–3 pages of the 8–10 page report.*

**Status of the numbers.** §5.5 (E4, leakage injection) is a **real measurement** of the
verifier against injected faults: it does not depend on market data. §5.2–§5.4 depend on
the replay and live runs (I2/I3) and are written as tables with `«TBD»` cells; each cell
names the file it comes from. Nothing in this section may be filled with the synthetic
example output (`eval/results/example/`), which exists only to prove the evaluation code
runs.

---

## 5.1 Protocol

Four experiments, one per research question. All share the same data, model, prompt
skeleton and horizon; they differ only in the knobs under study.

| | research question | independent variable | dependent variable | baseline |
|---|---|---|---|---|
| **E1** verifiability | does anchoring raise the share of signals a third party can check? | config A / B / C | `V_commit`, `V_partial`, `V_complete`, failure histogram | A's `V_posthoc` |
| **E2** leakage signature | does PIT enforcement narrow the IS−OOS gap? | config A / B / C (+ L) | directional hit rate, mean forward return, `Δ = perf_IS − perf_OOS` | always-long, random, MA cross |
| **E3** cost | what does the discipline cost? | config B / C | gas, commitment latency, quality difference | B (no anchoring) |
| **E4** injection | can the verifier detect a timing violation? | injected leak Δ ∈ {0, 3600, 21600, 43200} blocks | detection rate, failure class, false-positive rate | B (clean) |

**Configurations** (plan.md §B.3). **A**: free-form analysis, no PIT enforcement, no
anchoring. **B**: typed `SignalPlan`, PIT enforced, off-chain. **C**: B's exact
artifacts, committed on-chain — because `produce()` never reads the anchoring knob, B and
C are the same computation, so B vs C isolates anchoring. **L**: PIT deliberately
disabled, committed, so the verifier has a known-dirty input.

**What produced the plans in the replay.** The 104-signal replay uses the frozen
two-condition **rule source** (`RuleSource`, the B10 baseline), not the 7B model: a GPU
replay of 104 LLM calls was outside the compute budget. The rule emits a typed
`SignalPlan` and passes through the same executor, commitment and verifier, so E1 and E3
measure the *pipeline*; E2's IS/OOS gap is a rule-selection effect and **not** a
model-leakage signature. The one real LLM signal that exists end to end (Qwen2.5-7B-Instruct,
IS cutoff 18,259,265) is reported on its own: verdict `complete`, L0–L3 green. Every
claim below that needs an LLM at scale is marked untested rather than extrapolated.

**A vs B is confounded**, and we state it: the difference mixes the output contract with
PIT enforcement. A' (output contract only) was cut from the three-week plan, so the
decomposition is missing; the clean comparisons we do have are B vs C and B vs L.
Config A itself was **not run at scale** (each of its 104 signals needs a live LLM call,
and the GPU budget covered one), so the A row is reported as not measured.

**Windows.** In-sample 2023 Q4 (inside the model's training era by the vendor's
documented cutoff of "2024"), out-of-sample 2025 Q4 (after it), plus a two-week live
window from 2026-11-16. Both replay windows are Q4 to control for seasonality; the
two-year separation is a known confounder and is why E2 is descriptive.

**Sample size and what it can support.** ≈52 signals per configuration per window
(2 assets × 2 per week × 13 weeks), ≈26 effective independent days. With 26 effective
observations the 95% interval on a 52% hit rate is roughly ±19 percentage points: the
design can detect only very large effects. We therefore report effect sizes with
intervals, mark all tests exploratory, and make no significance claim.

## 5.2 E1 — verifiability

Definitions (plan.md §D.2), computed over *committed* signals:

```
V_commit   = |{s : commit_block(s) < horizon_end_block(s)}| / |S|
V_partial  = |{s : L0(s) ∧ L1(s)}| / |{s : committed(s)}|
V_complete = |{s : L0(s) ∧ L1(s) ∧ L2(s) ∧ L3(s)}| / |{s : committed(s)}|
```

`V_commit(A) = 0` by construction — A has no commitment — which is why A is reported with
`V_posthoc` instead. `V_posthoc(A)` is **not measured**: it requires mapping A's free
text back onto a `SignalPlan` (the A8 expressiveness exercise), which the three-week
plan cuts. We report it as *not attempted* rather than estimating it.

| config | signals | committed | `V_commit` | `V_partial` | `V_complete` | failures |
|---|---|---|---|---|---|---|
| A | «TBD» | 0 | 0.000 | n/a | n/a | n/a |
| B | «TBD» | «TBD» | «TBD» | «TBD» | «TBD» | «TBD» |
| C | «TBD» | «TBD» | «TBD» | «TBD» | «TBD» | «TBD» |
| L | «TBD» | «TBD» | «TBD» | «TBD» | «TBD» | `PIT_VIOLATION` × «TBD» |

*Source:* `eval/results/replay/summary.json` (`configs[*].verifiability`).

The failure histogram is the informative part: a drop at L1 means the dataset could not
be re-fetched or did not match, a drop at L2 means the executor could not reproduce the
decision, a drop at L3 means the published record was inconsistent with the commitment.
Infrastructure failures (`MISSING_MANIFEST`, `DATA_UNAVAILABLE`, `PROVIDER_DIVERGENCE`)
are counted separately and excluded from the rates — a signal we could not check is not
a signal that failed.

**How much of each dataset L1 re-fetched.** A replay window holds ≈55,000 envelopes and
each costs one RPC call per provider, so per-signal full re-fetch is hours of work. We
therefore report the figure explicitly: `«TBD»` of `«TBD»` envelopes re-fetched per
signal (`sampled = «yes/no»`), from `summary.json → configs[*].integrity`. All file
digests were verified in full regardless. Where a sample was used, L1 is a probabilistic
statement and is labelled as such — it is not counted as a proof.

**Hypothesis H1** (plan.md §B.2): `V_complete(C) ≥ 0.9` with the residual attributable to
pre-declared failure classes. Verdict: «TBD».

## 5.3 E2 — leakage signature

Per configuration and window: directional hit rate (primary), mean forward return
(secondary), and the gap `Δ = perf_IS − perf_OOS` with a **day-clustered** bootstrap
interval (10,000 resamples). Signals from the same day are correlated, so resampling
individual signals would understate the interval.

| config | IS hit rate [95% CI] | OOS hit rate [95% CI] | Δ [95% CI] | effective days (IS/OOS) |
|---|---|---|---|---|
| A | «TBD» | «TBD» | «TBD» | «TBD» |
| B | «TBD» | «TBD» | «TBD» | «TBD» |
| C | «TBD» | «TBD» | «TBD» | «TBD» |
| L | «TBD» | «TBD» | «TBD» | «TBD» |

*Source:* `eval/results/replay/summary.json` (`configs[*].leakage`).

**H3**: PIT enforcement (A→B) lowers IS performance and leaves OOS roughly unchanged,
narrowing Δ. A negative or null result is reported as such; the interval, not the point
estimate, is the finding.

Two reporting rules we hold ourselves to:

* HOLD is an abstention, not a miss. It is reported as an abstention rate so a model
  cannot improve or worsen its score by refusing to trade.
* Δ is a **description**. It cannot distinguish leakage from overfitting or a regime
  change, which is exactly why E4 exists.

## 5.4 E3 — cost of discipline

| config | gas per signal (median) | latency, blocks (median / max) | latency, seconds (median) | hit rate | Δ vs B |
|---|---|---|---|---|---|
| B | n/a (off-chain) | n/a | n/a | «TBD» | — |
| C | «TBD» | «TBD» | «TBD» | «TBD» | «TBD» |

*Source:* `eval/results/replay/summary.json` (`configs[*].cost`, `comparisons`).

**H2**: B and C share artifacts, so their hit-rate difference is 0 and the anchoring cost
is gas plus latency. Any non-zero difference is a defect, not a finding — it would mean C
did not reuse B's production, or that the anchoring path perturbed the run. Latency is
reported in blocks first because that is what L0 checks against the chain's own clock;
wall-clock seconds depend on when the operator sent the transaction.

Gas figures are measured on Sepolia, where they cost nothing; they are a proxy for
mainnet cost, not a cash figure.

## 5.5 E4 — leakage injection (positive control)

A bundle is constructed whose declared cutoff is unchanged but which contains one
envelope read at `cutoff + Δ`, fully committed and internally consistent. `Δ = 0` is the
clean control: no leak, and the verdict must stay `complete`. This is a measurement of
the verifier, so it does not depend on market data and is **final**.

The run below is the **real-bundle** variant: it starts from a committed replay bundle
(`weth-wbtc-is-v1-c18259265`, cutoff 18,259,265) and appends an envelope that was
actually read, `Δ` blocks later, from the published B7 dataset. The manifest root,
`signal_id`, `signal_hash` and commitment are then rebuilt over the tampered dataset, so
the only defect left is the timeline — not an inconsistent digest.

| Δ (blocks) | ≈ wall-clock | expected | verdict | failure code | caught |
|---|---|---|---|---|---|
| 0 (control) | — | clean | `complete` | — | false-positive: **no** |
| 3,600 | ~12 h | violation | `failed` | `PIT_VIOLATION` | yes |
| 21,600 | ~3 days | violation | `failed` | `PIT_VIOLATION` | yes |
| 43,200 | ~6 days | violation | `failed` | `PIT_VIOLATION` | yes |

**Detection rate 1.000, false-positive rate 0.000** across the ladder above.

*Source:* `eval/results/leakage/injection.json` (`"synthetic": false`); reproduce with
`python -m eval.injection --bundle runs/replay-final/bundles/C/<run_id> --dataset runs/b1/is-dataset-v1 --out eval/results/leakage/injection.json`.

Three remarks, because the number alone would be too easy to over-read:

1. The leak is caught at L1 (`l1.envelope_pit_violation`), not by inspecting the
   manifest's declared cutoff, because the manifest's cutoff is *correct*. The only thing
   wrong is one envelope's `block_number`, which is why per-answer provenance is
   load-bearing.
2. A leak of a single window is still a leak: detection does not depend on Δ being large.
3. This measures **detection**, not the *effect* of leakage on returns. The latter is
   H4's second half (`L`'s IS performance exceeding `B`'s); it is **not measured** here,
   because the replay's decisions come from the deterministic rule source, which cannot
   be made to "see the future" by adding an envelope it never reads.

**H4**: violations detected 100% (real bundle); the return effect of leakage is untested.

## 5.6 Threats to validity, in one table

| threat | handling |
|---|---|
| A vs B confounded (output contract + PIT) | stated; A' cut from the plan; B vs C and B vs L carry the clean comparisons |
| model non-determinism | fixed model id, temperature 0, prompt hash recorded, guided JSON; only the executor is required to be bit-exact |
| provider differences | two independent providers for L1; divergence reported as infrastructure, not tampering |
| model weights may contain the future | declared outside the audited surface; 2025 Q4 OOS and L are indirect observations only |
| small, cross-correlated sample | day-clustered bootstrap; effective `N` reported; no significance claims |
| "verified" depends on manifest availability | availability failures and integrity failures are separate codes and counted separately |
| replay commitments land after the entry block | replay and live reported separately; only live supports the strong `commit ≤ entry` claim |
| the metrics table is committed, not re-derived | stated in every report as `table_source`; re-derivation from raw envelopes is future work |

## 5.7 What the experiments did not establish

* Whether the agent's signals have predictive value. No profitability claim is made;
  all returns are paper-trading, gross of fees and slippage.
* Whether the reasoning that produced a plan was sound. L2 replays the plan, not the
  model.
* Whether the weights encode the future. Nothing in the pipeline can see this.
* Whether trial deflation is enforced. The on-chain counter makes `N` auditable for
  committed trials; trials never committed remain invisible.
