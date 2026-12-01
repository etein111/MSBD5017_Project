# B1 Ethereum backfill and throughput

## Data collected

The backfill collects Swap, Mint and Burn logs from two Uniswap V3 pools on Ethereum mainnet. It also reads each pool's `slot0` and `liquidity` state and the corresponding Aave V3 reserve every 100 blocks. Both windows include a 28,800-block warm-up. Start and end blocks are inclusive.

| Window | Start block | End block |
|---|---:|---:|
| In-sample (IS), 2023 Q4 | 18,223,165 | 18,908,894 |
| Out-of-sample (OOS), 2025 Q4 | 23,450,444 | 24,136,052 |

Log pages start at the first block of the window. Each pool produces one `DataEnvelope` per page, including empty pages. Rate-limited requests are retried with the same parameters. SQLite saves records in query order. Rerun the same command to resume at the first missing query. Use a separate SQLite file if you change the block range or page size.

## 11 November 2026 probe

Public dRPC returned historical contract state at the start of both windows. Log queries with 10- and 100-block pages worked for both pools. The 500-block probe returned HTTP 400 in both windows.

The 300-block IS run wrote 24 envelopes in 28.66 seconds. It made 6 log requests, 18 contract-state requests, 6 block-header requests and 1 chain-ID request, or about 1.08 requests per second. Applying Alchemy's published rates to the dRPC request counts gives an estimate of 948 compute units (CU). Check the Alchemy dashboard for actual account usage. [Alchemy compute unit rates](https://www.alchemy.com/docs/reference/compute-unit-costs)

At the measured dRPC speed, the two full windows were projected to take about 35 hours with 100-block pages, at roughly 137,000 requests and 4.33 million CU. Alchemy's Ethereum free tier documented a 10-block log page limit at the time of the probe. At that page size, the same windows were projected to require approximately 507,000 requests and 21.61 million CU. The projections exclude retries. [Alchemy log query limits](https://www.alchemy.com/docs/chains/ethereum/ethereum-api-endpoints/eth-get-logs)

## Run or resume a backfill

Set `ETH_RPC_URL` to an archive endpoint. The commands below use dRPC with 100-block pages. Pass only the public provider name to `--provider`. After a successful Alchemy free-tier probe, use `--page-size 10` with a separate SQLite file. The B9 replay builder expects the 100-block backfill layout.

Run from the repository root.

```sh
.venv/bin/python -m scripts.backfill probe --provider drpc
.venv/bin/python -m scripts.backfill is --provider drpc --page-size 100 --output runs/b1/is.sqlite
.venv/bin/python -m scripts.backfill oos --provider drpc --page-size 100 --output runs/b1/oos.sqlite
```

For a smoke test, add `--blocks 300` and use a separate output path. The full IS window is the roughly 90-day throughput check. Running OOS afterward covers both planned quarters. The CLI reports request attempts, successes, elapsed time and estimated CU for the current process. Add the summaries from all process runs to obtain totals for a resumed window.

The dRPC supervisor below uses the public endpoint with 100-block pages, resumes after `EX_TEMPFAIL` and uses a lock to prevent a second supervisor from writing the same databases. Run one writer per database.

```sh
.venv/bin/python -m scripts.resume_backfill
```

## 15 November 2026 full backfill

Both windows finished with the expected record counts. The supervisor resumed after temporary public dRPC failures, including TLS record-layer errors, truncated responses and HTTP 308 or 408 responses. The table totals the process summaries in `runs/b1/backfill.log`.

| Window | Records | Process runs | Total time | Request attempts (logs / calls / headers) | Request success rate | Estimated CU |
|---|---:|---:|---:|---|---:|---:|
| IS | 54,864 | 13 | 22.0 h | 13,724 / 41,177 / 13,741 | 99.9% | 2,168,862 |
| OOS | 54,856 | 8 | 18.5 h | 13,731 / 33,044 / 12,369 | 99.9% | 1,930,384 |

The OOS log recorded fewer contract-call attempts than the IS log. Resumed runs skipped queries already in SQLite and benefited from more block-header cache hits. The combined estimate was about 4.10 million CU, compared with the 4.33 million CU projection for 100-block pages.

The [Track B acceptance record](track_b_acceptance.md) gives the published dataset roots, cross-provider check, quality results and replay commands.
