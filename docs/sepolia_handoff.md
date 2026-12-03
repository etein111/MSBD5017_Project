# Sepolia deployment and I3 operations handoff

This handoff covers deployment, the submitter, and the I3 paper-trading run. The [deployment record](sepolia_deployment.md) contains the full transaction tables and verification commands.

## 1. Final status

Zhang Xinjie deployed both C3 `SignalLedger` instances on Sepolia on 2026-11-17 using the existing contract and deployment script. The deployment parameters were checked on chain, and the I3 submitter was implemented and tested. The first two commitments went through on 2026-11-18.

I3 ran from **2026-11-18 to 2026-11-26** and produced **34 commitments, all `complete`**. After the last outcome window finalized on 2026-11-27, all 34 outcomes were available and **6 of 13 directional signals** were correct. See the [final results table](../eval/results/live/table.md). The shared deployment record on `origin/main` confirms that both contracts passed Etherscan source verification on 2026-11-28.

## 2. Ledger addresses

| Purpose | `requireCommitBeforeEntry` | Address | Deployment block | Run |
|---|---|---|---|---|
| Live ledger | `true` | [`0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17`](https://sepolia.etherscan.io/address/0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17) | `12153590` | I3 live run (Zhang Xinjie) |
| Replay ledger | `false` | [`0x0302a0224F9347EBc88124453a80EB7898B3aC93`](https://sepolia.etherscan.io/address/0x0302a0224F9347EBc88124453a80EB7898B3aC93) | `12153592` | I2 replay (Zhang Pei) |

- Network is Sepolia, chain ID `11155111`. Both ledgers were deployed with `minHorizon=100` and `maxHorizon=216000`.
- The deployer was `0x8703Add845987738A745817f286a387105Bc1471`, a dedicated test wallet.
- Match the address and ledger mode to the run. The submitter checks the mode before sending. Cross-chain timing is handled as described in §7.
- For `verifier.cli index`, use the deployment blocks in the table. The block printed by the deployment script came from the simulation and is two blocks earlier.

## 3. Deployment checks

- Before deployment, `forge test` passed 21 of 21 tests, including invariants. Both deployments were dry-run.
- After deployment, both transaction receipts reported success. A direct `cast call` read back both horizon parameters and the expected live or replay mode. Both addresses had 4,107 bytes of deployed code.
- The Foundry records in [`contracts/broadcast/Deploy.s.sol/11155111/`](../contracts/broadcast/Deploy.s.sol/11155111/) contain transaction and receipt information. The deployment check confirmed they contain no private keys.

## 4. Resolution of the original handoff items

| Item | Resolution |
|---|---|
| Sepolia submitter | Completed on 2026-11-17. See §6. |
| Cross-chain block-number comparison | Zhang Pei updated L0 to use timestamps across chains on 2026-11-17. See §7 and [Track C handoff §11.2](track_c_handover.md). |
| First on-chain smoke test | Completed on 2026-11-18. See §8.1. |
| Public source verification | An Etherscan API key was the remaining dependency at the original handoff. The shared deployment record on `origin/main` reports that both addresses were verified on 2026-11-28. |
| RPC setup for I3 | Public dRPC supplied data, with a cache for resuming fetches. Alchemy supplied the Ethereum mainnet head before submission and an independent data source for verification. See §8.3. |

## 5. Wallet and signing

- The deployer stored the private key in a local file outside the repository.
- Approximately 0.0495 Sepolia ETH remained after deployment. The first two live receipts used 1,132,081 and 1,034,161 gas, respectively.
- The on-chain `agent` for I3 was the signer below. The contract counts `trialIndex` separately for each agent address, so the run used the same signer throughout.

  `0x8703…1471`（这也解决了 `remaining_todo.md` §6 第 11 条"agent 地址是占位符"的问题）。

## 6. Sepolia submitter

| File | What it does |
|---|---|
| [`verifier/submitter.py`](../verifier/submitter.py) | `CastSubmitter` implements the `LedgerSubmitter` protocol. It uses `cast send --data <calldata>` to sign and submit the bytes produced by `ChainCommit.calldata()`, waits for the receipt, and reads `trialIndex` from the `SignalCommitted` event. |
| [`scripts/live/commit_live.py`](../scripts/live/commit_live.py) | Reads `runs/i3/<day>/signals.json`, uses each bundle to reconstruct the 11 commitment arguments with the same `build_chain_commit` function used by the replay, then saves the commitment details under `commitment` in `signals.json`. |
| [`tests/test_submitter.py`](../tests/test_submitter.py) | The initial implementation had 11 tests, including deployment of the actual contract bytecode to local Anvil and an end-to-end test from `live_daily` output to `commit_live`. Header retry coverage was added after day 9. |

The submitter rejects a contract address in the wrong mode, a mainnet head that has reached `entry - entry_margin` (default margin of 10 blocks), or a `signal_id` already on chain. It also rejects a reverted transaction, a receipt that does not contain exactly one expected `SignalCommitted` event from the ledger, or an event with the wrong signal ID or agent. The key is passed only to `cast` and is replaced with `<redacted>` in errors.

This was the minimal command sequence used at the 2026-11-17 handoff. The run later used the scripts and provider setup in §8.3. The URL placeholder is replaced by the published, commit-pinned manifest base.

```bash
source ~/.msbd5017/sepolia_deployer.env
python -m scripts.live_daily --provider alchemy
python -m scripts.commit_live "runs/i3/$DAY" --manifest-uri-base "$MANIFEST_BASE"
```

`--dry-run` prints the arguments without sending. The default `live_daily --entry-delay` is 300 blocks (about one hour), so the deadline includes the time taken to fetch data and publish the bundle. On 2026-11-17 the read-only Sepolia check found both ledger modes and resolved the signing address to `0x8703…1471`. The first actual commitment followed on 2026-11-18.

## 7. Cross-chain block numbers

I found the following issue while writing the submitter. The data and entry blocks are on Ethereum mainnet, which was near 26.43 million blocks at the time. The commitments are on Sepolia, which was near 12.15 million blocks. The original check compared the two chains' heights directly.

| Original check | Consequence under I3 block heights |
|---|---|
| `commitSignal` compared Sepolia `block.number` with the mainnet `entryBlock`. | The Sepolia height was lower regardless of when the transaction landed. The live-mode `COMMITTED_AFTER_ENTRY` check did not establish that the commitment preceded entry. |
| `commitSignal` compared Sepolia `block.number` with the mainnet `horizonEndBlock`. | The Sepolia height was also lower than the mainnet horizon end. |
| L0 `l0.finalized` subtracted the mainnet cutoff block from the Sepolia commitment block. | The negative result would cause `NOT_FINALIZED` for genuine commitments. |
| L0 `l0.commit_before_horizon` checked the Sepolia commitment height against the mainnet horizon end. | The check passed regardless of elapsed time under those heights. |

`l0.cutoff_before_commit` already used timestamps. Demo and replay tests simulated commitments at mainnet heights, which masked the mismatch. As of the 2026-11-17 fix, cross-chain L0 uses timestamps and converts the relevant spans using an assumed 12 seconds per block. The submitter independently checks the mainnet head just before sending and records it as `mainnet_head_before_send` for later audit. That check establishes when the send was attempted relative to the entry block. The Sepolia receipt supplies the transaction inclusion timestamp.

## 8. I3 live paper-trading run

### 8.1 First commitments (2026-11-18)

| Item | Evidence |
|---|---|
| Local run directory | `runs/i3/2026-11-18/` (outside the tracked repository) |
| Mainnet cutoff / entry / horizon end | `26441100` / `26441952` / `26449152` |
| Signals | One `trend_follow` BUY rule for each of WETH and WBTC, with θ = 0.01. Both were HOLD because 12-hour momentum did not exceed 1%. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/15a5d9ed125bfe6dbac22d93acb02503fe51c020/live/2026-11-18/bundles/<ASSET>-0-trend_follow/manifest.json` |
| Commitment transactions | WETH [`0xb917a833…`](https://sepolia.etherscan.io/tx/0xb917a833c336c30667ef507930dcc339b98320d30c532fe956ab72d34525c0d0), Sepolia block 12161096, trial 1. WBTC [`0xb3aabd90…`](https://sepolia.etherscan.io/tx/0xb3aabd90bf5f44668b9d0dba80b7b63e5e44839b874130ee762490340b1f7418), Sepolia block 12161098, trial 2. |
| Mainnet head before send | `26441573`, 379 blocks before entry, about 76 minutes |
| Gas | 1,132,081 for WETH and 1,034,161 for WBTC. Sepolia gas cost about 21 wei per unit, and the wallet retained about 0.0495 Sepolia ETH. |
| End-to-end verification | Both `complete` on L0–L3. L1 re-fetched 2,896 of 2,896 envelopes per signal from Alchemy and dRPC (`independent=true`). Each run took about 37 minutes and used the public bundle URL. This was the first on-chain check of the cross-chain L0 timestamp path. |

The [deployment record](sepolia_deployment.md#first-commitment-smoke-test) has the full table and reproduction commands. The run started two days after the planned 2026-11-16 start because deployment and the submitter were required first.

I also fixed an HTTPS bundle issue in `verifier.cli verify --bundle`. Parsing the argument as a `Path` changed `https://` to `https:/`, preventing retrieval of public bundles. C7 used a local directory, so it did not encounter that path. The CLI now passes the URL as a string to `Bundle.open`. The regression test is `test_verify_keeps_an_https_bundle_url_intact`.

### 8.2 Signal rules from 2026-11-19

- I added a SELL rule to `RULE_PLANS` in `scripts/live/live_daily.py` using `{"template_id": "trend_follow", "direction": "SELL", "theta": "0.01"}`. It mirrors the original BUY rule and triggers when 12-hour momentum falls below −1%.
- One rule across two assets would have yielded 24 signals over 2026-11-18 to 2026-11-29, meeting the `plan.md` target only if every day succeeded. Two rules produced four signals a day from day 2.
- The Track B `rule_combo_v1` baseline combines momentum and volume z-score conditions and is not a planner template, so it could not be inserted directly as a `SignalPlan`.
- The day 1 run kept the original code and `processing_code_hash`. The two rules are distinguishable by `plan_hash`. I2's historical replay used a different rule source in `scripts/pipeline/i1_replay_all.py`, so its 104 signals and E1–E4 results were unaffected. The existing `tests/test_live_daily.py` assertions use the number of assets and rules.
- On 2026-11-18, I decided to keep fixed rules through the end of I3, including from 2026-11-24, because daily model runs were not scheduled and would add another dependency near the end. The I1 end-to-end run had one LLM-produced signal at that point. The fixed-rule I3 results measure the pipeline in paper trading.

### 8.2a Day 2 (2026-11-19)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26447200` / `26447982` / `26455182` |
| Signals | WETH BUY triggered at +1.90% 12-hour momentum, the first non-HOLD. WETH SELL and both WBTC rules were HOLD. WBTC momentum was +0.43%. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/c4bfc0f1aa086e3cf35634c9a74982442a3dee7a/live/2026-11-19/bundles/` |
| Commitments | Sepolia blocks 12166773–12166776, trials 3–6 |
| Mainnet head before send | `26447412`, 570 blocks before entry |
| Verification | All four `complete` from public bundles, with full L1 re-fetch of 2,896 of 2,896 using Alchemy and dRPC. About 48 minutes per signal. |

This brought the cumulative total to six commitments. The public Sepolia RPC (publicnode) had pruned logs near deployment block `12153590`, so indexing from deployment failed with `pruned history unavailable`. I switched to indexing only the day's commitment blocks using `block` in `commit_live.out.json`. The [deployment record](sepolia_deployment.md) includes the command.

### 8.2b Day 3 (2026-11-20)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26453200` / `26454034` / `26461234` |
| Signals | WETH SELL at −3.93% 12-hour momentum and WBTC SELL at −3.46%, the first two live SELLs. Both BUY rules were HOLD. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/0f278c4c17daf8416112d432e84125f345d04fd2/live/2026-11-20/bundles/` |
| Commitments | Sepolia blocks 12172784–12172787, trials 7–10 |
| Mainnet head before send | `26453650`, 384 blocks before entry |
| Verification | All four `complete` with the same settings as day 2. |

Cumulative total was 10 commitments (1 BUY, 2 SELL and 7 HOLD).

### 8.2c Day 4 (2026-11-21)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26461000` / `26461799` / `26468999` |
| Signals | WETH SELL at −6.02% 12-hour momentum and WBTC SELL at −5.86%. Both BUY rules were HOLD. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/3ae42100551ce0312a04e4a037ac8a4582ac87ab/live/2026-11-21/bundles/` |
| Commitments | Sepolia blocks 12179813–12179818, trials 11–14 |
| Mainnet head before send | `26461319`, 480 blocks before entry |
| Verification | All four `complete` with the same settings as day 2. |

Cumulative total was 14 commitments (1 BUY, 4 SELL and 9 HOLD). Two concurrent verification runs failed after 1 hour 44 minutes with `DATA_UNAVAILABLE`. In total, 39 envelope requests returned `503`, mostly from dRPC and some from Alchemy. These responses indicated a provider availability problem. All four signals passed on the first sequential run, taking 37–64 minutes each. Run verification one signal at a time.

### 8.2d Day 5 (2026-11-22)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26467900` / `26468711` / `26475911` |
| Signals | WETH SELL at −1.74% 12-hour momentum and WBTC SELL at −1.67%. Both BUY rules were HOLD. This was the third consecutive day both SELL rules triggered. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/2e2cf0d464894097615e803bb2c6db5f99d78b39/live/2026-11-22/bundles/` |
| Commitments | Sepolia blocks 12186545–12186548, trials 15–18 |
| Mainnet head before send | `26468371`, 340 blocks before entry |
| Verification | All four `complete` with the same settings as day 2. Sequential runs took 37–45 minutes, with no `503`. |

Cumulative total was 18 commitments (1 BUY, 6 SELL and 11 HOLD). WBTC BUY failed with `MISSING_MANIFEST` on its first three attempts and passed on the fourth. As on 2026-11-20, the TLS connection to `raw.githubusercontent.com` broke with `record layer failure`. The remote and local manifest SHA-256 values matched. Failed logs were retained as `verify/WBTC-0-trend_follow.try{1,2,3}.log`.

### 8.2e Day 6 (2026-11-23)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26475300` / `26476043` / `26483243` |
| Signals | All four were HOLD, the first day without a directional signal. WETH momentum was +0.77% and WBTC was +0.89%, below the 1% trigger. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/32c755efc4c5302f08a558efdfa93c3723e9c874/live/2026-11-23/bundles/` |
| Commitments | Sepolia blocks 12193448–12193451, trials 19–22 |
| Mainnet head before send | `26475524`, 519 blocks before entry |
| Verification | All four `complete` on the first attempt with the same settings as day 2. Sequential runs took 33–35 minutes, with neither `503` nor `MISSING_MANIFEST`. |

Cumulative total was 22 commitments (1 BUY, 6 SELL and 15 HOLD). Both SELL signals from 2026-11-22 had reached the end of their prediction windows and missed (WETH +4.50%, WBTC +4.65%). The interim directional hit count was 2 of 7.

### 8.2f Day 7 (2026-11-24)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26482400` / `26483151` / `26490351` |
| Signals | WETH SELL at −4.95% 12-hour momentum and WBTC SELL at −4.74%. Both BUY rules were HOLD. |
| Public bundle location | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/fc65393614dab96ae5d9b9d6a51b10cc2e2cc89e/live/2026-11-24/bundles/` |
| Commitments | Sepolia blocks 12200416–12200419, trials 23–26 |
| Mainnet head before send | `26482750`, 401 blocks before entry |
| Verification | All four `complete` using a local checkout pinned to the published commit SHA. |

Cumulative total was 26 commitments (1 BUY, 8 SELL and 17 HOLD), exceeding the target of at least 24. The four HOLDs from 2026-11-23 matured (WETH −1.33%, WBTC −1.64%). The interim directional hit count remained 2 of 7.

The first three sequential runs from public URLs failed with `MISSING_MANIFEST` after 52–59 minutes. GitHub returned `HTTP 503` for 5 envelopes for WETH BUY, 66 for WETH SELL, and 52 for WBTC BUY, each out of 2,896. L0 passed in all three cases. Individual downloads later returned `200` and matched the local bytes. A 300-file spot check through the same Shadowrocket TUN proxy using a shared US VPS exit also returned `200` on all requests, while the sustained downloads had failed after roughly 50 minutes. The WBTC SELL attempt stopped when the proxy reloaded and left no report. Failed logs were retained as `verify/*.try1.log`.

To finish the checks, I opened a `git worktree` pinned to commit `fc653936…` of `msbd5017-data` at `publish/verify-2026-11-24` and passed the local path to `--bundle`. The tree hash for `live/2026-11-24/bundles` was `393b62ca…`, matching the GitHub contents API at that commit. Its files also matched `runs/i3/2026-11-24/bundles`. L0 still checked Sepolia, and L1 re-fetched 2,896 of 2,896 envelopes using Alchemy and dRPC with `independent=true`. All four passed on the first local run, in 19, 18, 18 and 18 minutes. The preceding day took 33–35 minutes per run from public URLs. The day 7 results establish that files at the committed SHA matched the on-chain commitment. Earlier runs independently demonstrated retrieval from public URLs.

### 8.2g Day 8 (2026-11-25)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26489400` / `26490177` / `26497377` |
| Signals | WETH SELL at −1.99% 12-hour momentum and WBTC SELL at −1.92%. Both BUY rules were HOLD. This was the second consecutive day both SELL rules triggered. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/bb4eecfe83b9755b29d3c74c4443c7314c670791/live/2026-11-25/bundles/` |
| Commitments | Sepolia blocks 12207086–12207089, trials 27–30 |
| Mainnet head before send | `26489665`, 512 blocks before entry |
| Verification | All four `complete` from public URLs with the same settings as day 2. Sequential runs took 37–40 minutes. |

Cumulative total was 30 commitments (1 BUY, 10 SELL and 19 HOLD). Both SELL signals from 2026-11-24 matured and hit (WETH −2.44%, WBTC −2.46%). The interim directional hit count was 4 of 9.

Both WBTC signals initially failed with `MISSING_MANIFEST` within one second because `manifest.json` did not download from `raw.githubusercontent.com`. Neither attempt reached L0. Manual downloads returned `200` and the hashes matched the local manifests. Both then passed on the first retry using the same public URLs. Failed logs were retained as `verify/WBTC-*.try1.log`.

An earlier startup passed an empty value to `--rpc-data-a` and all four commands exited during argument validation (`missing a chain source`). Those exits are excluded from the verification attempts and the startup logs were deleted. The commands were restarted with absolute paths and a check that `ETH_RPC_URL` was set.

### 8.2h Day 9 (2026-11-26)

| Item | Evidence |
|---|---|
| Mainnet cutoff / entry / horizon end | `26497300` / `26498053` / `26505253` |
| Signals | Both BUY rules triggered. WETH 12-hour momentum was +2.32% and WBTC was +3.01%. Both SELL rules were HOLD. |
| Public bundles | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/6463cd40fb0a4260e671d3f0bc0a1d8d50dd5144/live/2026-11-26/bundles/` |
| Commitments | Sepolia blocks 12214739–12214740 and 12214764–12214765, trials 31–34 |
| Mainnet head before send | `26497560`, 493 blocks before entry |
| Verification | All four `complete` from public URLs with the same settings as day 2. Sequential runs for both WETH signals and WBTC SELL passed on the first attempt (40, 42 and 40 minutes). WBTC BUY passed on attempt 4 (38 minutes). |

Cumulative total was 34 commitments (3 BUY, 10 SELL and 21 HOLD). The SELL signals from 2026-11-25 matured and missed (WETH +2.54%, WBTC +3.05%). The interim directional hit count was 4 of 11. I fetched the four newly matured prices from dRPC and checked each against Alchemy.

**Submission failure and recovery.** The first `--send` invocation stopped after two transactions. `cast send` returned a receipt for WETH SELL (block `12214740`), but publicnode returned `null` for its header. The submitter raised `DataUnavailable` before writing the record. WETH BUY (trial 31) had been saved locally. WETH SELL (trial 32) was on chain (`isSignalIdUsed` was true), and the WBTC pair had not been sent.

I reconstructed WETH SELL from its successful receipt (`status=1`) and its single `SignalCommitted` event. The signal ID and agent matched, and the transaction input matched the calldata built by `commit_live` byte for byte. The send-time mainnet head had not been recorded. For the recovered record I used `26497563`, the last mainnet block before the Sepolia block timestamp. This is an upper bound on the head at send time, so the 490-block lead is a lower bound. The pre-recovery summary remains in `signals.partial-crash.json`. I added header retrieval retries with a budget of 10 attempts and a three-second delay. The second `--send` skipped both WETH signals and sent the WBTC pair. `commit_live.out.json` combines the two invocations, and `commit_live.out.send2.json` retains the second invocation's output.

**WBTC BUY verification.** Three availability failures preceded the successful run:

1. A dRPC `eth_call` returned `408` during the full re-fetch, yielding `DATA_UNAVAILABLE` after 45 minutes.
2. GitHub failed to deliver 1,546 envelope files and Alchemy returned `503` on 38 requests, yielding `MISSING_MANIFEST` after 90 minutes.
3. The run missed 2,516 files and a data source returned `Connection refused`, yielding `MISSING_MANIFEST` after 3 hours 8 minutes. The local network or proxy appeared to have dropped.

Files cited as missing later downloaded successfully and their SHA-256 values matched the local copies. Once Alchemy, dRPC, publicnode, and GitHub raw responded normally, the fourth attempt passed in 38 minutes from the same public URL. Failed logs were retained as `verify/WBTC-0-trend_follow.try{1,2,3}.log`.

### 8.3 Daily runbook

I ended I3 on 2026-11-26 after 9 days and 34 commitments (2 + 8 × 4), above the acceptance target of 24. The planned batches for 2026-11-27 and 2026-11-28 would have raised the total to 42 with eight more signals using the same rules and assets. The final horizon ended at mainnet block `26505253`. After it finalized on 2026-11-27, I ran `live_summary --fetch-prices` to finish the [results table](../eval/results/live/table.md). All 34 signals had matured and 6 of 13 directional signals hit, including both BUYs from 2026-11-26. Alchemy confirmed the four additional prices.

This was the daily workflow. The publish step updates the public data repository, and the explicit `--send` step sends testnet transactions. These are historical operator commands for rerunning a new paper-trading batch.

```bash
# 1. Fetch data and generate signals. Repeat runs reuse the cached responses.
ETH_RPC_URL=https://eth.drpc.org .venv/bin/python -m scripts.live_daily \
    --provider drpc --entry-delay 600

# 2. Publish the bundle and take the reported commit-pinned base URL.
zsh scripts/live/i3_publish_day.sh "$DAY"

# 3. Preview the commitment arguments, then send.
zsh scripts/live/i3_send.sh "$DAY" "$MANIFEST_BASE"           # dry run
zsh scripts/live/i3_send.sh "$DAY" "$MANIFEST_BASE" --send

# 4. Verify signals sequentially, then update the summary for newly matured prices.
.venv/bin/python -m scripts.live_summary --fetch-prices
```

- **Entry timing.** The entry is the mainnet head at the start of `live_daily` plus `--entry-delay`. Fetching consumes some of that time, so I used 600 blocks (about two hours) instead of the default 300. The submitter refuses to send when the mainnet head reaches `entry - 10` under the default margin. The publish and send steps normally had about 1.5 hours after generation. If a batch misses the deadline, verify that no signal from it has already been committed before setting the expired local run aside and generating a replacement.
- **Capture and cache.** I used public dRPC for data capture. The first day took about two hours to issue 2,896 requests from an empty cache. `runs/i3/cache.sqlite` keys cached responses by provider and query on a fixed 100-block grid. Subsequent days fetched roughly 7,200 additional blocks, about 580 requests. Switching providers prevents reuse of the existing responses.
- **Alchemy.** The free tier accepted at most 10 blocks per `eth_getLogs` call at the time, which would have required ten times as many log requests as the 100-block capture configuration. The local `~/.msbd5017/mainnet_rpc.env` supplied the Alchemy endpoint for reading the mainnet head before submission and for verification. This configuration was stored separately from the signer credentials.
- **Published bundles.** `i3_publish_day.sh` put files under `live/<day>/bundles/` in the [public data repository](https://github.com/arianaxinjie/msbd5017-data) and printed a `raw.githubusercontent.com/.../<commit SHA>/live` base. The manifest URI used that exact commit instead of a moving branch name. This addressed [the local manifest URI issue](remaining_todo.md) in §6, item 10. The [deployment record](sepolia_deployment.md) includes the indexing and verification commands used in step 4.
- **Operator terminal.** I ran the publishing and signing commands in my own terminal. `i3_send.sh` reads `~/.msbd5017/sepolia_deployer.env` and passes the signer key to `cast`. At the time, tool permissions blocked access to this file and had blocked a push to the public data repository.
- **Day 1 recovery.** Public dRPC disconnected four times (`OSError after 4 attempts`). A rerun reused the cached responses. It also read a new mainnet head, moving entry later. The script expects at most one completed `signals.json` for a UTC date. An interrupted directory without that file can be set aside before regenerating.
