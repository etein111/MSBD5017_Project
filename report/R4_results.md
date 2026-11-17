# 5. Experiments and results

*Draft section R4 (Zhang Pei). Target: 2.5–3 pages of the 8–10 page report.*

**Status of the numbers.** E1–E3 come from the I2 replay of 2026-11-17
(`eval/results/replay/`, 104 signals per configuration, IS and OOS separate); E4 comes
from the real-bundle injection (`eval/results/leakage/injection.json`); the independent
live spot check is `docs/reproduction_report.md`. Two cells are deliberately *not*
numbers: config A was not run at scale (GPU budget), and per-signal gas awaits I3's first
live commitment. Nothing here uses the synthetic example output
(`eval/results/example/`), which exists only to prove the evaluation code runs.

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

**Sample size and what it can support.** 52 signals per configuration per window
(2 assets × 2 per week × 13 weeks). After HOLD abstentions the hit rate rests on 15 (IS)
and 18 (OOS) directional signals spread over 11 independent days each, so the 95% interval
on the gap spans roughly ±40 percentage points: the design can detect only very large
effects. We therefore report effect sizes with intervals, mark all tests exploratory, and
make no significance claim.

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
| A | not run | 0 | n/a | n/a | n/a | — |
| B | 104 | 0 | 0.000 | n/a (nothing committed) | n/a | — |
| C | 104 | 104 | **1.000** | **1.000** | **1.000** | none |
| L | not run | — | — | — | — | E4 covers detection |

*Source:* `eval/results/replay/summary.json` (`configs[*].verifiability`).

No C signal failed any level: the funnel is 104 committed → 104 L0/L1 → 104 L2/L3.
`V_commit = 1.000` means every commitment block is before its horizon end; the L0
timestamp checks (cross-chain, below) all pass with 100 blocks between cutoff and
commitment.

The failure histogram is the informative part: a drop at L1 means the dataset could not
be re-fetched or did not match, a drop at L2 means the executor could not reproduce the
decision, a drop at L3 means the published record was inconsistent with the commitment.
Infrastructure failures (`MISSING_MANIFEST`, `DATA_UNAVAILABLE`, `PROVIDER_DIVERGENCE`)
are counted separately and excluded from the rates — a signal we could not check is not
a signal that failed.

**How much of each dataset L1 re-fetched.** The replay verification uses
`max_envelopes = 0`: every one of the **2,894** envelopes per signal was re-fetched from
the in-memory recording and matched, plus all **2,895** file digests (`sampled = false`).
This is affordable only because the replay chain is a recording built from the same
bundle; the live C7 spot check samples 16 envelopes per signal and is labelled
accordingly (§5.6, I5).

**Cross-chain timing.** The commitment lives on Sepolia and the cutoff on mainnet, so L0
cannot compare block heights (Sepolia ~12.1M vs mainnet ~26.4M). It compares block
timestamps instead, converting `finality_depth = 64` blocks into a 768 s bound and the
horizon into 12 s × block span; the detail string in every report says `cross-chain`.
For this replay the commitment is 100 blocks (1,200 s) after the cutoff and 7,200 blocks
before the horizon, so both bounds pass with room to spare. The strong live claim
`commit <= entry` is **not** enforceable on-chain across the two chains (the contract
compares heights); the live submitter checks it against the mainnet head before sending
and records both heads (see `docs/trust_model.md`).

**Hypothesis H1** (plan.md §B.2): `V_complete(C) ≥ 0.9` with the residual attributable to
pre-declared failure classes. Verdict: **supported** for the 104-signal replay (1.000, no
failures), with the caveat that the decisions replayed are rule plans, not 104 model
outputs.

**Independent live spot check (I5).** A separate run, from a fresh clone and a new
interpreter environment, verified 12 of the 104 signals against **live** mainnet providers
(Flashbots for headers, dRPC for payload re-fetch) with 16 of 2,894 envelopes sampled per
signal: 12/12 `complete`, `V_complete = 1.000`, empty failure histogram, 9.1 minutes. It is
an independent check of the *data* half, not of a live Sepolia commitment — the commitments
are replay-mode — and the sampling makes L1 probabilistic for those signals. Full details
and the stated limits are in `docs/reproduction_report.md`; the aggregate is
`eval/results/reproduction/summary.json`.

## 5.3 E2 — leakage signature

Per configuration and window: directional hit rate (primary), mean forward return
(secondary), and the gap `Δ = perf_IS − perf_OOS` with a **day-clustered** bootstrap
interval (10,000 resamples). Signals from the same day are correlated, so resampling
individual signals would understate the interval.

| config | IS hit rate [95% CI] | OOS hit rate [95% CI] | Δ [95% CI] | effective days (IS/OOS) |
|---|---|---|---|---|
| A | not run | not run | — | — |
| B | 0.733 [0.429, 1.000] (n=15) | 0.667 [0.381, 0.938] (n=18) | +0.067 [−0.333, +0.452] | 11 / 11 |
| C | 0.733 [0.429, 1.000] (n=15) | 0.667 [0.381, 0.938] (n=18) | +0.067 [−0.333, +0.452] | 11 / 11 |
| L | not run | not run | — | — |

*Source:* `eval/results/replay/summary.json` (`configs[*].leakage`). `n` is the number of
*directional* signals; HOLD is an abstention, not a miss (IS: 37 of 52 abstained, OOS: 34
of 52). Mean forward return (gross, paper): IS **+0.461%**, OOS **−1.064%** per signal.

**What this gap is, and is not.** The rule was selected on the in-sample window, so the
IS−OOS difference is at least partly a **selection effect**: the same rule looks better on
the data it was chosen on. It is *not* a model-leakage signature — the 104 decisions were
produced by `RuleSource`, not by 7B model calls, so there is no "model remembered 2023 Q4"
channel here at all. Read the row as: the pipeline reproduces, and a rule selected in IS
loses 6.7 points out of sample, with an interval wide enough to contain both zero and a
large effect. `Δ` remains descriptive; E4 is the causal evidence.

**H3**: PIT enforcement (A→B) lowers IS performance and leaves OOS roughly unchanged,
narrowing Δ. Verdict: **untested**. It needs config A at scale (104 live model calls,
which the GPU budget did not cover) and, strictly, model-produced B plans; we report the
gap above rather than substituting the rule's selection effect for it.

Two reporting rules we hold ourselves to:

* HOLD is an abstention, not a miss. It is reported as an abstention rate so a model
  cannot improve or worsen its score by refusing to trade.
* Δ is a **description**. It cannot distinguish leakage from overfitting or a regime
  change, which is exactly why E4 exists.

## 5.4 E3 — cost of discipline

| config | gas per signal (median) | latency, blocks (median / max) | latency, seconds (median) | hit rate (IS / OOS) | Δ vs B |
|---|---|---|---|---|---|
| B | n/a (off-chain) | n/a | n/a | 0.733 / 0.667 | — |
| C | 0 (recorded, no transaction) | 100 / 100 | 1,200 | 0.733 / 0.667 | **0.000** |

*Source:* `eval/results/replay/summary.json` (`configs[*].cost`, `comparisons`).

**H2**: B and C share artifacts, so their hit-rate difference is 0 and the anchoring cost
is gas plus latency. Verdict: **supported**. The `B vs C` comparison reports
`delta = 0.000` over 104 signals and identical mean forward returns; that is the expected
value, and a non-zero delta would have been an experimental defect (C re-deciding, or the
anchoring path perturbing the run). Every one of C's 104 `signal_id`s equals its B
counterpart (`same_as_b = 104/104`).

Latency is reported in blocks first because that is what L0 checks against the chain's own
clock; wall-clock seconds depend on when the operator sent the transaction. In replay every
commitment is recorded at `entry` (100 blocks after the cutoff), so the block latency is
exactly 100 and the recorded time is 1,200 s.

**Gas is not measured yet.** A replay commitment is recorded locally, not broadcast, so
`gas_used = 0` by construction and the median above is honest but uninformative. The real
per-signal `commitSignal` gas will come from the first live commitment (I3); the
deployment itself cost 6,562,580 and 6,562,568 gas for the two ledgers
(`docs/sepolia_deployment.md`), which is a deployment figure, not a signal figure. The
report must not present 0 as "anchoring is free".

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
| the 104-signal replay is rule plans, not model plans | stated in §5.1 and §5.3: E1/E3 measure the pipeline; E2's gap is a rule-selection effect, not model leakage; LLM evidence is one complete end-to-end signal |
| A vs B confounded (output contract + PIT) | stated; A' cut from the plan; and A was not run at scale, so H3 is untested rather than confounded |
| model non-determinism | fixed model id, temperature 0, prompt hash recorded, guided JSON; only the executor is required to be bit-exact |
| cross-chain block heights | L0 compares timestamps, not heights; the contract's own height checks are inert across chains and the submitter enforces `commit <= entry` on the mainnet head (disclosed in `trust_model.md`) |
| provider differences | replay: recorded chain (`same_capture=true`); C7: headers cross-checked on a second operator, payloads re-fetched on dRPC (same family that captured the data) — disclosed, not claimed as full independence |
| model weights may contain the future | declared outside the audited surface; 2025 Q4 OOS and L are indirect observations only |
| small, cross-correlated sample | day-clustered bootstrap; effective `N` reported (11 days per window for the hit rate); no significance claims |
| "verified" depends on manifest availability | availability failures and integrity failures are separate codes and counted separately |
| replay commitments land after the entry block | replay and live reported separately; only live supports the strong `commit ≤ entry` claim |
| the metrics table is committed, not re-derived | stated in every report as `table_source`; re-derivation from raw envelopes is future work |

## 5.7 What the experiments did not establish

* Whether the agent's signals have predictive value. No profitability claim is made;
  all returns are paper-trading, gross of fees and slippage.
* Whether the 7B model's signals reproduce or leak at scale. The replay's 104 decisions
  are rule plans; the model produced one complete signal end to end, which is a
  demonstration, not a sample.
* Whether PIT enforcement narrows the IS−OOS gap (H3). That needs config A at scale and
  model-produced B plans; neither was run.
* Whether the reasoning that produced a plan was sound. L2 replays the plan, not the
  model.
* Whether the weights encode the future. Nothing in the pipeline can see this.
* What a commitment costs in gas. The replay sends no transaction; the number arrives
  with I3's first live commitment.
* Whether trial deflation is enforced. The on-chain counter makes `N` auditable for
  committed trials; trials never committed remain invisible.
