# Sepolia 部署交接说明（2026-11-17）

> 给张沛、叶川。完整记录（命令、链上核对、复现方式）在
> [`docs/sepolia_deployment.md`](sepolia_deployment.md)，本文只说**部署了什么、
> 谁用哪个地址、接下来还缺什么**。

## 1. 一句话

C3 的两份 `SignalLedger` 已经在 Sepolia 上部署，参数已从链上读回核对。真实链上
提交器也已写好并测试（`verifier/submitter.py` + `scripts/commit_live.py`，见 §6）。
I3 实盘**合约与提交这两环都不再阻塞**。还剩：首笔冒烟承诺、源码验证、主网 RPC，
以及 §7 的跨链区块号问题（需张沛判断）。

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
| 2 | **跨链区块号比较**（§7） | 张沛 | L0 与合约把 Sepolia 区块号和主网区块号直接比较，需要确认这是否会让真实承诺过不了验证器 |
| 2b | 首笔冒烟承诺 | 张歆洁 | 第一次 `live_daily.py` 跑完后，`commit_live.py` 提交，填 `sepolia_deployment.md` 的 *First commitment* 表，再用 `verifier.cli index/verify` 端到端跑一遍 |
| 3 | Etherscan 源码验证 | 张沛 | 需要 Etherscan API key；命令已写在 `sepolia_deployment.md` 的 *Still to do*。不影响合约使用，只影响别人在浏览器上看源码 |
| 4 | 实盘 RPC | 张歆洁 | `live_daily.py` 读主网，需要 `ETH_RPC_URL`（chain id 必须为 1）；建议 Alchemy 免费账号，公共节点每天抓数据容易被限速 |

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
