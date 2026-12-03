# Xinjie Zhang's handoff

This handoff covers Track B (B1–B10), the I3 Sepolia paper-trading run, and report sections R2 and R3. The original Track B handoff was a branch note dated 2026-11-15. This version includes the completed I3 run and the final report drafts.

## Start here

| What you need | Where to look |
|---|---|
| Reproduce the historical data collection | [Backfill procedure and observed throughput](b1_backfill.md) |
| See the dataset hashes, quality checks, and baseline results | [Track B acceptance record](track_b_acceptance.md) |
| Understand the decoded fields and units | [Track B data dictionary](data_dictionary.md) |
| Repeat or inspect the Sepolia run | [Sepolia handoff, daily log, and runbook](sepolia_handoff.md) |
| Find the actual deployment and commitment transactions | [Sepolia deployment record](sepolia_deployment.md) and [published live bundles](https://github.com/arianaxinjie/msbd5017-data/tree/main/live) |
| Cite the final I3 results | [Final live results](../eval/results/live/table.md), [per-signal summary](../eval/results/live/summary.json), and [outcome prices](../eval/results/live/prices.json) |
| Find the report write-ups | [R2 Related Work](../report/R2_related_work.md), [R3 Trust Model](../report/R3_trust_model.md) |

## Track B deliverables

| Task | What I delivered | Code or artifact |
|---|---|---|
| B1 · Historical collection | Collected 54,864 in-sample records and 54,856 out-of-sample records, including warm-up data. Added retries and a supervisor that resumes interrupted runs. | [Fetcher](../data/fetcher.py), [backfill](../scripts/datasets/backfill.py), [resume supervisor](../scripts/datasets/resume_backfill.py) |
| B2 · Content-addressed storage | Stored repeated envelopes once and checked their digests on read. | [Envelope store](../data/cas.py) |
| B3 · Dataset manifests | Exported independently checkable manifests and stable dataset roots. The acceptance record has the full roots and archive checksums. | [Manifest builder](../data/manifest.py), [export command](../scripts/datasets/build_manifest.py) |
| B4 · Point-in-time checks | Checked the cutoff, canonical block headers, finality policy, and whether the records fall within the declared window. | [PIT validation](../data/pit.py) |
| B5 · A second provider | Re-read 25 seeded samples per window through Alchemy. All 50 matched the dRPC backfill byte for byte. | [Cross-check code](../data/crosscheck.py), [command](../scripts/datasets/crosscheck.py) |
| B6 · Decoding and quality | Decoded swaps, liquidity events, pool state, and lending rates. Checked both assets in both windows, and recorded why large local-depth moves can occur. | [Decoder](../data/quality.py), [quality report command](../scripts/datasets/quality_report.py) |
| B7 · Publication | Published two deterministic archives and verified both by downloading them from their public URLs. | [Archive code](../data/publish.py), [publish and verify command](../scripts/datasets/publish.py), [data-v1 release](https://github.com/arianaxinjie/msbd5017-data/releases/tag/data-v1) |
| B8 · Data dictionary | Documented token ordering, units, decoding checks, and observed data-quality cases. | [Data dictionary](data_dictionary.md) |
| B9 · Replay inputs | Created a separate manifest for each cutoff. There are 26 cutoffs per window and 104 asset/cutoff pairs across the two windows. | [Replay selection](../data/replay.py), [replay build command](../scripts/datasets/build_replay.py) |
| B10 · Baselines | Ran six baselines through the shared executor. Selected a rule combination from 48 candidates using the in-sample window, froze it, and reused it in the out-of-sample window. | [Baseline rules](../agent/baselines/__init__.py), [runner](../scripts/datasets/run_baselines.py), [selection script](../scripts/datasets/select_rule_combo.py), [frozen rule](../agent/baselines/rule_combo_v1.json) |

The backfill took about 40.5 hours in total and used about 4.1 million compute units. The original collection plan called for 500-block log pages. The observed provider limits led to 100-block pages for the dRPC backfill and 10-block subpages for the Alchemy cross-check. HTTP 408, TLS failures, redirects, and truncated responses caused repeated interruptions. The backfill retries temporary failures, and the supervisor resumes the saved progress after a temporary exit.

## Reuse the historical outputs

Run the commands in the acceptance record from the repository root. Start with the B7 verification command if you only need to check the published data and root. Both archives contain the exported data, while the raw SQLite databases used by the B9 and B10 CLI commands live under the ignored `runs/` directory. To rerun those commands, restore the SQLite databases or regenerate them with the B1 procedure.

- B9 writes `points.json`, which gives the dataset ID, dataset root, cutoff hash, entry block, and horizon end for each replay point. The data selection can feed the decoder and metrics builder directly.
- Drop an entire log page when it would cross the cutoff. This preserves the original RPC response. Pool snapshots can still be included at the cutoff itself. Keep the forward prices in `outcomes.json` separate from decision inputs.
- The parent archives cover whole historical windows. The per-signal manifests include the metrics table for that signal's cutoff, so their committed roots are different from the parent or `points.json` roots.
- Track B returns the Aave variable borrow rate as a raw ray integer. The metrics code divides by 1e27 once. The observed range across both assets and windows was approximately 0.14%–16.8% APR.
- The local-depth metric tracks active liquidity near the current price. A depth jump or fall can reflect a change in the active range. Check price, tick movement, and Mint/Burn events before assigning a cause.
- Keep the frozen baseline parameters for out-of-sample comparisons. If a later experiment changes the candidate space, use a new search version, record the candidate count, and select using only the in-sample window. Treat the baseline returns as descriptive paper results before fees.

### When to create a new version

| Change | What to regenerate |
|---|---|
| Query version, date window, or log page size | Start a new SQLite database, export new manifests, and publish an archive under a new release tag. |
| Public storage URL only | Update the archive and its published checksum. The storage location is outside the dataset root. |
| Replay selection code, stride, entry delay, lookback, or horizon | Build into a new output directory. The manifest and replay point metadata depend on these inputs. |
| Envelope or metric table in a signal bundle | Rebuild the manifest and use the resulting new root. Existing commitments continue to refer to the original files. |

Use one writer per backfill database. The supervisor uses a lock, and each restarted process reports its own requests and compute units. Sum the segments when reviewing logged totals. Keep local run outputs and RPC credentials outside Git. The second RPC endpoint is passed through `ETH_RPC_URL_2`.

## I3 deployment and live operation

I broadcast the two Sepolia ledger deployments, implemented the daily signal script and submission path, published the live bundles, and operated the nine-day run. The fixed rule generated signals for WETH and WBTC. The daily workflow was as follows.

1. [Generate daily inputs and signals](../scripts/live/live_daily.py). The script builds a metrics table at the cutoff for each asset and includes that table in the signal's manifest.
2. [Publish the daily bundle](../scripts/live/i3_publish_day.sh). The committed manifest URL includes a Git commit SHA so that a later edit cannot replace the files at that URL.
3. [Prepare and submit the commitment](../scripts/live/commit_live.py) with [CastSubmitter](../verifier/submitter.py). The submitter checks the Ethereum mainnet head before sending to Sepolia and saves the observed head, transaction hash, gas used, and selected receipt fields. The send wrapper is [i3_send.sh](../scripts/live/i3_send.sh).
4. Verify the signal against its published files and [build the results](../scripts/live/live_summary.py). The script obtains prices at the designated entry and horizon blocks after finality. Those prices are reserved for evaluation.

The original target was 24 commitments. The run ended on 26 November 2026 after nine days with **34 commitments**, all eventually verified as complete. All 34 horizons had matured in the final table. There were 3 BUY, 10 SELL, and 21 HOLD decisions, with 6 hits among the 13 directional calls. Median gas was 1,034,185, and the observed mainnet head at send time was at least 336 blocks before the planned entry. This is a pre-send observation. The verifier uses timestamps to compare timing across chains.

Thirty signals were verified through public URLs. Four were verified from a checkout pinned to the published SHA during a GitHub raw-service outage. On the final day, the Sepolia RPC returned a receipt before it could serve the block header. I rebuilt the missing record from the mined transaction, checked the exact transaction input, and added a header-read retry. The [daily log](sepolia_handoff.md) records when a retry or alternative retrieval method was used.

## R2 and R3

R2 covers look-ahead bias, trial counting, and approaches to independently checking agent outputs. R3 explains how the data and timing can be verified, the limits of the evidence, and what happened when providers or bundle hosting failed during I3. Both final sections are in `report/`. The earlier draft records the source-verification questions that existed before the final sections were written.
