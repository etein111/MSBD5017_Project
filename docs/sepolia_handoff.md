# Sepolia 部署交接说明（2026-11-17）

> 给张沛、叶川。完整记录（命令、链上核对、复现方式）在
> [`docs/sepolia_deployment.md`](sepolia_deployment.md)，本文只说**部署了什么、
> 谁用哪个地址、接下来还缺什么**。

## 1. 一句话

C3 的两份 `SignalLedger` 已经在 Sepolia 上部署，参数已从链上读回核对。真实链上
提交器也已写好并测试（`verifier/submitter.py` + `scripts/commit_live.py`，见 §6）。
I3 实盘**合约与提交这两环都不再阻塞**。11-17 写时还剩首笔冒烟承诺、源码验证、主网 RPC 与
§7 的跨链区块号问题；现在只剩源码验证（缺 Etherscan key，见 §4）。**I3 实盘 11-18 ~ 11-26，
共 34 个承诺，全部 `complete`**（§8）。

由张歆洁代为部署（张沛的部署脚本与合约，未改动任何源码），目的是解开 I3 实盘的锁。

## 2. 地址（引用时只用这里的值）

| 用途 | `requireCommitBeforeEntry` | 地址 | 部署区块 | 谁用 |
|---|---|---|---|---|
| **live ledger** | `true` | [`0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17`](https://sepolia.etherscan.io/address/0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17) | `12153590` | I3 实盘（张歆洁） |
| **replay ledger** | `false` | [`0x0302a0224F9347EBc88124453a80EB7898B3aC93`](https://sepolia.etherscan.io/address/0x0302a0224F9347EBc88124453a80EB7898B3aC93) | `12153592` | I2 回放（张沛） |

- 链：Sepolia，chain id `11155111`；构造参数 `minHorizon=100`、`maxHorizon=216000`。
- 部署者：`0x8703Add845987738A745817f286a387105Bc1471`（一次性测试钱包）。
- **两个地址不要混用**：回放信号去 live ledger 验会报 `COMMITTED_AFTER_ENTRY`。
- `verifier.cli index` 的 `--deploy-block` 用上表的区块。脚本日志里打印的 `block`
  是模拟时的区块（早 2 个块），不要用那个。

## 3. 已经做了的检查

- 部署前：`forge test` 21/21 通过（含 invariant），两份都先 dry-run。
- 部署后：两笔交易 receipt 都是 success；直接 `cast call` 读回
  `minHorizon=100`、`maxHorizon=216000`，live 为 `true`、replay 为 `false`；
  两份合约代码均为 4107 字节。
- Foundry 的部署记录已提交到 `contracts/broadcast/Deploy.s.sol/11155111/`
  （只有交易与回执，已确认不含私钥）。

## 4. 还没做的（按优先级）

| # | 事项 | 建议负责 | 说明 |
|---|---|---|---|
| 1 | ~~真实链上提交器~~ | — | ✅ 11-17 已完成，见 §6 |
| 2 | ~~跨链区块号比较~~（§7） | — | ✅ 11-17 张沛已修：跨链时 L0 改比时间戳（`track_c_handover.md` §11.2）|
| 2b | ~~首笔冒烟承诺~~ | — | ✅ 11-18 已完成，见 §8.1 |
| 3 | Etherscan 源码验证 | 张沛 | 需要 Etherscan API key；命令已写在 `sepolia_deployment.md` 的 *Still to do*。不影响合约使用，只影响别人在浏览器上看源码 |
| 4 | ~~实盘 RPC~~ | — | ✅ 抓数据用公共 dRPC（缓存续抓）；Alchemy key 存在 `~/.msbd5017/mainnet_rpc.env`，用于发送前查 head 与验证。见 §8.3 |

## 5. 钱包与签名

- 私钥只存在部署者本机仓库外的文件里，**不在仓库、不在任何文档**。
- 剩余约 0.0495 Sepolia ETH，足够两周实盘的每日承诺（每笔约几十万 gas）。
- 实盘谁签名需要定：如果仍用这个钱包，链上事件里的 `agent` 就是
  `0x8703…1471`（这也解决了 `remaining_todo.md` §6 第 11 条"agent 地址是占位符"的问题）。
  注意合约的 `trialIndex` 是**按 agent 地址**计数的，实盘全程应固定用同一个签名地址。

## 6. 链上提交器（11-17 新增）

| 文件 | 作用 |
|---|---|
| `verifier/submitter.py` | `CastSubmitter`：实现 `LedgerSubmitter` 协议。用 `cast send --data <calldata>` 签名发送（calldata 就是 `ChainCommit.calldata()` 的字节），等回执，从 `SignalCommitted` 事件里读 `trialIndex` |
| `scripts/commit_live.py` | 读 `runs/i3/<day>/signals.json`，逐条从 bundle 重建 11 个参数（`build_chain_commit`，与回放同一函数），发送，并把回执写回 `signals.json` 的 `commitment` 字段 |
| `tests/test_submitter.py` | 11 条测试，含**在本地 anvil 上部署真实合约字节码并提交**、以及 `live_daily` 产物 → `commit_live` 的端到端 |

它会**拒绝**的情况：
- 地址上的合约模式不对（live 提交器连到 replay ledger，或反过来）；
- 主网 head 已经到了 entry block（减去 `--entry-margin`，默认 10）——见 §7；
- 该 `signal_id` 链上已存在（重跑安全，不会重复提交）；
- 交易 revert、回执里没有恰好一条本合约的 `SignalCommitted`、事件里的 signal_id 或 agent 不对。

私钥只传给 `cast`，报错信息里会被替换成 `<redacted>`（有测试）。

每日用法：

```bash
source ~/.msbd5017/sepolia_deployer.env          # PRIVATE_KEY, ETH_RPC_URL(主网)
python -m scripts.live_daily --provider alchemy   # 生成 runs/i3/<day>/
python -m scripts.commit_live runs/i3/<day> --manifest-uri-base https://<公开地址>
```

`--dry-run` 只打印参数不发送。live_daily 默认 `--entry-delay 300`（约 1 小时），
两条命令之间要在这个时间内跑完。

已对真实 Sepolia 做过只读检查：提交器能正确识别两份合约的模式，签名地址解析为
`0x8703…1471`。**还没有发过任何真实承诺。**

## 7. 需要张沛判断：跨链区块号比较

写提交器时发现：数据在**主网**（现在约 2,643 万块），承诺在 **Sepolia**（约 1,215 万块），
但下面几处把两条链的区块号直接比较：

| 位置 | 比较 | 实盘时的结果 |
|---|---|---|
| 合约 `commitSignal` | `block.number(Sepolia) <= entryBlock(主网)` | **永远成立**，live 模式的 `COMMITTED_AFTER_ENTRY` 检查不起作用 |
| 合约 `commitSignal` | `block.number(Sepolia) < horizonEndBlock(主网)` | 永远成立，同上 |
| `verifier/levels.py` L0 `l0.finalized` | `committed_at_block(Sepolia) − cutoff(主网) >= finality_depth` | **结果为负，真实承诺会被判 `NOT_FINALIZED`** |
| `verifier/levels.py` L0 `l0.commit_before_horizon` | `committed_at_block(Sepolia) < horizon_end(主网)` | 永远成立 |

`l0.cutoff_before_commit` 用的是时间戳，这一条是对的。

demo/回放里 commit 区块是按主网高度模拟的，所以测试都过；真实 Sepolia 承诺会在
`l0.finalized` 失败。建议改成按**时间戳**比较（用主网 entry/horizon 区块的时间戳和 Sepolia
承诺区块的时间戳），合约那两条在报告里注明"跨链时由链下验证器按时间戳检查"。
提交器这边已经在发送前用主网 head 做了真正的 `commit ≤ entry` 检查，并把发送前的主网
head 记在回执里（`mainnet_head_before_send`），供事后审计。

## 8. I3 实盘运行（11-18 ~ 11-26，张歆洁）

> 给张沛、叶川。本节说明实盘**怎么每天跑**、**11-19 起改了什么**，以及**对你们有没有影响**（没有）。

### 8.1 首笔承诺（11-18）

| 项 | 值 |
|---|---|
| 运行目录 | `runs/i3/2026-11-18/`（本机，不进仓库） |
| cutoff / entry / horizon_end（主网） | `26441100` / `26441952` / `26449152` |
| 信号 | 2 个，WETH、WBTC 各一条 `trend_follow` BUY θ=0.01，**两条都是 HOLD**（12h 动量未超过 1%） |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/15a5d9ed125bfe6dbac22d93acb02503fe51c020/live/2026-11-18/bundles/<资产>-0-trend_follow/manifest.json` |
| 承诺交易 | WETH [`0xb917a833…`](https://sepolia.etherscan.io/tx/0xb917a833c336c30667ef507930dcc339b98320d30c532fe956ab72d34525c0d0)（块 12161096，trial 1）；WBTC [`0xb3aabd90…`](https://sepolia.etherscan.io/tx/0xb3aabd90bf5f44668b9d0dba80b7b63e5e44839b874130ee762490340b1f7418)（块 12161098，trial 2） |
| 发送前主网 head | `26441573`，距 entry 379 块（约 76 分钟） |
| gas | 1,132,081 / 1,034,161；Sepolia gas 价约 21 wei，花费可忽略，钱包仍有 0.0495 ETH |
| 端到端验证 | ✅ **两条都是 `complete`**（L0–L3 全过）。用公开 bundle 验证，L1 全量重取 2,896/2,896 envelope（Alchemy + dRPC，`independent=true`），每条约 37 分钟。这是第一笔真实跨链承诺走通 L0 的时间戳路径 |

完整表格与复现命令见 `sepolia_deployment.md` 的 *First commitment*。

**顺带修了验证器 CLI 的一个 bug：** `verifier.cli verify --bundle` 原来按 `Path` 解析，`https://` 会被吞成 `https:/`，所以任何公开 URL 上的 bundle 都验不了（C7 用的是本地目录，没碰到）。`verifier/cli.py` 改为按字符串传入，`Bundle.open` 本来就支持 https；加了回归测试 `test_verify_keeps_an_https_bundle_url_intact`（不带修复时失败）。

起始日比计划（11-16）晚两天：要等合约部署（11-17）和提交器写好。

### 8.2 改动：`RULE_PLANS` 加一条 `trend_follow` SELL（11-19 起生效）

- **改了什么**：`scripts/live_daily.py` 的 `RULE_PLANS` 从 1 条变成 2 条，新加
  `{"template_id": "trend_follow", "direction": "SELL", "theta": "0.01"}`。
  和原来的 BUY 规则用同一模板、同一阈值，只是方向相反（12h 动量 < −1% 时 SELL）。
- **为什么**：1 条规则 × 2 个资产 = 每天 2 个信号，11-18 到 11-29 共 12 天刚好 24 个，
  漏一天就达不到 `plan.md` 的 ≥ 24 目标。改后每天 4 个，余量足够。
- **为什么没用 B 线的 `rule_combo_v1`**：它是两条件组合（动量 + 成交量 z），
  不是 planner 模板，无法直接变成 `SignalPlan`。
- **从哪天生效**：11-19 的 run。11-18 的数据集已经按旧代码算了 `processing_code_hash`，
  所以当天不改。报告里实盘信号按 `plan_hash` 区分两条规则即可。
- **对其他人的影响**：**无**。`RULE_PLANS` 只被 `live_daily.py` 用；I2 回放
  （`scripts/i1_replay_all.py`）有自己的 rule 源，已有的 104 个信号和 E1–E4 数字不变。
  `tests/test_live_daily.py` 按 `资产数 × 规则数` 断言，不需要改。
- **决定：11-24 不切到 LLM 生成计划**（11-18 定）。`plan.md` 原计划 11-24 起切换，但这需要每天跑一次模型，
  目前没有安排，而且会在实盘最后几天加一个可能出错的环节。实盘全程用固定 rule plan，报告写明
  「实盘全部是 rule-plan 信号，验证的是管线，不构成 LLM agent 的实盘证据」；LLM 端到端只有 I1 的 1 个信号。

### 8.2a 第二天（11-19）：4 个承诺，全部 `complete`

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26447200` / `26447982` / `26455182` |
| 信号 | 4 个：WETH BUY 规则 → **BUY**（12h 动量 +1.90%，实盘第一个非 HOLD），其余 3 个 HOLD（WETH SELL；WBTC 动量 +0.43%，BUY/SELL 都未触发） |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/c4bfc0f1aa086e3cf35634c9a74982442a3dee7a/live/2026-11-19/bundles/` |
| 承诺交易 | Sepolia 块 12166773–12166776，trial 3–6，详见 `sepolia_deployment.md` 的 *I3 day 2* |
| 发送前主网 head | `26447412`，距 entry 570 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，公开 bundle，L1 全量 2,896/2,896，Alchemy + dRPC，每条约 48 分钟 |

累计实盘承诺 6 个（11-18 两个，11-19 四个）。

**验证时 `index` 的改动**：公共 Sepolia RPC（publicnode）已裁掉部署块 12153590 附近的旧日志，
从部署块开始索引会报 `pruned history unavailable`。改为只索引当天承诺所在的块
（从 `commit_live.out.json` 取 `block`），命令见 `sepolia_deployment.md`。

### 8.2b 第三天（11-20）：4 个承诺，全部 `complete`

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26453200` / `26454034` / `26461234` |
| 信号 | 4 个：两条 SELL 规则都触发 → **WETH SELL**（12h 动量 −3.93%）、**WBTC SELL**（−3.46%），实盘第一批 SELL；两条 BUY 规则 HOLD |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/0f278c4c17daf8416112d432e84125f345d04fd2/live/2026-11-20/bundles/` |
| 承诺交易 | Sepolia 块 12172784–12172787，trial 7–10，详见 `sepolia_deployment.md` 的 *I3 day 3* |
| 发送前主网 head | `26453650`，距 entry 384 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，设置同 11-19 |

累计实盘承诺 10 个（trial 1–10）：BUY 1、SELL 2、HOLD 7。

### 8.2c 第四天（11-21）：4 个承诺，全部 `complete`

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26461000` / `26461799` / `26468999` |
| 信号 | 4 个：两条 SELL 规则再次触发 → **WETH SELL**（12h 动量 −6.02%）、**WBTC SELL**（−5.86%）；两条 BUY 规则 HOLD |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/3ae42100551ce0312a04e4a037ac8a4582ac87ab/live/2026-11-21/bundles/` |
| 承诺交易 | Sepolia 块 12179813–12179818，trial 11–14，详见 `sepolia_deployment.md` 的 *I3 day 4* |
| 发送前主网 head | `26461319`，距 entry 480 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，设置同 11-19 |

累计实盘承诺 14 个（trial 1–14）：BUY 1、SELL 4、HOLD 9。

**验证要一条一条跑。** 这天先并行跑了两条，1 小时 44 分后都以 `DATA_UNAVAILABLE` 失败：
39 个 envelope 请求拿到 `503`（多数是 dRPC，少数 Alchemy），是 provider 限流，不是数据不一致。
改成串行后每条一次通过（37–64 分钟）。

### 8.2d 第五天（11-22）：4 个承诺，全部 `complete`

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26467900` / `26468711` / `26475911` |
| 信号 | 4 个：两条 SELL 规则连续第三天触发 → **WETH SELL**（12h 动量 −1.74%）、**WBTC SELL**（−1.67%）；两条 BUY 规则 HOLD |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/2e2cf0d464894097615e803bb2c6db5f99d78b39/live/2026-11-22/bundles/` |
| 承诺交易 | Sepolia 块 12186545–12186548，trial 15–18，详见 `sepolia_deployment.md` 的 *I3 day 5* |
| 发送前主网 head | `26468371`，距 entry 340 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，设置同 11-19，串行跑（37–45 分钟），没有 `503` |

累计实盘承诺 18 个（trial 1–18）：BUY 1、SELL 6、HOLD 11。

WBTC BUY 前 3 次都在读 manifest 时报 `MISSING_MANIFEST`，第 4 次才通过。原因和 11-20 一样：
连接 raw.githubusercontent.com 时 SSL 断开（`record layer failure`）；远程 manifest 与本地
文件 SHA-256 一致，不是数据问题。失败日志保留为 `verify/WBTC-0-trend_follow.try{1,2,3}.log`。

### 8.2e 第六天（11-23）：4 个承诺，全部 `complete`

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26475300` / `26476043` / `26483243` |
| 信号 | 4 个，**全部 HOLD**：WETH 12h 动量 +0.77%、WBTC +0.89%，BUY/SELL 规则都未超过 1%。实盘第一天没有方向信号 |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/32c755efc4c5302f08a558efdfa93c3723e9c874/live/2026-11-23/bundles/` |
| 承诺交易 | Sepolia 块 12193448–12193451，trial 19–22，详见 `sepolia_deployment.md` 的 *I3 day 6* |
| 发送前主网 head | `26475524`，距 entry 519 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，设置同 11-19，串行跑（33–35 分钟），每条第一次就通过，没有 `503` 也没有 `MISSING_MANIFEST` |

累计实盘承诺 22 个（trial 1–22）：BUY 1、SELL 6、HOLD 15。11-22 的两个 SELL 已到期，都没命中
（WETH +4.50%、WBTC +4.65%），已到期的方向信号命中 2/7（`eval/results/live/table.md`）。

### 8.2f 第七天（11-24）：4 个承诺，全部 `complete`（bundle 从固定 SHA 的本地检出读取）

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26482400` / `26483151` / `26490351` |
| 信号 | 4 个：两条 SELL 规则再次触发 → **WETH SELL**（12h 动量 −4.95%）、**WBTC SELL**（−4.74%）；两条 BUY 规则 HOLD |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/fc65393614dab96ae5d9b9d6a51b10cc2e2cc89e/live/2026-11-24/bundles/` |
| 承诺交易 | Sepolia 块 12200416–12200419，trial 23–26，详见 `sepolia_deployment.md` 的 *I3 day 7* |
| 发送前主网 head | `26482750`，距 entry 401 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，但 bundle 从固定 SHA 的本地检出读取，不是从公开 URL 下载（见下） |

累计实盘承诺 26 个（trial 1–26）：BUY 1、SELL 8、HOLD 17，**已超过 ≥ 24 的目标**。11-23 的 4 个
HOLD 已到期（WETH −1.33%、WBTC −1.64%），已到期的方向信号仍是 2/7。

**公开 URL 验证三条都失败了。** 前三条照常从公开 bundle 串行验证，都在 52–59 分钟后以
`MISSING_MANIFEST` 失败：raw.githubusercontent.com 对 2,896 个 envelope 文件中的 5 个（WETH BUY）、
66 个（WETH SELL）、52 个（WBTC BUY）返回 `HTTP 503`。L0 都通过了。这些文件并不缺：事后单独
下载都是 `200`，和本地逐字节一致。流量走的是本机代理（Shadowrocket，TUN 模式，美国共享 VPS
出口）；通过同一代理抽查 300 个文件全部 `200`，要连续抓约 50 分钟才会出现。WBTC SELL 那次在
代理重载时被打断，没有报告。失败日志保留为 `verify/*.try1.log`。

**改为从固定 SHA 的本地检出验证。** 在 `msbd5017-data` 用 `git worktree` 检出 `fc653936…`
（`publish/verify-2026-11-24`），`--bundle` 传本地路径。这份检出就是 GitHub 提供的内容：
`live/2026-11-24/bundles` 的 git tree hash 是 `393b62ca…`，与 GitHub contents API 在该 SHA 下返回的
一致，且与 `runs/i3/2026-11-24/bundles` 逐文件相同。其余设置不变：L0 查 Sepolia，L1 从 Alchemy +
dRPC 全量重抓 2,896/2,896，`independent=true`。4 条各一次通过（19、18、18、18 分钟，11-23 走 URL
要 33–35 分钟，差的就是 GitHub 下载）。所以今天证明的是"承诺的 SHA 下的 bundle 与链上一致"；
"第三方能从公开 URL 下到它"由前 6 天证明，今天没有。

### 8.2g 第八天（11-25）：4 个承诺，全部 `complete`（回到公开 URL 验证）

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26489400` / `26490177` / `26497377` |
| 信号 | 4 个：两条 SELL 规则连续第二天触发 → **WETH SELL**（12h 动量 −1.99%）、**WBTC SELL**（−1.92%）；两条 BUY 规则 HOLD |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/bb4eecfe83b9755b29d3c74c4443c7314c670791/live/2026-11-25/bundles/` |
| 承诺交易 | Sepolia 块 12207086–12207089，trial 27–30，详见 `sepolia_deployment.md` 的 *I3 day 8* |
| 发送前主网 head | `26489665`，距 entry 512 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，公开 bundle，设置同 11-19，串行跑（37–40 分钟） |

累计实盘承诺 30 个（trial 1–30）：BUY 1、SELL 10、HOLD 19。11-24 的两个 SELL 已到期，**都命中**
（WETH −2.44%、WBTC −2.46%），已到期的方向信号命中 4/9。

**WBTC 两条第一次都在 1 秒内以 `MISSING_MANIFEST` 失败**：从 raw.githubusercontent.com 下载
`manifest.json` 失败，L0 都没走到。随后手动下载两个 manifest 都是 `200`，SHA-256 与本地一致；
用同一 URL 重跑都一次通过。失败日志保留为 `verify/WBTC-*.try1.log`。和 11-24 不同，今天 4 条的
bundle 都是从公开 URL 读的。

另外，第一次启动验证时脚本里 `--rpc-data-a` 拿到的是空值，4 条都在参数检查就退出（`missing a
chain source`），没有读任何数据；这不算验证尝试，日志已删，改用绝对路径并在启动前检查
`ETH_RPC_URL` 非空后重跑。

### 8.2h 第九天（11-26）：4 个承诺，全部 `complete`（提交器中途崩溃一次，WBTC BUY 第 4 次验证才通过）

| 项 | 值 |
|---|---|
| cutoff / entry / horizon_end（主网） | `26497300` / `26498053` / `26505253` |
| 信号 | 4 个：两条 BUY 规则自 11-18 后第一次触发 → **WETH BUY**（12h 动量 +2.32%）、**WBTC BUY**（+3.01%）；两条 SELL 规则 HOLD |
| 公开 bundle | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/6463cd40fb0a4260e671d3f0bc0a1d8d50dd5144/live/2026-11-26/bundles/` |
| 承诺交易 | Sepolia 块 12214739–12214740、12214764–12214765，trial 31–34，详见 `sepolia_deployment.md` 的 *I3 day 9* |
| 发送前主网 head | `26497560`，距 entry 493 块 |
| 端到端验证 | ✅ **4 条都是 `complete`**，公开 bundle，设置同 11-19，串行跑；WETH 两条与 WBTC SELL 一次通过（40、42、40 分钟），WBTC BUY 第 4 次通过（38 分钟） |

累计实盘承诺 34 个（trial 1–34）：BUY 3、SELL 10、HOLD 21。11-25 的两个 SELL 到期都**没命中**
（WETH +2.54%、WBTC +3.05%），已到期的方向信号命中 4/11。新到期的 4 个价格用 dRPC 取、
Alchemy 逐个核对一致。

**第一次 `--send` 发完两笔后崩溃。** `cast send` 拿到了 WETH SELL 的 receipt（块 `12214740`），
但提交器随后向 publicnode 查这个块的 header 时拿到 `null`，抛出 `DataUnavailable`，记录没写盘。
链上查：WETH BUY（trial 31）已落盘；WETH SELL（trial 32）已上链（`isSignalIdUsed` = true）但没有
本地记录，WBTC 两条未发。WETH SELL 的记录从链上重建：receipt `status=1`，恰好一条
`SignalCommitted`，signal id 与 agent 一致，交易 input 与 `commit_live` 为该信号构造的 calldata
逐字节相同。它的 `mainnet_head_before_send` 当时没记下，重建时填 `26497563`（Sepolia 出块时间戳
之前最后一个主网块），是上界，所以 490 块的提前量是下界。崩溃前的 `signals.json` 留作
`signals.partial-crash.json`。**已修：** `CastSubmitter` 读 header 改为重试（10 次 × 3 s）。
第二次 `--send` 跳过两条 WETH、只发两条 WBTC；`commit_live.out.json` 合并了两次发送，第二次的
原始输出是 `commit_live.out.send2.json`。

**WBTC BUY 三次验证失败，都不是不一致：** ① 全量重抓完成后 dRPC 对一个 `eth_call` 回 `408`
→ `DATA_UNAVAILABLE`（45 分钟）；② raw.githubusercontent.com 有 1,546 个 envelope 文件没下到、
Alchemy 38 次 `503` → `MISSING_MANIFEST`（90 分钟）；③ 2,516 个文件没下到、数据源
`Connection refused` → `MISSING_MANIFEST`（3 小时 8 分），像是本机网络/代理断了，而不是哪一家
服务。报告里点名缺失的文件事后都能下载，SHA-256 与本地一致。确认 Alchemy、dRPC、publicnode、
GitHub raw 都正常响应后，第 4 次仍从同一公开 URL 跑，**通过**（38 分钟）。失败日志保留为
`verify/WBTC-0-trend_follow.try{1,2,3}.log`。

### 8.3 每日流程

**实盘 11-26 结束（11-26 晚决定）。** 原计划跑到 11-28（11-18 ~ 11-28 共 11 天、42 个信号）；
实际 11-18 ~ 11-26 共 9 天、34 个信号（2 + 8 × 4），已超过 ≥ 24 的验收线，再跑两天只多 8 个
同规则同资产的信号，不改变结论。最后一批 horizon 结束于主网块 `26505253`，11-27 finalized 后跑第 4 步的
`live_summary --fetch-prices` 生成了最终表：34 个全部到期，方向性 13 个中 6 个命中（11-26 的两个
BUY 均命中），4 个新价格经 Alchemy 核对一致。以下流程保留作复现参考。

两个包装脚本在 `scripts/` 里：`i3_publish_day.sh`（推公开仓库）和 `i3_send.sh`（签名发送）。

```bash
# 1. 抓数据、出信号（有缓存时只补增量；首日从零抓 2,896 次请求用了约 2 小时）
ETH_RPC_URL=https://eth.drpc.org .venv/bin/python -m scripts.live_daily \
    --provider drpc --entry-delay 600
# 2. 发布 bundle 到公开仓库，得到按 commit SHA 固定的地址
zsh scripts/i3_publish_day.sh <day>
# 3. 签名发送（先 dry-run）
zsh scripts/i3_send.sh <day> <base>           # dry run
zsh scripts/i3_send.sh <day> <base> --send
# 4. 逐条验证（串行）后，更新实盘汇总表（补齐新到期信号的价格）
.venv/bin/python -m scripts.live_summary --fetch-prices
```

- **时间窗口**：entry = `live_daily` 开始时的主网 head + `--entry-delay`。抓数据的时间
  也算在里面，所以用 600（约 2 小时）而不是默认 300。提交器在主网 head 距 entry 不足
  10 块时拒绝发送。**第 1 步跑完后要在 entry 前约 1.5 小时内做完第 2、3 步**，
  错过了这批就作废（提交器会拒绝），只能删掉当天目录重跑。
- **数据源**：用公共 dRPC。缓存 `runs/i3/cache.sqlite` 按 `(provider, 查询)` 存，
  查询落在固定的 100 块网格上，所以第二天起只需补约 7,200 块的增量（约 580 次请求）。
  **换 provider 会让缓存失效**，所以全程固定用 dRPC。
- **Alchemy**：免费档 `eth_getLogs` 每次最多 10 块，用它抓数据请求量是 10 倍，所以不用来抓。
  key 存在 `~/.msbd5017/mainnet_rpc.env`（和私钥分开），用于发送前查主网 head、
  以及验证时作为第二家独立数据源。
- **公开地址**：bundle 推到 [`arianaxinjie/msbd5017-data`](https://github.com/arianaxinjie/msbd5017-data)
  的 `live/<day>/bundles/`，`manifest_uri` 用 `raw.githubusercontent.com/.../<commit SHA>/live`。
  用 SHA 而不是分支名，地址指向的内容就不能再改。这解决了 `remaining_todo.md` §6 第 10 条。

- **发送要持钥人本人跑**：`i3_send.sh` 会 `source ~/.msbd5017/sepolia_deployer.env`，
  私钥只交给 `cast`。Claude Code 读不到这个文件（权限拦截），推公开仓库也被拦过，
  所以第 2、3 步目前由张歆洁在自己的终端里运行。
- **11-18 遇到的问题**：公共 dRPC 断线 4 次（`OSError after 4 attempts`），每次重跑都从缓存
  续抓、不丢数据。重跑会重新读主网 head，所以 entry 也会顺延；一个 UTC 日只能有一个
  `signals.json`，中断留下的半成品目录（没有 `signals.json`）删掉即可。
