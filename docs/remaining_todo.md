# 剩余待办与分工（2026-11-15 快照）

> **2026-11-28 更新：LLM 全窗口回放已完成（A/B/C 各 104，`impl_log.md` §5.10、
> `handover_track_a/06_artifacts/replay_llm.md`）。张沛已据此把 R1/R4 改成最终数字
> （H3 不支持、LLM 低于规则基线、regime/effect size 已进 R4），并按改进方向 1 在每份
> 验证报告头加了「完整性 ≠ 策略质量」声明。张沛剩余见 §2 第 1、8 行与 §7（Etherscan
> 源码验证缺 key；方向 4 的 eval 代码可补；C10/L2 可砍）。**

> **2026-11-26 晚更新：I3 实盘到 11-26 结束，不再跑到 11-28。** 共 9 天（11-18 ~ 11-26）、34 个真实承诺（trial 1–34），全部验证 `complete`，已超过 ≥ 24 的验收线；再跑两天只多 8 个同规则、同资产的信号，不改变结论。最后一批的 horizon 已于 11-27 finalized，最终表已生成：34 个全部到期，方向性 13 个中 6 个命中。R4/R5 引用实盘数字请按 34 个。

> **2026-11-26 更新：** I3 实盘已跑 9 天（11-18 ~ 11-26），累计 34 个真实承诺（trial 1–34），全部验证 `complete`。11-26 提交器在发完两笔后因 Sepolia RPC 暂缺区块 header 崩溃，记录已从链上重建、提交器已加重试；WBTC BUY 验证第 4 次才通过（provider / bundle host / 本机网络先后出问题，无不一致）。实盘**跑到 11-28**，预计共 42 个。

> **2026-11-25 更新：** I3 实盘已跑 8 天（11-18 ~ 11-25），累计 30 个真实承诺（trial 1–30），全部验证 `complete`。11-25 回到从公开 URL 验证（WBTC 两条第一次下载 manifest 失败，重跑通过）。实盘**跑到 11-28**，预计共 42 个。

> **2026-11-24 更新：** I3 实盘已跑 7 天（11-18 ~ 11-24），累计 26 个真实承诺（trial 1–26），全部验证 `complete`，已超过 ≥ 24 的目标。11-24 因 GitHub raw 返回 `503`，改为从固定 SHA 的本地检出验证（`sepolia_handoff.md` §8.2f）。实盘**跑到 11-28**（最后一批在 11-29 截止前到期），预计共 42 个。

> **2026-11-18 更新：** I3 实盘已开始。首笔真实承诺（WETH、WBTC 各 1 条，live ledger，trial 1/2）已上 Sepolia，bundle 公开在 `msbd5017-data` 的 `live/2026-11-18/`；11-19 起每天 4 个信号。详见 `docs/sepolia_handoff.md` §8。

> **2026-11-17 晚更新：** C3 已部署（张歆洁代跑，张沛复核链上参数），I1 已合入 main，
> I2 全量回放（B/C 各 104）已完成，E4 已用真数据完成，C7 混合模式与干净环境复现已跑通。
> 下面的快照保留 11-15 的条目编号，逐行状态见 §2 与 §4。

> 对照 `plan.md` §E.3 任务表与 `origin/main`（`949f585`）核对得出。
> 本文件只列**还没做完的事**、**谁负责**、**卡在谁身上**。实现细节在
> `docs/impl_log.md`（A 线）与 `docs/track_c_handover.md`（C 线）。
> 状态：✅ 完成 ｜ 🟡 部分完成 ｜ ⬜ 未开始 ｜ ⛔ 阻塞

---

## 0. 一句话现状

三条线的代码本体都已完成；I1 已合入 main 并由叶川跑过 rule/LLM 两版；Sepolia 两份
合约已部署（11-17）。**张沛这条线（I2/I4/I5/R1/R4）的实跑与数字已于 11-17 完成**，
目前没有硬阻塞；C3 的最后一项 Etherscan 源码验证已于 11-28 通过。**I3 实盘 11-18 已开始**，首笔 2 个信号已上链并端到端验证为
`complete`；之后每天 4 个信号，**11-26 结束，共 34 个**。逐行状态见 §2 与 §4。

## 1. 时间点（今天 11-15）

| 日期 | 事项 | 风险 |
|---|---|---|
| **11-16** | 实盘必须开始（否则 2 周窗口装不下 11-29 截止） | ⚠️ 只剩 1 天，前置是 Sepolia 部署 |
| 11-18 | 检查点：A1 拒绝越界、B3 manifest 可重建、C5 能验 L0/L1 | 均已完成 |
| 11-24 | 功能冻结：之后只修 bug 与写报告 | I2 必须在 11-24 前跑出第一版 |
| 11-29 | 截止 | — |

## 2. 待办总表（按人）

### 叶川（Track A · I1 · R5）

| # | 事项 | 状态 | 前置 / 说明 |
|---|---|---|---|
| 1 | 把 `ychuan/i1-orchestrator` 合入 main | ✅ **已合并**（PR #2 → `c7ff78a`） | 跨线改动 `verifier/levels.py` 已进 main，请张沛合并后复核 |
| 2 | 用 **rule 源**跑一版 I1 真实回放（CPU，无 GPU） | ✅ 已完成 | IS+OOS 共 104 信号/配置（B/C），C 从 B 复用；见 impl_log §5.9 |
| 3 | 用 **LLM 源**跑一版 I1（vLLM + guided JSON），带打点 | ✅ 已完成 | 作业 782414：真实 IS 数据 + Qwen2.5-7B，1 个信号，`verdict=complete`；打点在 `runs/i1-gpu-demo/` |
| 4 | 把 I1 产物交给 I2（张沛） | ✅ 不再需要 | 张沛 11-17 直接从 B7 公开数据集重跑 I1 回放（`scripts/i1_replay_all.py`），B/C 各 104，无需等待 SuperPOD 产物 |
| 5 | R5 填数字（`«TBD»` 单元格） | ⬜ | 等 I2/I3 结果 |
| 6 | A8 表达力测量 | ⬜（可砍） | 3 周裁剪项，有余量再做 |

### 张歆洁（Track B · I3 · R2/R3）

| # | 事项 | 状态 | 前置 / 说明 |
|---|---|---|---|
| 1 | **I3 实盘每日运行**（≥ 24 个真实承诺信号） | ✅ 已完成（34 / 24），11-26 结束 | 11-18 首笔已承诺并端到端验证：2 个 HOLD 信号，两条都是 `complete`（L1 全量 2,896/2,896，公开 bundle）。tx 与验证见 `sepolia_deployment.md` *First commitment*。11-19 起 `RULE_PLANS` 加 SELL，每天 4 个。11-19 ~ 11-26 每天 4 个已承诺并验证 `complete`（`sepolia_handoff.md` §8.2a–§8.2h；11-24 的 bundle 从固定 SHA 的本地检出读取，其余都走公开 URL）。**11-26 提前结束**（原计划跑到 11-28、共 42 个）：34 个已超过验收线，多出的 8 个信号同规则同资产，不改变结论。每日流程见 `sepolia_handoff.md` §8.3 |
| 2 | 发布数据集时把 `artifacts/metrics_table.json` 列进 `files[]` | ✅ 已关闭（11-26） | 指标表是**按 cutoff** 算的，凡是被承诺的数据集都已附表：实盘 `live_daily.py` 每个资产一份 manifest 附表（`ebcadfd`），回放 `i1_replay_from_dataset.py` 每个回放点用 `attach_table` 附表，承诺的都是附表后的 root。B7 的两个父数据集横跨 6 个月、没有单一 cutoff，放一张表没有意义，所以按设计只含 envelope，不再改 |
| 3 | 与 A2 核对 `borrow_rate` 标度（1e27 ray → fraction） | ✅ 已核对 | 见 §4 第 2 条 |
| 4 | R2 Related work / R3 信任模型定稿 | ✅ 已合稿（11-18） | `report/R2_related_work.md`（§2）、`report/R3_trust_model.md`（§3）。8 篇文献已全部核对原文（arXiv 摘要页、ERC-8274 草案、SSRN 页面由张歆洁手动打开）；只剩 Aevum/Argus/NEXUS 没有链接，R2 里只称作 hackathon 项目、不描述其内容。见 R2 末尾的 Source check 表。R3 已补跨链时间戳信任假设、`liquidity_change` 局部深度说明、实盘验证结果（§3.4 为最终的 34 个；11-27 到期结果已补齐，最终表见第 6 条） |
| 5 | 提供给 I1/I2 的回填数据位置与 URI | ✅ 不再需要 | I1 直接从 B7 公开数据集切回放点（见 §3 第 3 条） |
| 6 | 实盘汇总表（供 R4/R5 引用） | ✅ 已建（11-22），每天更新 | `python -m scripts.live_summary --fetch-prices` 生成 `eval/results/live/`（`summary.json`、`table.md`、`prices.json`）：每条信号的 verdict、gas、承诺比 entry 提前多少块、cutoff→承诺秒数、已到期信号的毛收益与方向命中。价格是到期且 finalized 后在精确主网高度读的 `slot0`（dRPC 取、Alchemy 逐个核对一致），不进 bundle。截至 11-26：34 个，全部 `complete`，gas 中位 1,034,185，最少提前 336 块，cutoff→承诺中位 3,895 s；34 个全部到期，方向性 13 个中 6 个命中，平均方向毛收益 +0.53%（样本小且相关，只做描述）。11-26 两个 BUY 均命中（WETH +2.81%、WBTC +1.98%）。最终表已生成（11-27），4 个新价格经 Alchemy 核对一致 |
| 7 | 项目结束后在 Alchemy 后台重新生成 API key | ⬜ 需本人在 Alchemy 后台操作 | key 在截图里出现过；免费档，风险只是额度被用。I3 已结束，**11-27 跑完最终表**（会用这个 key 核对价格）之后即可重新生成；新 key 写回 `~/.msbd5017/mainnet_rpc.env` |

#### 张歆洁已完成（汇总，11-18）

| 时间 | 完成的事 | 产物 / 位置 |
|---|---|---|
| 11-11 ~ 11-15 | **Track B 数据管线**：B1 回填（IS/OOS 各约 5.5 万 envelope，含断线自动续跑）、B3 manifest、B4 PIT 校验、B5 双 provider 抽查（50/50 逐字节一致）、B6 质量报告、B8 数据字典 | `data/`、`docs/b1_backfill.md`、`docs/track_b_acceptance.md` |
| 11-15 | **B7 公开数据集**：IS/OOS 两个归档发布到 GitHub Release，第三方凭 URI 下载即可重算 root | [`msbd5017-data` `data-v1`](https://github.com/arianaxinjie/msbd5017-data/releases/tag/data-v1) |
| 11-15 | **B9 回放数据集 + B10 基线**；IS 上选定并冻结规则组合基线（48 个预注册候选） | `agent/baselines/rule_combo_v1.json` |
| 11-15 | R2 相关工作、R3 信任模型草稿；Track B 交接文档；Track B 合入 main | `docs/report_r2_r3_draft.md`（`4b8bd4b`） |
| 11-16 | `metrics_table.json` 进实盘 `files[]`（§2 第 2 条）；核对 `borrow_rate` 标度（§4 第 2 条）；查清 `liquidity_change` −54% 是局部深度效应（§6 第 12 条） | `ebcadfd`、`a9610f5` |
| 11-17 | **Sepolia 部署两份 `SignalLedger`**（代张沛跑，读链核对）；**写链上提交器** `CastSubmitter` + `commit_live.py`（11 条测试，含 anvil 真合约端到端）；发现跨链区块号比较问题并交给张沛（已修） | `docs/sepolia_deployment.md`、`docs/sepolia_handoff.md` §6–§7 |
| 11-18 | **I3 实盘第 1 天**：生成 WETH/WBTC 两个信号 → bundle 公开到 `msbd5017-data/live/2026-11-18/`（按 commit SHA 固定地址）→ 两笔真实承诺上 Sepolia live ledger（trial 1/2）→ 用公开 bundle 端到端验证，**两条都是 `complete`**，L1 全量 2,896/2,896 | `docs/sepolia_deployment.md` *First commitment*、`sepolia_handoff.md` §8.1 |
| 11-18 | 修验证器 CLI：`--bundle` 收 https 地址会丢一个 `/`，公开 bundle 都验不了 | `d4e3a12` |
| 11-18 | `RULE_PLANS` 加 `trend_follow` SELL（11-19 起每天 4 个信号）；每日脚本 `scripts/i3_publish_day.sh`、`scripts/i3_send.sh`；每日流程与踩坑写进 handoff | `e66e1c2`、`sepolia_handoff.md` §8.2–§8.3 |
| 11-18 | **R2/R3 合进报告**：逐篇核对 8 篇文献原文，写成 `report/R2_related_work.md` 与 `report/R3_trust_model.md` | 见 §2 第 4 条 |
| 11-18 | 顺带关掉的跨线条目：起始日与节奏（§4 第 5 条）、`manifest_uri` 是本地路径（§6 第 10 条）、`agent` 地址是占位符（§6 第 11 条） | 见各条 |
| 11-23 | **按中期反馈改 R2/R3**（只动本人负责部分）：R3 新增 §3.0（声明的是「输入及时承诺」而非「推理正确」，收窄问题范围）、§3.2a（RPC 区块范围/限速/并发/历史访问限制与缓存、退避重试的处理，以及为何不用 Binance/OKX/Birdeye）、§3.5 策略参数不保密（ZK 可作扩展）；§3.4 实盘数字更新到 22 个承诺；R2 在 [8] 处补一句 ZK 隐藏参数 | `report/R3_trust_model.md`、`report/R2_related_work.md` |
| 11-24 | **I3 实盘第 7 天**，累计 26 个承诺，**超过 ≥ 24 的验收线**；公开 URL 验证因 GitHub raw `503` 失败，改为从固定 SHA 的本地检出验证（tree hash 与 GitHub 一致），4 条全部 `complete`。R3 §3.2a/§3.4 与实盘汇总表同步到 26 个 | `sepolia_handoff.md` §8.2f、`report/R3_trust_model.md`、`eval/results/live/` |
| 11-25 | **I3 实盘第 8 天**，累计 30 个承诺，4 条全部 `complete`，回到从公开 URL 验证（WBTC 两条首次下载 manifest 失败，重跑通过）。11-24 的两个 SELL 到期都命中，方向性命中 4/9。R3 §3.4 与实盘汇总表同步到 30 个 | `sepolia_handoff.md` §8.2g、`report/R3_trust_model.md`、`eval/results/live/` |
| 11-26 | **I3 实盘第 9 天**，累计 34 个承诺，4 条全部 `complete`（公开 URL）。两条 BUY 规则自 11-18 后首次触发。第一次发送在两笔上链后因 Sepolia RPC 暂缺 header 崩溃：WETH SELL 的记录从链上重建（交易 input 与 calldata 逐字节一致），`CastSubmitter` 加了 header 重试与测试。WBTC BUY 前 3 次验证因 dRPC `408`、GitHub raw 缺文件、本机连接被拒失败，第 4 次通过。11-25 的两个 SELL 到期未命中，方向性 4/11 | `sepolia_handoff.md` §8.2h、`verifier/submitter.py`、`report/R3_trust_model.md`、`eval/results/live/` |

以上全部已在 main（11-18 的几行经 `xinjie/i3-live` 合入）。

### 张沛（Track C · I2 · I4 · I5 · R1/R4）

| # | 事项 | 状态 | 前置 / 说明 |
|---|---|---|---|
| 1 | **Sepolia 部署 + 源码验证 + 地址记录**（C3） | ✅ 完成（11-28） | 11-17 由张歆洁代部署：live `0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17`（块 12153590）、replay `0x0302a0224F9347EBc88124453a80EB7898B3aC93`（块 12153592）。11-28 标准 JSON 提交 Etherscan 并**验证通过**（源码 11,121 字符，solc 0.8.26），Sourcify `exact_match`、Blockscout `Pass - Verified`；见 `docs/sepolia_deployment.md` *Source verification*。首笔冒烟承诺 ✅ 11-18（张歆洁） |
| 2 | `forge test` 复跑（C2，可选） | ✅ 完成 | 11-17 部署前 `forge test` 21/21（含 invariant）；本地 solc+EVM 26 条等价断言也复跑通过 |
| 3 | **I2 历史回放**（≥100 信号/配置，IS/OOS 分开） | ✅ 完成 | rule 基线 104（11-17）+ **LLM 全窗口 A/B/C 各 104**（11-26，`impl_log.md` §5.10）；C 的 `V_complete=1.000`，B vs C 差 0.000 |
| 4 | I2 抽样规模决策（`--max-envelopes`） | ✅ 已定（11-17） | 回放=0（全量，2,894/信号，内存录像）；C7 真数据 spot check=16/信号并标 `sampled: true` |
| 5 | I4 用真实数据重跑泄漏注入 | ✅ 完成（11-17） | 真 bundle + B7 数据：检出率 1.000、误报率 0.000（`eval/results/leakage/injection.json`） |
| 6 | C7 / I5 干净机器复现 + 签字 | ✅ 完成（11-17） | fresh clone + 新 venv，12 信号 × 16/2,894 envelope，Flashbots(块头)+dRPC(重取)：12/12 `complete`、9.1 分钟。见 `docs/reproduction_report.md`（含"非真实 Sepolia 承诺、同一台物理机"的限制） |
| 7 | R1 引言 / R4 实验章节填真数字 | ✅ 完成（11-28 最终版） | R4 已填 LLM A/B/C + rule + live 的数字，含 regime 分层、Cohen's h、H3 否定结论；R1 口径同步（A 已跑、A' 仍缺） |
| 8 | C10 Dashboard | ⬜（可砍） | 额外设计；未做 |

## 3. 阻塞项（必须有人动手）

| # | 阻塞 | 卡住谁 | 谁解 | 解法 |
|---|---|---|---|---|
| 1 | ~~Sepolia 没有私钥与测试币~~ | — | — | ✅ 11-17 已部署两份合约（张歆洁代部署），地址见 `docs/sepolia_deployment.md` |
| 2 | ~~I1 分支未合入~~ | — | — | ✅ 已合入（PR #2 → `c7ff78a`）；`verifier/levels.py` 请张沛合并后复核 |
| 3 | ~~回填数据位置未交接~~ | — | — | ✅ 不再阻塞：I1 直接从 B7 公开数据集切回放点（IS/OOS 各 26 个 cutoff），不需要 B9/backfill |

> 部署环境（例如个人把代码放到自己的集群、环境里缺某个依赖）属于各人的运维选择，不计入项目阻塞项。


## 4. 跨线确认清单（勾掉即销项）

| # | 事项 | 状态 |
|---|---|---|
| 1 | `signal_id` = `abi.encodePacked`（129 字节），5 个向量逐字节一致 | ✅ C 线已确认，A 线 `impl_log.md` §8.4 可销项 |
| 2 | `borrow_rate` 标度与 A2 一致（1e27 ray → fraction） | ✅ 张歆洁已核对，待叶川确认：`data/quality.py` 取 `getReserveData` 第 5 个字（`currentVariableBorrowRate`）→ `agent/metrics/base.py` ÷10²⁷ → 表内 `SCALE_RATE=9`（0.05 → 50,000,000）；B6 实测 IS WETH 2.30%–16.81%、WBTC 0.59%–1.57%，OOS WETH 1.83%–2.57%；与 `carry_regime` 的 θ∈[0.01, 0.15] 同一单位 |
| 3 | `files[]` 必须含 `artifacts/metrics_table.json` | ✅ 所有被承诺的数据集都含表：I1 回放点与 B 线实盘（`ebcadfd`）都附表。注意 `signals.json` 字段变了：顶层 `dataset_root` 改为 `datasets.<资产>.dataset_root`。B7 父数据集按设计不含表（无单一 cutoff，见 §2 张歆洁第 2 条） |
| 8 | **L0/合约把 Sepolia 区块号与主网区块号直接比较**（`l0.finalized` 对真实承诺会失败） | ✅ 已修（11-17） | L0 跨链时改比时间戳（12 s/块换算 finality 与 horizon）；同链仍比块高，detail 标明模式。合约两条跨链恒真已在 `trust_model.md` 写成信任假设，由提交器发送前检查并记回执。详见 `track_c_handover.md` §11.2 |
| 7 | 文件摘要约定：B 用 `envelope_hash()`，C 用字节哈希 | ✅ 已复核（11-17） | 双约定可接受：两者都是内容摘要，`dataset_root` 绑定 manifest 声明的那一种；非 envelope 文件仍只认字节哈希。无需回滚 |
| 4 | I2 的 L1 抽样规模写进 R4 | ✅ 已定（11-17） | 回放 2,894/2,894（`sampled=false`）；C7 64/2,894（`sampled=true`） |
| 5 | 实盘窗口起始日（11-16）与信号节奏 | ✅ 实际从 11-18 开始（等部署与提交器）；每个 UTC 日跑一次，11-18 为 2 个信号，11-19 起 4 个（BUY + SELL × WETH/WBTC）。见 `sepolia_handoff.md` §8.2 |
| 6 | 回放与实盘的承诺时序分开报告（R2 风险） | ✅ 已在 R4 §5.6 / R5 §6.4 写明 |

## 5. 建议的开工顺序

1. ~~**张沛**：Sepolia 部署~~（✅ 11-17 已部署）→ **张沛**：源码验证 + 抽样规模决策。
2. **叶川**：合入 I1 分支 → 用 rule 源跑真实回放 → 交接 run records。
3. **张沛**：拿 run records 跑 I2 → 出 E1/E2/E3 表。
4. ~~**张歆洁**：启动 I3 每日实盘~~（✅ 11-18 已开始，首笔验证 `complete`）→ 11-26 结束，共 34 个。
5. **叶川 + 张沛**：R5 / R4 填数字；~~**张歆洁**：R2/R3 合稿~~（✅ 11-18 已合稿）。

## 6. I1 真实运行（作业 782414）暴露的问题

2026-11-15 在 SuperPOD 上跑的一次真实链路（IS cutoff 18,259,265，2,894 envelope，Qwen2.5-7B，
verdict `complete`）。以下是**从产物里实际读出来的**问题，按是否阻塞 I2/I3 排序。

| # | 问题 | 证据 | 影响 | 责任 | 修法 |
|---|---|---|---|---|---|
| 1 | **`forward_return` 没算** | `12_run_record.json` 为 `null`；父数据集到 18,908,894，而 `horizon_end=18,266,565` 在其中 | I2 的 E2（命中率/收益）跑不了 | 叶川 | `i1_replay_from_dataset.py` 从父数据集取 entry 与 horizon 末的状态样本，算 `exit/entry−1` 写进 `meta.json`（不进 manifest） |
| 2 | **`commit_timestamp` 缺失** | `16_run_record_final.json` 为 `null` | E3 的秒级延迟不可测（块级延迟 = 100 可用） | 叶川 | `RecordingSubmitter` 回执带 `timestamp`（`cutoff_ts + 12×(block−cutoff)`） |
| 3 | **trialIndex 每个进程从 1 重置** | `trial_index=1`（`RecordingSubmitter(start_index=1)`） | DSR 的 `N` 跨 run 不可审计 | 叶川 + 张沛 | 回放用持久化计数器或按 `(config, cutoff, asset)` 派生；实盘用链上 `trialIndex` |
| 4 | **失败的 LLM 调用不计入 trial** | 每次调用是一次试验，但只有成功出记录才 +1 | `N` 被低估，deflation 偏乐观 | 张沛 + 叶川 | 回放已有持久 `trials.json`（失败也占号）；链上 `commitTrial` 要等 I3 首笔实盘（合约已支持） |
| 5 | **L1 每条 envelope 产生 2 条 check** | `15_verification.json` 833 KB / 5,820 条；2,894×2 | 5.5 万 envelope 的真实窗口会生成 11 万条，报告不可读 | 张沛 | ✅ 11-17 已修：按失败类别聚合，成功折叠成一条，失败保留类别+计数+最多 3 例（`track_c_handover.md` §11.3） |
| 6 | **`same_capture=true`** | `15_verification.json` notes | L1 不是独立证据 | 张沛 | ✅ 11-17 C7 干净环境用两家真实 provider（Flashbots 块头 + dRPC 重取）跑通 12 信号；回放仍标 `same_capture=true`，两者分开报告。载荷重取的 provider 与抓取同 family，已在 I5 报告中写明 |
| 7 | **`confidence` 跨模板不可比** | 结果 0.0153 = `|0.025317−0.01| / max(0.01,1)` | 报告里像"把握很小"；z-score 模板的分母又是 θ 本身 | 叶川 | 改成相对余量 `|lhs−rhs|/|rhs|`，或在定义里写明它只做模板内比较 |
| 8 | **首次模型调用 7.85 s（含 CUDA graph 捕获）** | `07_model_response.json` | 直接拿它算 E3 延迟会偏高 | 叶川 | 跑批前发一条 warmup，统计时剔除 |
| 9 | **θ 又等于默认值 0.01（1/1）** | `07_model_response.json` | 可能仍有阈值锚定，影响表达力结论 | 叶川（分析）+ 张沛（I2） | ✅ 已答（11-26）：LLM 全窗口 θ 分布 0.002–1.72、每个窗口 4 个模板，不是默认值锚定（`impl_log.md` §5.10；R4 §5.3） |
| 10 | **`manifest_uri` 是本地 `file://`** | `11_commit.json` | 第三方无法凭承诺取回数据集 | 叶川 + 张歆洁 | ✅ 实盘已解决（11-18）：bundle 推到 `arianaxinjie/msbd5017-data` 的 `live/<day>/`，`manifest_uri` 用按 commit SHA 固定的 raw.githubusercontent 地址。I1 回放产物仍是本地 URI |
| 11 | **`agent` 地址是占位符** | `i1_gpu_demo.verify_run` 用 `0xa1…` | 链上事件里的 agent 与真实签名者不一致 | 叶川（I3） | ✅ 实盘已解决（11-18）：链上事件的 agent 就是签名钱包 `0x8703…1471`，全程固定 |
| 12 | ✅ **`liquidity_change` 单窗口 −54%**：数据无误 | `04_table.json`（3600） | 张歆洁用 `runs/b1/is.sqlite` 复查（WETH，18,255,665 → 18,259,265）：深度 31.5 亿 → 14.4 亿美元，断崖出现在 18,258,365 → 18,258,665，同期价格 1674.8 → 1725.8（+3%，tick 202085 → 201785，约 300 tick）；窗口内 82 mint / 79 burn，多为同块 JIT 一加一撤，LP 净变动可忽略 | 张歆洁 | 原因是价格移出 LP 集中区间，`liquidity_depth_usd` 只计当前 tick 附近的活跃流动性。不是 LP 撤离，也不是解码/单位问题。✅ 11-22 收尾：R3 §3、R5 §6.4 都已写明这是「局部深度」的定义效应；B6 `quality_report.py` 加了诊断项（最大深度变动 + 同步价格/tick 位移，不计失败），结果见 `track_b_acceptance.md` B6 |
| 13 | **trace 的 bundle/artifacts 载荷列全部 2.9k 文件** | `14_bundle.json` 268 KB、`17_artifacts.json` 558 KB | 打点文件臃肿 | 叶川 | 回显已只列前 6 项；JSON 里可改为摘要 + 单独清单文件 |
| 14 | **I1 的 `dataset_root` ≠ B9** | bundle 把指标表纳入 `files[]` | I2 必须用 I1 的 manifest，不能拿 `points.json` 对账 | 张歆洁 + 张沛 | ✅ 按设计保留（11-26）：被承诺的是附表后的 root，B9 是不含表的选点清单，两者本来就不该相等；I2 已用 I1 的 manifest（见 §4 第 3 条） |

**2026-11-15 代码审查：** PR #2 合并前做了一轮 high-effort 审查，10 条发现全部属实并已修（窗口标签校验、C 不允许重新决策、trial 计数与时间戳、非 envelope 文件、只给一个 RPC、记录绑定、单点失败隔离、预算检查不可读、slurm preflight 漏 `--slurm`），每条有回归测试，486 passed。

**2026-11-15 已修（叶川）：** #1 前瞻收益由父数据集计算；#2 回执带区块时间戳；#3 `trials.json` 持久计数（B 的决策也占一个 trial）；#8 跑批前 warmup；#13 文件清单单独落盘。
#4 部分解决：失败的调用会先占用一个 trial 号，但还没有链上 `commitTrial` 事件（等 I3）。
**11-26（张歆洁）：** I3 实盘全是规则计划、不调用模型，所以没有失败的调用要上链；34 个链上 `trialIndex`（1–34）连续、无空号。`commitTrial` 的链上路径在实盘中未被用到，仍属未测。

**结论：** 阻断 I2 的 #1–#3 已修；#4–#6 中 #5/#6 已于 11-17 由张沛修复/验证，#4 的链上部分 I3 用不到（实盘不调用模型），见上。


## 7. 可选扩展（时间有余再做，不阻塞交付）

| 事项 | 归属 | 说明 |
|---|---|---|
| A8 表达力测量 | 叶川 | A 的信号映射回 `SignalPlan` 的失败率 |
| A' 对照组 | 叶川 | 分离输出契约与 PIT；3 周计划已砍，报告承认混淆 |
| C10 Dashboard | 张沛 | 五页展示 |
| I6 敏感性与稳健性 | 三人 | 换 horizon / 资产 / 复杂度预算 |
| `forge test` CI 复跑 | 张沛 | 有 Foundry 的机器或 CI 上跑一次；等价断言已完成 |
| L2 从 envelope 重建指标表 | 张沛 | 比「用已承诺的表」更强，需 B 线解码器接入（11-17 未做） |
| 改进方向 1 · 完整性 ≠ 质量声明 | 张沛 | ✅ 11-28：`verifier/verify.py` 每条报告带固定声明，`verifier/report.py` 头部打印，`docs/trust_model.md` 首段写明 |
| 改进方向 4 · effect size + regime | 张沛 | ✅ 11-28：`eval/stats.py::effect_size`（命中率差 + Cohen's h + 按天 CI）、`eval/regime.py`（市场状态分层，阈值与 `scripts/agent_rigor.py` 一致）、`quality_delta` 带 `cohens_h`；测试 `tests/test_eval_rigor.py`；数字进 R4 §5.3 |
| 改进方向 3 · ZK | 张沛 | ⬜ 只到设计（`docs/improvement_plan.md` 方向 3），最小 POC 未做，建议写 future work |
| pre 的「④ 验证」页 | 张沛 | ✅ 11-28：`docs/verification_slides_2min.md`（两页 + 2 分钟英文口播 + 备用问答） |


