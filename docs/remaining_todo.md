# Project closing status · delivery ledger

> **The project is closed (deadline 2026-11-29).** All three tracks are merged into main; I3 ran
> live 11-18 to 11-26 with 34 Sepolia commitments, all `complete`; I2 full replay (rule + LLM,
> A/B/C each 104 signals); R1–R5 finalized. This file has moved from "remaining to-do" to a
> **completion ledger** — per-task status, owner and evidence below.
>
> Key results: LLM hit rate IS 57.6% / OOS 46.2% (the weakness is the volatile regime);
> C reuses B 104/104, `V_complete=1.000`; H3 not supported; I3 34 commitments, 6/13 directional
> hits. See `impl_log.md` §5.10, `report/R4_results.md`, `sepolia_handoff.md`.

## 0. One-line status

The code for all three tracks is done; I1 is merged into main and Ye Chuan ran both the rule and
LLM versions; both Sepolia ledgers are deployed (11-17). Zhang Pei's I2/I4/I5/R1/R4 runs and
numbers were finished on 11-17 with no remaining hard blockers; the last C3 item, Etherscan source
verification, passed on 11-28. **I3 went live on 11-18** — the first two signals were committed and
verified end-to-end as `complete`; four signals per day afterwards, ending 11-26 with 34. Per-row
status is in §2 and §4.

## 1. Timeline

| date | milestone |
|---|---|
| 11-15 | B7 datasets published, I1 orchestrator done, rule replay B/C each 104 |
| 11-17 | Both Sepolia ledgers deployed, I2 replay, C7 reproduction, E4 leak injection |
| 11-18 | I3 live run starts (first two signals on-chain) |
| 11-24 | Feature freeze |
| 11-26 | LLM full window A/B/C each 104, I3 reaches 34 commitments |
| 11-28 | Etherscan source verification passes, R1/R4 final numbers, directions 1+4 |
| 11-29 | Deadline |

## 2. Completion ledger (by person)

### Ye Chuan · agent, I1, R5

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Merge `ychuan/i1-orchestrator` into main | ✅ merged (PR #2 → `c7ff78a`) | the cross-line change to `verifier/levels.py` is in main; Zhang Pei to re-check post-merge |
| 2 | Run I1 replay with the rule source (CPU, no GPU) | ✅ done | IS+OOS, 104 signals per config (B/C); C reuses B; see impl_log §5.9 |
| 3 | Run I1 with the LLM source (vLLM + guided JSON), traced | ✅ done | job 782414: real IS data + Qwen2.5-7B, 1 signal, `verdict=complete`; trace under `runs/i1-gpu-demo/` |
| 4 | Hand I1 artifacts to I2 (Zhang Pei) | ✅ no longer needed | Zhang Pei re-ran I1 replay straight from the B7 public datasets on 11-17 (`scripts/pipeline/i1_replay_all.py`), B/C each 104 |
| 5 | Fill R5 numbers (`«TBD»` cells) | ⬜ | waiting on I2/I3 results |
| 6 | A8 expressiveness measurement | ⬜ (cuttable) | optional 3-week item |

### Xinjie Zhang · Track B, I3, R2/R3

See the [English handoff](track_b_handoff.md) for implementation links, reproduction steps, and the final I3 evidence.

| # | Item | Status | Details |
|---|---|---|---|
| 1 | Run I3 daily and submit at least 24 live commitments | Complete · 34 commitments | The first day produced two HOLD signals, with full L1 checks on 2,896 envelopes per signal. From 19 November, the BUY and SELL rules produced four signals per day. The run finished on 26 November. All commitments eventually reached complete. The four bundles on 24 November were read from a checkout at the published SHA. See [the daily log](sepolia_handoff.md). |
| 2 | Include `artifacts/metrics_table.json` in `files[]` | Complete · 26 November | Each signal commitment includes the table calculated for its cutoff. The live tool attaches a separate table for each asset (ebcadfd), and historical replay attaches the table at each selected point. The B7 parent archives contain envelopes across entire windows, so the metrics tables belong in the per-cutoff manifests. |
| 3 | Check the scale of `borrow_rate` | Complete | The decoder returns the Aave ray integer. The metrics code divides by 1e27 once to obtain the annual rate as a fraction. See the [data dictionary](data_dictionary.md) and §4, item 2. |
| 4 | Finalize related work and the trust model | Complete · merged 18 November | The final [R2](../report/R2_related_work.md) and [R3](../report/R3_trust_model.md) cover the checked sources, the cross-chain timing assumptions, local liquidity depth, and the final live results. R2 mentions Aevum, Argus, and NEXUS only as hackathon projects because direct sources describing them were unavailable. |
| 5 | Provide the historical data to the replay workflow | Complete | I1 selected replay points directly from the B7 public datasets. A separate transfer of the local databases was unnecessary. |
| 6 | Produce the live summary and final outcome table | Complete · 27 November | Run `python -m scripts.live_summary --fetch-prices` to generate the files in `eval/results/live/`. Final totals are 34 verified commitments, 34 matured, and 6 hits out of 13 directional calls. Median gas was 1,034,185. The minimum pre-send lead was 336 mainnet blocks, and the median cutoff-to-commit time was 3,895 seconds. Mean directional paper return was +0.53% before fees. The sample is small and correlated. The two final-day BUY signals both hit (WETH +2.81%, WBTC +1.98%). Entry and horizon prices were read from `slot0` after finality and cross-checked against Alchemy. The prices stay outside the decision bundles. |
| 7 | Rotate the Alchemy credential after the final price check | Owner follow-up · status unconfirmed | The final price check finished on 27 November. The credential owner can rotate the key in Alchemy and update their local RPC environment file. |

#### Xinjie Zhang's work log

| Date | Work completed | Evidence |
|---|---|---|
| 11–15 November | Built the Track B historical data pipeline, including resumable backfill, manifests, PIT validation, cross-provider checks, quality reports, and the data dictionary. All 50 sampled records agreed across providers. | [Backfill](b1_backfill.md), [acceptance checks](track_b_acceptance.md), [data dictionary](data_dictionary.md) |
| 15 November | Published the two B7 archives and verified that the public downloads reproduced the original roots. Built point-in-time replay inputs and selected a rule combination from 48 registered candidates, using only the in-sample data before freezing the rule. | [Data release](https://github.com/arianaxinjie/msbd5017-data/releases/tag/data-v1), [frozen rule](../agent/baselines/rule_combo_v1.json) |
| 15 November | Drafted R2 and R3 and prepared the original Track B handoff. Track B merged into main at 4b8bd4b. | [updated handoff](track_b_handoff.md) |
| 16 November | Added the metrics table to live `files[]`, checked the Aave borrow-rate scale, and diagnosed the roughly 54% WETH liquidity-depth fall as an active price range effect. | ebcadfd, a9610f5, [quality findings](track_b_acceptance.md) |
| 17 November | Broadcast both Sepolia ledger deployments. Implemented `CastSubmitter` and `commit_live.py`, with an end-to-end test against a real contract on Anvil. Found the cross-chain block-number comparison issue and handed it over for review. | [Deployment record](sepolia_deployment.md), [submitter code](../verifier/submitter.py), [tests](../tests/test_submitter.py) |
| 18 November | Published and committed the first WETH and WBTC bundles at URLs pinned to a Git commit. Both commitments reached complete with all 2,896 envelopes checked. Corrected the verifier CLI handling of HTTPS bundle URLs and added the SELL rule for subsequent days. | d4e3a12, e66e1c2, [I3 log](sepolia_handoff.md) |
| 18 November | Prepared the daily publication and sending scripts. Checked eight sources for the final R2 and R3 sections and merged the report drafts. | [Publication script](../scripts/live/i3_publish_day.sh), [sending script](../scripts/live/i3_send.sh), [R2](../report/R2_related_work.md), [R3](../report/R3_trust_model.md) |
| 23 November | Addressed interim feedback in R2/R3. Explained input timing, provider limits, cache and retry behavior, the data-source choice, and the scope for future strategy privacy. Updated R3 to 22 commitments. | [R2](../report/R2_related_work.md), [R3](../report/R3_trust_model.md) |
| 24 November | Reached 26 commitments, above the target of 24. GitHub raw returned HTTP 503. Verified that the local checkout matched the published tree at the same SHA and used it to verify all four bundles. | [I3 log, day 7](sepolia_handoff.md) |
| 25 November | Reached 30 commitments. Public URLs worked again after two WBTC manifest downloads were retried. Both SELL calls from the previous day hit, bringing directional hits to 4 out of 9. | [I3 log, day 8](sepolia_handoff.md) |
| 26–27 November | Finished at 34 commitments. Recovered the missing WETH SELL record after a mined transaction's header was temporarily unavailable, checked that its input matched the expected call data, and added a retry and a test. WBTC BUY passed on its fourth verification attempt after transient failures. The two SELL calls from 25 November missed, taking the directional count to 4 out of 11 before the last day matured. The final price check and results table brought the count to 6 out of 13. | 139d696, [I3 log, day 9](sepolia_handoff.md), [final results](../eval/results/live/table.md) |

The work above has been merged into main. The local raw run outputs are separate from the committed summaries.

### Zhang Pei · Track C, I2, I4, I5, R1/R4

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | Sepolia deploy + source verification + address record (C3) | ✅ done (11-28) | Deployed by Xinjie Zhang on 11-17: live `0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17` (block 12153590), replay `0x0302a0224F9347EBc88124453a80EB7898B3aC93` (block 12153592). 11-28: standard JSON submitted to Etherscan and **verified** (source 11,121 chars, solc 0.8.26), Sourcify `exact_match`, Blockscout `Pass - Verified`; see `docs/sepolia_deployment.md` *Source verification*. First smoke commitment 11-18 (Xinjie Zhang) |
| 2 | `forge test` re-run (C2, optional) | ✅ done | `forge test` 21/21 (incl. invariant) before deploy on 11-17; the local solc+EVM 26 equivalent assertions also re-passed |
| 3 | I2 historical replay (≥100 signals/config, IS/OOS separate) | ✅ done | rule baseline 104 (11-17) + **LLM full window A/B/C each 104** (11-26, `impl_log.md` §5.10); C's `V_complete=1.000`, B-vs-C delta 0.000 |
| 4 | I2 sampling decision (`--max-envelopes`) | ✅ decided (11-17) | replay=0 (full, 2,894/signal, in-memory recording); C7 real-data spot check=16/signal, marked `sampled: true` |
| 5 | I4 re-run leak injection on real data | ✅ done (11-17) | real bundle + B7 data: detection 1.000, false-positive 0.000 (`eval/results/leakage/injection.json`) |
| 6 | C7 / I5 clean-machine reproduction + sign-off | ✅ done (11-17) | fresh clone + new venv, 12 signals × 16/2,894 envelopes, Flashbots (headers) + dRPC (re-fetch): 12/12 `complete`, 9.1 min. See `docs/reproduction_report.md` (with the "non-real Sepolia commitment, same physical machine" caveat) |
| 7 | R1 intro / R4 experiments filled with real numbers | ✅ done (11-28 final) | R4 now carries the LLM A/B/C + rule + live numbers, incl. regime stratification, Cohen's h, and the H3 rejection; R1 wording aligned (A ran, A' still missing) |
| 8 | C10 Dashboard | ⬜ (cuttable) | optional; not built |

## 3. Blockers (were)

| # | Blocker | Resolution |
|---|---|---|
| 1 | ~~Sepolia had no private key or test ETH~~ | ✅ deployed both ledgers on 11-17 (Xinjie Zhang), addresses in `docs/sepolia_deployment.md` |
| 2 | ~~I1 branch unmerged~~ | ✅ merged (PR #2 → `c7ff78a`); `verifier/levels.py` for Zhang Pei to re-check post-merge |
| 3 | ~~Backfill location not handed over~~ | ✅ no longer blocking: I1 selects replay points straight from the B7 public datasets (26 cutoffs per window), no B9/backfill needed |

> Deployment environment specifics (a personal cluster, a missing dependency in one env) are each member's own ops choice, not project blockers.

## 4. Cross-line confirmations

| # | Item | Status |
|---|---|---|
| 1 | `signal_id` = `abi.encodePacked` (129 bytes), 5 vectors byte-identical | ✅ confirmed by Track C; Track A `impl_log.md` §8.4 resolvable |
| 2 | `borrow_rate` scale matches A2 (1e27 ray → fraction) | ✅ checked by Xinjie Zhang, awaiting Ye Chuan's confirmation: `data/quality.py` reads word 5 of `getReserveData` (`currentVariableBorrowRate`) → `agent/metrics/base.py` ÷10²⁷ → `SCALE_RATE=9` (0.05 → 50,000,000); B6 measured IS WETH 2.30%–16.81%, WBTC 0.59%–1.57%, OOS WETH 1.83%–2.57%; same unit as `carry_regime` θ∈[0.01, 0.15] |
| 3 | `files[]` must include `artifacts/metrics_table.json` | ✅ every committed dataset includes the table: I1 replay points and the B-line live run (`ebcadfd`) both attach it. Note `signals.json` changed: top-level `dataset_root` became `datasets.<asset>.dataset_root`. The B7 parent archives intentionally have no table (no single cutoff) |
| 8 | L0/contract compared Sepolia block numbers against mainnet block numbers directly (`l0.finalized` fails on real commitments) | ✅ fixed (11-17) | L0 cross-chain now compares timestamps (12 s/block to derive finality and horizon); same-chain still compares heights, detail names the mode. The two cross-chain contract tautologies are written as trust assumptions in `trust_model.md`, checked by the submitter before sending and recorded in the receipt. See `track_c_handover.md` §11.2 |
| 7 | File digest convention: B uses `envelope_hash()`, C uses byte hash | ✅ re-checked (11-17) | both conventions acceptable: both are content digests, `dataset_root` binds whichever the manifest declares; non-envelope files still byte-hash only. No rollback |
| 4 | I2 L1 sampling size written into R4 | ✅ decided (11-17) | replay 2,894/2,894 (`sampled=false`); C7 64/2,894 (`sampled=true`) |
| 5 | I3 start date and daily cadence | Complete | The run started on 18 November after the deployment and submitter were ready. It ran once per UTC day. The first day produced two signals. From 19 November onward, the BUY and SELL rules produced four signals per day across WETH and WBTC. See `sepolia_handoff.md` §8.2 |
| 6 | Replay vs live commitment timing reported separately (R2 risk) | ✅ written into R4 §5.6 / R5 §6.4 |

## 5. Suggested order of work

1. ~~Zhang Pei: Sepolia deploy~~ (✅ 11-17) → Zhang Pei: source verification + sampling decision.
2. Ye Chuan: merge I1 → rule-source real replay → hand over run records.
3. Zhang Pei: run I2 on the records → E1/E2/E3 tables.
4. Xinjie Zhang: started daily I3 operations on 18 November; the first commitments passed verification; the run ended on 26 November with 34 commitments.
5. Ye Chuan + Zhang Pei: fill R5 / R4 numbers; Xinjie Zhang: merged R2 and R3 on 18 November.

## 6. Issues the real I1 run (job 782414) exposed

One real pipeline run on SuperPOD (IS cutoff 18,259,265, 2,894 envelopes, Qwen2.5-7B, verdict
`complete`). The issues below were read out of the artifacts, ordered by whether they blocked I2/I3.

| # | Issue | Evidence | Impact | Owner | Fix |
|---|---|---|---|---|---|
| 1 | `forward_return` not computed | `12_run_record.json` is `null`; the parent dataset runs to 18,908,894 while `horizon_end=18,266,565` | E2 (hit rate / return) cannot run | Ye Chuan | `i1_replay_from_dataset.py` reads entry/horizon-end state samples from the parent, writes `exit/entry−1` into `meta.json` (not the manifest) |
| 2 | `commit_timestamp` missing | `16_run_record_final.json` is `null` | E3 second-level latency unmeasurable (block-level = 100 works) | Ye Chuan | `RecordingSubmitter` receipt carries `timestamp` (`cutoff_ts + 12×(block−cutoff)`) |
| 3 | trialIndex reset to 1 per process | `trial_index=1` (`RecordingSubmitter(start_index=1)`) | DSR's `N` unauditable across runs | Ye Chuan + Zhang Pei | replay uses a persistent counter or derives by `(config, cutoff, asset)`; live uses on-chain `trialIndex` |
| 4 | Failed LLM calls not counted as trials | each call is a trial, but only a successful record increments | `N` understated, deflation optimistic | Zhang Pei + Ye Chuan | replay already has persistent `trials.json` (failures take a number); on-chain `commitTrial` waits for the first live I3 run (contract supports it) |
| 5 | L1 emitted two checks per envelope | `15_verification.json` 833 KB / 5,820 checks; 2,894×2 | a real 55k-envelope window would emit ~110k lines | Zhang Pei | ✅ fixed 11-17: aggregate by failure class, fold successes into one, keep class+count+up-to-3 examples for failures (`track_c_handover.md` §11.3) |
| 6 | `same_capture=true` | `15_verification.json` notes | L1 is not independent evidence | Zhang Pei | ✅ 11-17 C7 clean env used two real providers (Flashbots headers + dRPC re-fetch) on 12 signals; replay still marked `same_capture=true`, reported separately |
| 7 | `confidence` not comparable across templates | result 0.0153 = `|0.025317−0.01| / max(0.01,1)` | reads like "very unsure"; z-score templates' denominator is θ itself | Ye Chuan | change to relative margin `|lhs−rhs|/|rhs|`, or document it as template-internal only |
| 8 | First model call 7.85 s (incl. CUDA-graph capture) | `07_model_response.json` | using it directly for E3 latency overstates | Ye Chuan | warm up before the batch, exclude from stats |
| 9 | θ again equals the default 0.01 (1/1) | `07_model_response.json` | possible threshold anchoring, affects expressiveness | Ye Chuan (analysis) + Zhang Pei (I2) | ✅ answered 11-26: LLM full-window θ spread 0.002–1.72, four templates per window — not default anchoring (`impl_log.md` §5.10; R4 §5.3) |
| 10 | `manifest_uri` is a local `file://` | `11_commit.json` | a third party cannot fetch the dataset from the commitment | Ye Chuan + Xinjie Zhang | ✅ live fixed 11-18: bundles pushed to `arianaxinjie/msbd5017-data` `live/<day>/`, `manifest_uri` uses raw.githubusercontent pinned to a commit SHA |
| 11 | `agent` address is a placeholder | `i1_gpu_demo.verify_run` uses `0xa1…` | on-chain event's agent differs from the real signer | Ye Chuan (I3) | ✅ live fixed 11-18: the event's agent is the signing wallet `0x8703…1471`, fixed throughout |
| 12 | WETH `liquidity_change` fell ~54% over one 3,600-block window | `04_table.json` (window 3,600) | checked WETH at blocks 18,255,665–18,259,265 in `runs/b1/is.sqlite`; depth fell $3.15B → $1.44B; price rose $1,674.8 → $1,725.8 across ~300 ticks; the 82 Mint / 79 Burn events were mostly same-block, little net change | Xinjie Zhang | the price moved out of a concentrated liquidity range; documented in R3 on 22 Nov and coordinated the R5 note; added a B6 diagnostic for the largest depth move |
| 13 | trace bundle/artifact payloads list all 2.9k files | `14_bundle.json` 268 KB, `17_artifacts.json` 558 KB | trace files bloated | Ye Chuan | echo already caps at 6; JSON could hold a summary + a separate manifest file |
| 14 | I1's `dataset_root` ≠ B9 | bundle puts the metrics table in `files[]` | I2 must use I1's manifest, not `points.json` | Xinjie Zhang + Zhang Pei | ✅ kept by design (11-26): the committed root includes the table, B9's root does not; they were never meant to be equal |

**2026-11-15 code review:** before PR #2 a high-effort review found 10 issues, all real and fixed
(window-label validation, C may not re-decide, trial count + timestamp, non-envelope files, one
RPC only, record binding, per-signal failure isolation, unreadable budget check, slurm preflight
missing `--slurm`), each with a regression test — 486 passed.

**2026-11-15 fixed (Ye Chuan):** #1 forward return from the parent dataset; #2 receipt timestamp;
#3 persistent `trials.json` (B's decisions take a trial too); #8 warm-up; #13 file listing separately.
#4 partially: a failed call takes a trial number first, but no on-chain `commitTrial` yet (waits on I3).
**2026-11-26 (Xinjie Zhang).** I3 used fixed rule plans and made no model calls; the chain recorded
all 34 `trialIndex` values consecutively (1–34); the live run did not exercise `commitTrial`.

**Conclusion:** #1–#3 blocking I2 are fixed; of #4–#6, #5/#6 were fixed/verified by Zhang Pei on
11-17, and #4's on-chain part is not exercised by I3 (live does not call the model).

## 7. Optional extensions not done

| Item | Owner | Notes |
|---|---|---|
| A8 expressiveness measurement | Ye Chuan | failure rate of mapping A's signals back to `SignalPlan` |
| A' control arm | Ye Chuan | separates output contract from PIT; cut from the 3-week plan, the report acknowledges the confound |
| C10 Dashboard | Zhang Pei | five-page UI |
| I6 sensitivity & robustness | all | vary horizon / asset / complexity budget |
| `forge test` CI re-run | Zhang Pei | run once on a Foundry machine or CI; the equivalent assertions are done |
| L2 rebuild the metrics table from envelopes | Zhang Pei | stronger than "reuse the committed table"; needs the B-line decoder (not done by 11-17) |
| Direction 1 · integrity ≠ quality statement | Zhang Pei | ✅ 11-28: `verifier/verify.py` adds a fixed statement to every report, `verifier/report.py` prints it at the top, `docs/trust_model.md` states it in the first paragraph |
| Direction 4 · effect size + regime | Zhang Pei | ✅ 11-28: `eval/stats.py::effect_size` (hit delta + Cohen's h + per-day CI), `eval/regime.py` (market-state stratification, thresholds matching `scripts/pipeline/agent_rigor.py`), `quality_delta` with `cohens_h`; tests `tests/test_eval_rigor.py`; numbers into R4 §5.3 |
| Direction 3 · ZK | Zhang Pei | ⬜ design only (`docs/improvement_plan.md` direction 3); the minimal POC is not built; recommend future work |
| pre "④ verification" slide | Zhang Pei | ✅ 11-28: `docs/verification_slides_2min.md` (two pages + 2-minute English script + backup Q&A) |
