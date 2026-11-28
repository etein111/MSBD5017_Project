# 5. Experiments and results

*Draft section R4 (Zhang Pei). Target: 2.5–3 pages of the 8–10 page report.*

**Status of the numbers.** E1–E3 come from three real runs: the **LLM full-window replay**
of 2026-11-26 (A / B / C, 104 signals each; cluster jobs 815812 and 819080), the I3 **live
window** of 2026-11-18–11-26 (34 real Sepolia commitments, `eval/results/live/`), and the
rule baseline (104 signals, `eval/results/replay/`). E4 comes from the real-bundle
injection (`eval/results/leakage/injection.json`); the independent live spot check is
`docs/reproduction_report.md`. The LLM replay's per-configuration summary is
`handover_track_a/06_artifacts/replay_llm.md`; nothing here uses the synthetic example
output (`eval/results/example/`), which exists only to prove the evaluation code runs.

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

**What produced the plans.** Three sources, kept separate everywhere:

1. **The LLM replay** — Qwen2.5-7B-Instruct, guided JSON, one plan per (cutoff, asset),
   104 signals per configuration, the same data and prompt skeleton as the live path.
   **A** is free text (no typed plan, no commitment); **B** is the LLM's typed
   `SignalPlan`, unanchored; **C** reuses B's artifacts byte-for-byte and only adds the
   commitment. This is the run that answers E2.
2. **The rule baseline** — the frozen B10 two-condition rule (`rule_combo`), 104 signals,
   same executor and windows. It is the comparison the LLM is measured against, not a
   configuration of the agent.
3. **The live window (I3)** — 34 rule-plan commitments on the real ledger, used for E1/E3
   under real time pressure; it is not an LLM sample.

**A vs B is still confounded**, and we state it: A differs from B in *two* ways — free
text vs typed plan, and no PIT vs PIT — and A' (output contract only) was cut, so the
decomposition is missing. The earlier draft's limitation — that A was not run — no longer
holds: A ran at the same 104-signal scale, and its numbers are below.

**Windows.** In-sample 2023 Q4 (inside the model's training era by the vendor's
documented cutoff of "2024"), out-of-sample 2025 Q4 (after it), plus the live window
2026-11-18 – 2026-11-26. Both replay windows are Q4 to control for seasonality; the
two-year separation is a known confounder and is why E2 is descriptive.

**What the live window is.** 34 signals were generated once per UTC day (2 on 11-18,
then 4 per day), committed to the **live** Sepolia ledger with `requireCommitBeforeEntry
= true`, and verified against their published bundles: 2 assets × a BUY and a SELL
`trend_follow` rule at θ = 0.01, 21 of which decided HOLD. The plan source is the frozen
rule, not the 7B model — so the live window measures the **anchored pipeline under real
time pressure** (commit before entry, real gas, real provider faults), not the model's
skill. `scripts/live_summary` builds the tables from the bundles and the chain; the
headline is in `eval/results/live/table.md`.

**Sample size and what it can support.** 52 signals per configuration per window
(2 assets × 2 per week × 13 weeks). For the rule baseline, HOLD abstentions leave 15 (IS)
and 18 (OOS) directional calls over 11 independent days each; the LLM's directional counts
and abstention rates are in its run records, and its hit rates below are computed the same
way. At this size the 95% interval on a hit-rate gap spans tens of percentage points: the
design can detect only very large effects. We therefore report effect sizes with intervals,
mark all tests exploratory, and make no significance claim.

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
| A (free text) | 104 | 0 | 0.000 | n/a | n/a | — |
| B (LLM plan) | 104 | 0 | 0.000 | n/a | n/a | — |
| C (B + anchor) | 104 | 104 | **1.000** | **1.000** | **1.000** | none |
| C live (I3) | 34 | 34 | **1.000** | **1.000** | **1.000** | none |
| L | not run | — | — | — | — | E4 covers detection |

*Source:* `handover_track_a/06_artifacts/replay_llm.md` (LLM A/B/C) and
`eval/results/live/summary.json` (live).

No C signal failed any level in either run: the LLM replay funnel is 104 committed → 104
L0/L1 → 104 L2/L3, and the live funnel is 34 → 34 → 34. C reuses B on **104/104**
`signal_id`s, so the anchoring step changes no decision.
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
pre-declared failure classes. Verdict: **supported** in both runs — 1.000 on the 104
LLM-plan signals and 1.000 on the 34 live commitments, with no failure at any level.

**Independent live spot check (I5).** A separate run, from a fresh clone and a new
interpreter environment, verified 12 of the 104 signals against **live** mainnet providers
(Flashbots for headers, dRPC for payload re-fetch) with 16 of 2,894 envelopes sampled per
signal: 12/12 `complete`, `V_complete = 1.000`, empty failure histogram, 9.1 minutes. It is
an independent check of the *data* half, not of a live Sepolia commitment — the commitments
are replay-mode — and the sampling makes L1 probabilistic for those signals. Full details
and the stated limits are in `docs/reproduction_report.md`; the aggregate is
`eval/results/reproduction/summary.json`.

**Live ledger (I3).** All 34 live commitments verified `complete` against their published
bundles. The strong ordering held where replay cannot show it: the mainnet head read just
before each send was **336–475 blocks** (min/median) before the entry block, and the Sepolia
commitment timestamp was 2,557–5,725 s (median 3,895 s) after the mainnet cutoff — every one
above L0's 768 s finality bound. Verification needed **18 re-runs** in total, all for
transient infrastructure (a dRPC 408, a GitHub-raw 503/missing file, a dropped local
connection); no run ever found a digest, replay or binding inconsistency. The first
commitment's L1 re-fetched all **2,896/2,896** envelopes from the public bundle; the daily
reports are in `docs/sepolia_handoff.md` §8.2 and summarised in `report/R3_trust_model.md`
§3.4.

## 5.3 E2 — leakage signature

Per configuration and window: directional hit rate (primary), mean forward return
(secondary), and the gap `Δ = perf_IS − perf_OOS` with a **day-clustered** bootstrap
interval (10,000 resamples). Signals from the same day are correlated, so resampling
individual signals would understate the interval.

| config | IS hit rate | OOS hit rate | Δ [95% CI] | notes |
|---|---|---|---|---|
| A (free text) | 0.625 | 0.500 | **+0.125** [−0.181, +0.431] | no plan, no commitment |
| B (LLM plan) | 0.576 | 0.462 | **+0.114** [−0.173, +0.391] | typed plan, unanchored |
| C (B + anchor) | 0.576 | 0.462 | +0.114 [−0.173, +0.391] | identical to B (104/104) |
| rule baseline | 0.733 | 0.667 | +0.067 [−0.333, +0.452] | frozen B10 two-condition rule |
| live (rule, no split) | — | 6/13 = 0.462 | — | 34 signals, one 9-day window |

*Source:* `handover_track_a/06_artifacts/replay_llm.md` (A/B/C), `eval/results/replay/summary.json`
(rule baseline), `eval/results/live/summary.json` (live). Hit rates are directional; HOLD is
an abstention, not a miss. No significance claim: the intervals are wide and the design
cannot resolve small effects.

**H3 is now testable, and it fails.** PIT enforcement was supposed to narrow the IS−OOS
gap. It does not: A's gap is **+12.5 points** and B's is **+11.4**, with intervals that
overlap almost completely. If anything the gap shrinks under the free-text configuration,
which has no PIT at all. We report that as a negative result.

**The LLM is below the simple rule baseline.** IS 57.6% vs 73.3% and OOS 46.2% vs 66.7%.
Against the rule the effect size is **Δ = −15.8 points, Cohen's h = −0.33** in-sample and
**Δ = −20.5 points, h = −0.42** out-of-sample. Two caveats keep this honest: the rule was
selected in-sample (its IS number is optimistic), and the confidence intervals are wide —
but the direction is consistent in both windows.

**The gap is concentrated in volatile markets.** The agent handover reports a regime split
over 72 classified signals, using the market's own state (volume z-score and |momentum|),
never the template the model picked:

| regime | signals | IS hit | OOS hit |
|---|---|---|---|
| quiet | 6 | 66.7% | 66.7% |
| normal | 25 | 53.8% | 50.0% |
| volatile | 41 | 58.8% | **41.7%** |

The out-of-sample return in the volatile bucket turns negative. With 6–41 signals per
bucket this is a description of where the decay sits, not a regime model.

**The model does choose.** IS used four templates (carry 19 / mean-reversion 13 / trend 12 /
volume 8) and OOS four (trend 16 / carry 15 / mean-reversion 11 / volume 10); θ spans
0.002–1.72, not the template defaults. The earlier single-signal worry that the model
anchors on θ = 0.01 is therefore **not supported** at 104 signals — the expressiveness
question is answered in the negative direction.

Δ remains a **description**: it cannot distinguish leakage from overfitting or a regime
change, which is exactly why E4 exists. The live row has no IS/OOS split — it is one short
window after both — and its 6/13 is a realised description, not a second estimate of the
same quantity: 13 directional calls (3 BUY, 10 SELL) over 21 HOLDs, mean gross return
**+0.53%** per signal, all 34 horizons matured; the two assets move together, so the
effective sample is closer to nine days than to thirteen signals.

## 5.4 E3 — cost of discipline

| config | gas per signal (median) | lead before entry (blocks, min / median) | cutoff → commit (s, median) | hit rate (IS / OOS) | Δ vs B |
|---|---|---|---|---|---|
| B (LLM plan) | n/a (off-chain) | n/a | n/a | 0.576 / 0.462 | — |
| C (replay) | 0 (recorded, no transaction) | n/a (commit at entry) | 1,200 | 0.576 / 0.462 | **0.000** |
| C (live, I3) | **1,034,185** | **336 / 475** | **3,895** (2,557–5,725) | 6/13 = 0.462 (live) | n/a |

*Source:* `eval/results/replay/summary.json` (`configs[*].cost`, `comparisons`) and
`eval/results/live/summary.json` (`gas`, `commit_before_entry`, `latency_seconds`).

**H2**: B and C share artifacts, so their hit-rate difference is 0 and the anchoring cost
is gas plus latency. Verdict: **supported** for B vs C. The `B vs C` comparison reports
`delta = 0.000` over 104 signals and identical mean forward returns; that is the expected
value, and a non-zero delta would have been an experimental defect (C re-deciding, or the
anchoring path perturbing the run). Every one of C's 104 `signal_id`s equals its B
counterpart (`same_as_b = 104/104`).

Latency is reported in blocks first because that is what L0 checks against the chain's own
clock; wall-clock seconds depend on when the operator sent the transaction. In replay every
commitment is recorded at `entry` (100 blocks after the cutoff), so the block latency is
exactly 100 and the recorded time is 1,200 s.

**Gas, measured live.** The 34 live commitments consumed **35,259,946** Sepolia gas in
total, median **1,034,185** per signal (range 1,034,161–1,132,081) — the `commitSignal`
path is dominated by the event's five `bytes32` words plus storage, and the spread comes
from the one cold-storage first write. The deployment itself cost 6,562,580 and 6,562,568
gas for the two ledgers (`docs/sepolia_deployment.md`), which is a deployment figure, not a
signal figure; on Sepolia both are free, and the numbers are a proxy for mainnet cost, not
a cash figure. Replay's `gas = 0` is a recording artefact and must not be read as
"anchoring is free".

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
3. This measures **detection**, not the *effect* of leakage on returns. H4's second half
   (`L`'s IS performance exceeding `B`'s) is **not measured**: no leaky LLM run was
   produced, and E4 measures the verifier, not the market.

**H4**: violations detected 100% (real bundle); the return effect of leakage is untested.

## 5.6 Threats to validity, in one table

| threat | handling |
|---|---|
| the LLM replay is one model, one prompt, one seed | Qwen2.5-7B-Instruct at temperature 0 with guided JSON, 104 signals per config; no cross-model or cross-prompt replication (cut from the plan), so the level is a property of this setup |
| the live window is 9 days of one frozen rule | 34 signals, 13 directional, WETH/WBTC correlated and BUY/SELL mirroring each other; reported as a description, no significance claim |
| live verification was done by the operator's teammate | the commitments and bundles are public, so anyone can re-run `index`+`verify`; the independent data check in this report is the I5 clean-room run, which used replay bundles |
| A vs B confounded (output contract + PIT) | both were run at 104 signals, but A differs from B in two ways at once and A' was cut, so the decomposition is still missing |
| model non-determinism | fixed model id, temperature 0, prompt hash recorded, guided JSON; only the executor is required to be bit-exact |
| cross-chain block heights | L0 compares timestamps, not heights; the contract's own height checks are inert across chains and the submitter enforces `commit <= entry` on the mainnet head (disclosed in `trust_model.md`) |
| provider differences | replay: recorded chain (`same_capture=true`); C7: headers cross-checked on a second operator, payloads re-fetched on dRPC (same family that captured the data) — disclosed, not claimed as full independence |
| model weights may contain the future | declared outside the audited surface; 2025 Q4 OOS and L are indirect observations only |
| small, cross-correlated sample | day-clustered bootstrap; effective `N` reported where it is known; the regime buckets hold 6–41 signals; no significance claims |
| "verified" depends on manifest availability | availability failures and integrity failures are separate codes and counted separately; the live run needed 18 re-runs, all infrastructure |
| replay commitments land after the entry block | replay and live reported separately; only live supports the strong `commit ≤ entry` claim, and it did: 336–475 blocks of lead |
| the metrics table is committed, not re-derived | stated in every report as `table_source`; re-derivation from raw envelopes is future work |

## 5.7 What the experiments did not establish

* Whether the agent's signals have predictive value. No profitability claim is made;
  all returns are paper-trading, gross of fees and slippage.
* Whether the LLM's underperformance is a property of this model, this prompt or this
  three-week setup. The replay runs one 7B model at temperature 0; no cross-model or
  cross-prompt replication was attempted, so the level (57.6%/46.2%) is not a claim about
  LLM agents in general.
* Whether the volatile-regime decay is stable. It rests on 41 signals in one bucket and
  the OOS return there turns negative; that is a lead, not an estimate.
* Whether any PIT setting could narrow the gap. **H3 was tested and not supported** at
  A-vs-B; whether a different output contract or a calibration arm would change it is
  unknown because A' was cut.
* Whether the reasoning that produced a plan was sound. L2 replays the plan, not the
  model.
* Whether the weights encode the future. Nothing in the pipeline can see this.
* Whether trial deflation is enforced. The on-chain counter makes `N` auditable for
  committed trials (34 used, no gaps); `commitTrial` — the path for trials that produce no
  signal — was never exercised, because the live window's rule plans never fail a model call.
