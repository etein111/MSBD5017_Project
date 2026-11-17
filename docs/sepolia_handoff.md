# Sepolia 部署交接说明（2026-11-17）

> 给张沛、叶川。完整记录（命令、链上核对、复现方式）在
> [`docs/sepolia_deployment.md`](sepolia_deployment.md)，本文只说**部署了什么、
> 谁用哪个地址、接下来还缺什么**。

## 1. 一句话

C3 的两份 `SignalLedger` 已经在 Sepolia 上部署，参数已从链上读回核对。I3 实盘的
**合约这一环不再阻塞**。还剩三件事：源码验证、真实链上提交器、首笔冒烟承诺。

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
| 1 | **真实链上提交器** | 张沛 / 叶川（商量） | 目前代码里只有离线的 `RecordingSubmitter`（`agent/orchestrator.py`），没有任何实现 `LedgerSubmitter.submit` 真正发 `commitSignal` 交易的类。`verifier/ledger.py` 已能生成 calldata（`ChainCommit.calldata()`），缺的是签名、发送、等回执、从事件取 `trialIndex` 这一层。**这是 I3 第一笔真实承诺的前置** |
| 2 | 首笔冒烟承诺 | 张歆洁 | 提交器就绪后，用 live ledger 提交一条，填 `sepolia_deployment.md` 的 *First commitment* 表，再用 `verifier.cli index/verify` 端到端跑一遍 |
| 3 | Etherscan 源码验证 | 张沛 | 需要 Etherscan API key；命令已写在 `sepolia_deployment.md` 的 *Still to do*。不影响合约使用，只影响别人在浏览器上看源码 |
| 4 | 实盘 RPC | 张歆洁 | `live_daily.py` 读主网，需要 `ETH_RPC_URL`（chain id 必须为 1）；建议 Alchemy 免费账号，公共节点每天抓数据容易被限速 |

## 5. 钱包与签名

- 私钥只存在部署者本机仓库外的文件里，**不在仓库、不在任何文档**。
- 剩余约 0.0495 Sepolia ETH，足够两周实盘的每日承诺（每笔约几十万 gas）。
- 实盘谁签名需要定：如果仍用这个钱包，链上事件里的 `agent` 就是
  `0x8703…1471`（这也解决了 `remaining_todo.md` §7 第 11 条"agent 地址是占位符"的问题）。
  注意合约的 `trialIndex` 是**按 agent 地址**计数的，实盘全程应固定用同一个签名地址。
