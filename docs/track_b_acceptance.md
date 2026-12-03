# Track B acceptance results

The full in-sample (IS) and out-of-sample (OOS) backfills finished on 15 November 2026. B3, B5, B6, B7, B9 and B10 were run on those datasets. The depth diagnostic was added on 22 November. Local databases and run outputs are under the Git-ignored `runs/` directory. Run the commands below from the repository root.

## B3. Export the dataset manifests

```sh
.venv/bin/python -m scripts.build_manifest runs/b1/is.sqlite runs/b1/is-dataset-v1 \
  --dataset-id weth-wbtc-is-v1 --storage file:./runs/b1/is-dataset-v1 --query-version queries/b1-raw/1
```

For OOS, replace `is` with `oos` in the paths and dataset ID.

| Dataset | Files | Block range | `dataset_root` |
|---|---:|---|---|
| `weth-wbtc-is-v1` | 54,864 | 18,223,165–18,908,894 | `0x154d1344015a45be25d96686cffa78520c0620fb52730c147eb75b28a982857e` |
| `weth-wbtc-oos-v1` | 54,856 | 23,450,444–24,136,052 | `0xbb5659d01647e4e1e64347a6c34aab7643ffb3459df26bf4b9ba8873dba757bb` |

The exports kept the pilot's `queries/b1-raw/1` query version. If the version changes, export into a new versioned directory. The manifest starts with a local `storage` path. Publishing replaces it with the public URL without changing the dataset root.

## B5. Check a sample against a second RPC provider

`scripts/datasets/crosscheck.py` samples 25 records in each window with seed 5017, split roughly evenly between log pages and contract calls. It reissues the requests through Alchemy using 10-block log pages and compares block headers, consensus fields and RPC responses. It reports `match`, `format` (such as letter case or non-consensus fields), `value` or `unavailable`. These statuses distinguish disagreements and availability problems from confirmed tampering.

Set `ETH_RPC_URL_2` to the secondary endpoint in the environment. The endpoint URL is omitted from the output.

```sh
mkdir -p runs/b5
.venv/bin/python -m scripts.crosscheck runs/b1/is.sqlite runs/b1/oos.sqlite \
  --provider alchemy --log-page 10 > runs/b5/crosscheck.json
```

| Window | Sample size | Match | Format | Value | Unavailable |
|---|---:|---:|---:|---:|---:|
| IS | 25 | 25 | 0 | 0 | 0 |
| OOS | 25 | 25 | 0 | 0 | 0 |

All 50 sampled records matched byte for byte. The saved output is `runs/b5/crosscheck.json`.

## B6. Decode the full dataset and check data quality

`scripts/datasets/quality_report.py` decodes both assets for each window. It checks for a snapshot every 100 blocks, alignment between borrowing rates and snapshots, valid prices, price changes of at most 20% between samples, nonzero active liquidity, borrow APR strictly between 0% and 100%, and positive Swap amounts within the window. All four window and asset combinations passed. The saved output is `runs/b6/quality-report.json`.

```sh
mkdir -p runs/b6
.venv/bin/python -m scripts.quality_report runs/b1/is.sqlite runs/b1/oos.sqlite \
  > runs/b6/quality-report.json
```

| Window and asset | Snapshots | Swaps (buy / sell) | Mint / Burn / zero-amount Burn | Price range | Largest one-sample price change | Borrow APR |
|---|---:|---|---|---|---:|---|
| IS WETH | 6,858 | 220,781 / 246,702 | 8,784 / 8,409 / 1,281 | 1,523.96–2,440.22 | 3.76% | 2.30%–16.81% |
| IS WBTC | 6,858 | 4,900 / 4,023 | 447 / 461 / 126 | 26,159–44,464 | 5.06% | 0.59%–1.57% |
| OOS WETH | 6,857 | 255,361 / 276,616 | 10,143 / 8,063 / 3,638 | 2,661.52–4,747.17 | 12.85% | 1.83%–2.57% |
| OOS WBTC | 6,857 | 18,014 / 16,083 | 3,565 / 2,063 / 2,785 | 81,538–125,906 | 7.73% | 0.14%–0.46% |

Uniswap V3 rejects zero-liquidity mints. The zero-amount events are `Burn(0)` calls that account for fees without changing a position's liquidity. The decoder keeps them as recorded. The `liquidity_change` metric uses pool state from `liquidity()`.

The largest OOS WETH price drop between two samples was 12.85%, at block 23,550,144 on 10 October 2025 at 21:55 UTC. WBTC fell 7.73% at the same time during a broader liquidation event. Around that date, OOS WETH active depth reached about US$49.9 billion, compared with a median of about US$150 million. The depth metric estimates liquidity around the current tick, where liquidity providers had concentrated their positions.

### Read depth changes alongside price changes

On 22 November, the quality report started recording the largest change in depth between adjacent samples (`max_depth_move`, calculated as `|after / before - 1|`) and the price and tick changes at that step. The report treats this as a diagnostic. All four maximum changes were increases with small price moves, associated with just-in-time liquidity added within a block.

| Window and asset | Largest depth change | Block | Price change at the same step | Tick change |
|---|---:|---:|---:|---:|
| IS WETH | +755% | 18,736,465 | −0.15% | +15 |
| IS WBTC | +160% | 18,778,365 | +0.39% | +38 |
| OOS WETH | +23,874% | 23,564,044 | +0.26% | −26 |
| OOS WBTC | +397% | 23,635,744 | −0.41% | −42 |

In another IS WETH example, between blocks 18,258,365 and 18,258,665, the price moved out of a concentrated liquidity range. Local depth fell about 54%, from US$2.79 billion to US$1.28 billion. The price rose about 3%, from US$1,674.79 to US$1,725.85, and the tick moved from 202,085 to 201,785. The decoded data reflects how local depth responds to the current price. The quality report was regenerated with the new fields and the existing values were preserved.

The decoder keeps Aave's raw `borrow_rate` in ray units. The metrics function divides it by `1e27` once. The full dataset's borrow APR range of roughly 0.14%–16.8% was consistent with that scale.

## B7. Publish and verify the datasets

The project repository was private when these archives were published. The artifacts went into the public [data-v1 release](https://github.com/arianaxinjie/msbd5017-data/releases/tag/data-v1) of `arianaxinjie/msbd5017-data`. Each published manifest uses its archive URL as `storage` and keeps the B3 root.

| Dataset | Public download | Size | Archive SHA-256 |
|---|---|---:|---|
| IS | [weth-wbtc-is-v1.tar.gz](https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz) | 78 MB | `0x072597b30c26d61b82d39b5164bb2ceee3b2499c1168d0510697f93d7e12bb72` |
| OOS | [weth-wbtc-oos-v1.tar.gz](https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-oos-v1.tar.gz) | 87 MB | `0x06dc9ff27118a5862cfd9566b275291edc79f74ad02a5a89cebd4e6679372f13` |

`data/publish.py` sorts archive members and zeroes timestamps to produce identical archives for the same inputs. The verifier downloads and extracts the archive, recomputes every envelope hash, checks the member list against the manifest and recomputes the dataset root. An interrupted download returns exit code 2. An integrity failure returns exit code 1.

Build the IS archive locally with the public URL that will be written into its manifest.

```sh
.venv/bin/python -m scripts.publish package runs/b1/is-dataset-v1 \
  runs/b7/public/weth-wbtc-is-v1.tar.gz \
  --storage https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz
```

Verify the released archive from its URL.

```sh
.venv/bin/python -m scripts.publish verify \
  https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz \
  --root 0x154d1344015a45be25d96686cffa78520c0620fb52730c147eb75b28a982857e
```

Repeat with the OOS URL and the OOS `dataset_root` from B3. On 15 November, both downloads passed verification without a GitHub login and reproduced the B3 roots.

## B9. Build a dataset for each replay cutoff

The schedule in plan §D.4 uses two cutoffs per week per asset, one cutoff every 25,200 blocks. Each cutoff has 36,100 blocks of prior history for metric warm-up, as in I3. Entry is 100 blocks after the cutoff, and the evaluation horizon is 7,200 blocks from entry.

`data/replay.py` and `scripts/datasets/build_replay.py` give each cutoff its own manifest. Snapshots at the cutoff can be used. The 100-block log page starting at that cutoff extends beyond it and is excluded in full, leaving the original responses intact. The entry and horizon-end prices are stored separately in `outcomes.json` for scoring.

```sh
.venv/bin/python -m scripts.build_replay is runs/b1/is.sqlite runs/b1/is-dataset-v1 runs/b9/is
```

| Window | Cutoffs | Signals per configuration | Files per manifest | Output |
|---|---:|---:|---:|---|
| IS | 26 | 52 | 2,894 | `runs/b9/is/` |
| OOS | 26 | 52 | 2,894 | `runs/b9/oos/` |

The two windows contain 104 signals per configuration. For OOS, use `oos` as the first argument and in all three paths.

## B10. Run the baselines

The five fixed baselines in `agent/baselines/` implement plan §D.3.

- Always long.
- Random direction with a fixed seed for each asset and cutoff block.
- Moving-average crossover using 3,600- and 7,200-block windows of `spot_price`.
- Net-flow momentum with `net_flow_z` outside the range −1 to +1.
- Direction of the change in liquidity.

Each baseline uses the same `SignalPlan` format and `execute()` function, with a metrics table built from data through the cutoff. Two-sided baselines use two one-sided plans. The record includes the plan that produced the decision. The runner verifies the dataset root for every cutoff and uses forward prices only to score the decision.

```sh
.venv/bin/python -m scripts.run_baselines runs/b1/is.sqlite runs/b9/is
.venv/bin/python -m scripts.run_baselines runs/b1/oos.sqlite runs/b9/oos
```

Each command writes `baselines.json` in its replay directory.

| Baseline | IS hit rate | IS mean signed return | OOS hit rate | OOS mean signed return |
|---|---:|---:|---:|---:|
| Always long | 50.0% | +0.46% | 40.4% | −1.06% |
| Random | 51.9% | −0.13% | 57.7% | +0.87% |
| Moving-average crossover | 51.9% | +0.33% | 59.6% | +0.57% |
| Net-flow momentum (about 45% HOLD) | 65.5% | +1.02% | 57.1% | −0.31% |
| Liquidity change | 57.7% | +0.31% | 53.8% | −0.34% |
| Rule combination (selected on IS, about 70% HOLD) | 73.3% | +1.84% | 66.7% | +1.01% |

These are gross paper returns before fees. There were 52 signals per window. Hit rates and signed returns use only directional decisions, giving smaller samples for net-flow momentum and the rule combination. The results serve as comparisons and have wide confidence intervals.

### How the rule combination was selected

`agent/baselines/rule_combo.py` specified the search space before examining the results. It combined one of four primary signals (`price_momentum` at 3,600 or 7,200 blocks, `net_flow_z` at 3,600 blocks, or `liquidity_change` at 3,600 blocks), one of three thresholds, a 12-hour `volume_z` confirmation greater than 0 or 1, and a trend-following or contrarian direction. This yielded **48 trials**. The selector ran on IS data only, required at least 15 directional trades and ranked eligible candidates by mean signed return, then hit rate, then candidate ID. Of the 48 trials, 26 qualified.

- The selected trend-following rule used `price_momentum@7200 > 0.005` and `volume_z@3600 > 1`. On IS it made 15 directional trades, with a 73.3% hit rate and +1.84% mean signed return.
- The parameters are frozen in `agent/baselines/rule_combo_v1.json`. The selector refuses to overwrite an existing frozen file or to select on OOS data.
- All 48 trial results are in `runs/b9/is/rule_combo_trials.json`. Eligible trials had a median IS return of −0.40%, and trend-following and contrarian candidates formed mirrored pairs.
- With the same frozen parameters on OOS, the rule made 18 trades, with a 66.7% hit rate and +1.01% mean signed return.

The IS winner reflects selection from 48 trials. Compare OOS results or account for all 48 trials when applying a Deflated Sharpe Ratio adjustment.

## Follow-up from the original acceptance run

At the time of acceptance, Track C still needed to confirm the query version and the live run depended on a Sepolia ledger deployment. The published manifests and replay code use `queries/b1-raw/1`. The [Sepolia handoff](sepolia_handoff.md) records the deployment and the completed I3 run.
