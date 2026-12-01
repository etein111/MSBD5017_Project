# 剩余待办与分工（2026-11-15 快照）

> **2026-11-28 更新：LLM 全窗口回放已完成（A/B/C 各 104，`impl_log.md` §5.10、
> `handover_track_a/06_artifacts/replay_llm.md`）。张沛已据此把 R1/R4 改成最终数字
> （H3 不支持、LLM 低于规则基线、regime/effect size 已进 R4），并按改进方向 1 在每份
> 验证报告头加了「完整性 ≠ 策略质量」声明。张沛剩余见 §2 第 1、8 行与 §7（Etherscan
> 源码验证缺 key；方向 4 的 eval 代码可补；C10/L2 可砍）。**

> **2026-11-26 final update (I3).** The run ended on 26 November after nine days with 34 Sepolia commitments (trials 1–34), above the target of 24. The remaining two planned days would have added eight signals using the same assets and rules. All 34 passed verification. Their horizons had all finalized by 27 November, and the final table records six hits among 13 directional signals.

> **2026-11-26 earlier update (I3).** The count reached 34 and all commitments passed verification. A mined transaction had a receipt before the RPC could serve its block header, so I rebuilt the missing local record and added a retry. A WBTC BUY signal passed on its fourth verification attempt after provider, hosting, and local network failures. The plan at the time was still to reach 42 commitments on 28 November. The final update above records the actual stopping point.

> **2026-11-25 update (I3).** All 30 commitments through day 8 reached complete. Both WBTC manifest downloads initially failed and succeeded on retry. The planned end was then 28 November with 42 commitments.

> **2026-11-24 update (I3).** The count reached 26, above the target of 24. All passed verification. GitHub raw returned HTTP 503, so I verified the four daily bundles from a local checkout at the published commit SHA. The plan at the time was to run through 28 November, with the last horizons ending before the 29 November deadline. See `sepolia_handoff.md` §8.2f.

> **2026-11-18 update (I3).** The first WETH and WBTC commitments (trials 1 and 2) were posted to the live Sepolia ledger. Their bundles were published under `msbd5017-data/live/2026-11-18/`. From 19 November, the schedule was four signals per day. See `sepolia_handoff.md` §8.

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
| 15 November | Drafted R2 and R3 and prepared the original Track B handoff. Track B merged into main at 4b8bd4b. | [Original report draft](report_r2_r3_draft.md), [updated handoff](track_b_handoff.md) |
| 16 November | Added the metrics table to live `files[]`, checked the Aave borrow-rate scale, and diagnosed the roughly 54% WETH liquidity-depth fall as an active price range effect. | ebcadfd, a9610f5, [quality findings](track_b_acceptance.md) |
| 17 November | Broadcast both Sepolia ledger deployments. Implemented `CastSubmitter` and `commit_live.py`, with an end-to-end test against a real contract on Anvil. Found the cross-chain block-number comparison issue and handed it over for review. | [Deployment record](sepolia_deployment.md), [submitter code](../verifier/submitter.py), [tests](../tests/test_submitter.py) |
| 18 November | Published and committed the first WETH and WBTC bundles at URLs pinned to a Git commit. Both commitments reached complete with all 2,896 envelopes checked. Corrected the verifier CLI handling of HTTPS bundle URLs and added the SELL rule for subsequent days. | d4e3a12, e66e1c2, [I3 log](sepolia_handoff.md) |
| 18 November | Prepared the daily publication and sending scripts. Checked eight sources for the final R2 and R3 sections and merged the report drafts. | [Publication script](../scripts/i3_publish_day.sh), [sending script](../scripts/i3_send.sh), [R2](../report/R2_related_work.md), [R3](../report/R3_trust_model.md) |
| 23 November | Addressed interim feedback in R2/R3. Explained input timing, provider limits, cache and retry behavior, the data-source choice, and the scope for future strategy privacy. Updated R3 to 22 commitments. | [R2](../report/R2_related_work.md), [R3](../report/R3_trust_model.md) |
| 24 November | Reached 26 commitments, above the target of 24. GitHub raw returned HTTP 503. Verified that the local checkout matched the published tree at the same SHA and used it to verify all four bundles. | [I3 log, day 7](sepolia_handoff.md) |
| 25 November | Reached 30 commitments. Public URLs worked again after two WBTC manifest downloads were retried. Both SELL calls from the previous day hit, bringing directional hits to 4 out of 9. | [I3 log, day 8](sepolia_handoff.md) |
| 26–27 November | Finished at 34 commitments. Recovered the missing WETH SELL record after a mined transaction's header was temporarily unavailable, checked that its input matched the expected call data, and added a retry and a test. WBTC BUY passed on its fourth verification attempt after transient failures. The two SELL calls from 25 November missed, taking the directional count to 4 out of 11 before the last day matured. The final price check and results table brought the count to 6 out of 13. | 139d696, [I3 log, day 9](sepolia_handoff.md), [final results](../eval/results/live/table.md) |

The work above has been merged into main. The local raw run outputs are separate from the committed summaries.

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
| 5 | I3 start date and daily cadence | Complete. The run started on 18 November after the deployment and submitter were ready. It ran once per UTC day. The first day produced two signals. From 19 November onward, the BUY and SELL rules produced four signals per day across WETH and WBTC. See `sepolia_handoff.md` §8.2. |
| 6 | 回放与实盘的承诺时序分开报告（R2 风险） | ✅ 已在 R4 §5.6 / R5 §6.4 写明 |

## 5. 建议的开工顺序

1. ~~**张沛**：Sepolia 部署~~（✅ 11-17 已部署）→ **张沛**：源码验证 + 抽样规模决策。
2. **叶川**：合入 I1 分支 → 用 rule 源跑真实回放 → 交接 run records。
3. **张沛**：拿 run records 跑 I2 → 出 E1/E2/E3 表。
4. **Xinjie Zhang:** Started daily I3 operations on 18 November. The first commitments passed verification. The run ended on 26 November with 34 commitments.
5. **叶川 + 张沛**：R5 / R4 填数字；**Xinjie Zhang:** Merged R2 and R3 on 18 November.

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
| 12 | **WETH `liquidity_change` fell by about 54% over one 3,600-block window** | `04_table.json` (window length 3,600) | I checked WETH at blocks 18,255,665–18,259,265 in `runs/b1/is.sqlite`. Depth fell from about $3.15 billion to $1.44 billion over the full window. The steepest step occurred at blocks 18,258,365–18,258,665. Price rose from about $1,674.8 to $1,725.8, crossing about 300 ticks (202,085 to 201,785). The 82 Mint and 79 Burn events were mostly same-block additions and removals, with little net position change. | Xinjie Zhang | The price moved out of a concentrated liquidity range. `liquidity_depth_usd` measures active liquidity near the current tick. On 22 November I documented that interpretation in R3 and coordinated the corresponding note in R5. I added a diagnostic for the largest depth move and its corresponding price and tick changes to the B6 quality report. It is reported separately from check failures. See `track_b_acceptance.md`, B6. |
| 13 | **trace 的 bundle/artifacts 载荷列全部 2.9k 文件** | `14_bundle.json` 268 KB、`17_artifacts.json` 558 KB | 打点文件臃肿 | 叶川 | 回显已只列前 6 项；JSON 里可改为摘要 + 单独清单文件 |
| 14 | **I1 的 `dataset_root` ≠ B9** | bundle 把指标表纳入 `files[]` | I2 必须用 I1 的 manifest，不能拿 `points.json` 对账 | 张歆洁 + 张沛 | ✅ 按设计保留（11-26）：被承诺的是附表后的 root，B9 是不含表的选点清单，两者本来就不该相等；I2 已用 I1 的 manifest（见 §4 第 3 条） |

**2026-11-15 代码审查：** PR #2 合并前做了一轮 high-effort 审查，10 条发现全部属实并已修（窗口标签校验、C 不允许重新决策、trial 计数与时间戳、非 envelope 文件、只给一个 RPC、记录绑定、单点失败隔离、预算检查不可读、slurm preflight 漏 `--slurm`），每条有回归测试，486 passed。

**2026-11-15 已修（叶川）：** #1 前瞻收益由父数据集计算；#2 回执带区块时间戳；#3 `trials.json` 持久计数（B 的决策也占一个 trial）；#8 跑批前 warmup；#13 文件清单单独落盘。
#4 部分解决：失败的调用会先占用一个 trial 号，但还没有链上 `commitTrial` 事件（等 I3）。
**2026-11-26 (Xinjie Zhang).** I3 used fixed rule plans and made no model calls. The chain recorded all 34 `trialIndex` values consecutively (1–34). The live run did not exercise `commitTrial`.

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


