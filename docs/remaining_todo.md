# 剩余待办与分工（2026-11-15 快照）

> 对照 `plan.md` §E.3 任务表与 `origin/main`（`949f585`）核对得出。
> 本文件只列**还没做完的事**、**谁负责**、**卡在谁身上**。实现细节在
> `docs/impl_log.md`（A 线）与 `docs/track_c_handover.md`（C 线）。
> 状态：✅ 完成 ｜ 🟡 部分完成 ｜ ⬜ 未开始 ｜ ⛔ 阻塞

---

## 0. 一句话现状

三条线的代码本体都已完成并合入 main；A 线的 I1 编排器在分支
`ychuan/i1-orchestrator`（未合入）。**剩下的全部是「联调 + 真跑 + 写数字」**，
关键路径是 **Sepolia 部署 → I3 实盘**，以及 **I1 合入 → I2 回放**。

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
| 1 | 把 `ychuan/i1-orchestrator` 合入 main | ⬜ | 需一位队友 review；含 I1 编排器 + `agent/llm/` + 33 个测试 + R5 草稿 |
| 2 | 用 **rule 源**跑通一版 I1 真实回放（CPU，无 GPU） | ⬜ | 需 B9 回放目录与 B3 数据集路径；输出 `runs/replay/<config>/*.json` |
| 3 | 用 **LLM 源**跑一版 I1（vLLM + guided JSON），带打点 | ⬜ | `scripts/i1_gpu.slurm` 一条命令；产出 `runs/i1-gpu-demo/<run_id>/{trace.jsonl,steps/*.json}` |
| 4 | 把 I1 产物交给 I2（张沛） | ⬜ | 第 2/3 项完成后立即交接 |
| 5 | R5 填数字（`«TBD»` 单元格） | ⬜ | 等 I2/I3 结果 |
| 6 | A8 表达力测量 | ⬜（可砍） | 3 周裁剪项，有余量再做 |

### 张歆洁（Track B · I3 · R2/R3）

| # | 事项 | 状态 | 前置 / 说明 |
|---|---|---|---|
| 1 | **I3 实盘每日运行**（≥ 24 个真实承诺信号） | ⛔ | 卡在 Sepolia 部署（张沛）+ RPC/钱包；`scripts/live_daily.py` 已就绪 |
| 2 | 发布数据集时把 `artifacts/metrics_table.json` 列进 `files[]` | ⬜ | C 线 §10.3 要求；I1 已在 bundle 侧补上，但 B 线自己的发布路径也要改 |
| 3 | 与 A2 核对 `borrow_rate` 标度（1e27 ray → fraction） | ⬜ | 验证器查不出来，只能人核对 |
| 4 | R2 Related work / R3 信任模型定稿 | 🟡 | `docs/report_r2_r3_draft.md` 已有草稿，合并进报告 |
| 5 | 提供给 I1/I2 的回填数据位置与 URI | ⬜ | 叶川第 2 项需要 |

### 张沛（Track C · I2 · I4 · I5 · R1/R4）

| # | 事项 | 状态 | 前置 / 说明 |
|---|---|---|---|
| 1 | **Sepolia 部署 + 源码验证 + 地址记录**（C3） | ⛔ | 缺私钥 + 水龙头测试币；脚本已就绪（`docs/sepolia_deployment.md`） |
| 2 | `forge test` 真跑一次（C2） | 🟡 | 本地缺 Foundry（GitHub TLS 不通）；任一有 Foundry 的机器即可 |
| 3 | **I2 历史回放**（≥100 信号/配置，IS/OOS 分开） | ⬜ | 等叶川 I1 的第 2/3 项；框架已就绪 |
| 4 | I2 抽样规模决策（`--max-envelopes`） | ⬜ | 先估全量 RPC 耗时（≈5.5 万 envelope × 2 provider） |
| 5 | I4 用真实数据重跑泄漏注入 | 🟡 | 合成数据已 100% 检出、0 误报；真数据接入后重跑 |
| 6 | C7 / I5 干净机器复现 + 签字 | 🟡 | 试运行完成，等人跑一次并签字 |
| 7 | R1 引言 / R4 实验章节填真数字 | 🟡 | 初稿与骨架已有；等 I2/I3 |
| 8 | C10 Dashboard | ⬜（可砍） | 额外设计 |

## 3. 阻塞项（必须有人动手）

| # | 阻塞 | 卡住谁 | 谁解 | 解法 |
|---|---|---|---|---|
| 1 | Sepolia 没有私钥与测试币 | I3、真实锚定与强时序 claim（回放可用模拟承诺，但只有实盘能支撑 `commit ≤ entry`） | 张沛 | 按 `docs/sepolia_deployment.md` 两条命令；领水龙头 ETH |
| 2 | 本地装不了 Foundry | C2 的 `forge test` | 张沛 | 换一台能访问 GitHub 的机器跑 `forge test -vv` |
| 3 | 集群 `m5017` 没有 `eth-abi` | preflight / 全量测试在集群上跑 | 任意人 | 在集群 `pip install -e ".[dev]"`（C 线新依赖） |
| 4 | I1 分支未合入 | I2 依赖的 run-record 生产者 | 叶川 + 一位 reviewer | 开 PR → review → 合入 |
| 5 | 回填数据位置未交接 | 叶川的第 2 项 | 张歆洁 | 给出 B9 目录 + B3 数据集路径 |
| 6 | GPU 预算（19200 GPU·min） | LLM 源回放 | 叶川 | 跑前 `scripts/preflight.py --slurm`；先小样本 |

## 4. 跨线确认清单（勾掉即销项）

| # | 事项 | 状态 |
|---|---|---|
| 1 | `signal_id` = `abi.encodePacked`（129 字节），5 个向量逐字节一致 | ✅ C 线已确认，A 线 §8.4 可销项 |
| 2 | `borrow_rate` 标度与 A2 一致（1e27 ray → fraction） | ⬜ 待张歆洁 × 叶川核对 |
| 3 | `files[]` 必须含 `artifacts/metrics_table.json` | 🟡 I1 已强制并补上；B 线发布路径待改 |
| 7 | 文件摘要约定：B 用 `envelope_hash()`，C 用字节哈希 | 🟡 I1 已让两侧兼容并有回归测试；**待张沛 review** |
| 4 | I2 的 L1 抽样规模写进 R4 | ⬜ 待张沛定 |
| 5 | 实盘窗口起始日（11-16）与信号节奏 | ⬜ 待张歆洁确认 |
| 6 | 回放与实盘的承诺时序分开报告（R2 风险） | ✅ 已在 R4 §5.6 / R5 §6.4 写明 |

## 5. 建议的开工顺序

1. **张沛**：Sepolia 部署（解 I3 的锁）→ `forge test` → 抽样规模决策。
2. **叶川**：合入 I1 分支 → 用 rule 源跑真实回放 → 交接 run records。
3. **张沛**：拿 run records 跑 I2 → 出 E1/E2/E3 表。
4. **张歆洁**：Sepolia 就绪后启动 I3 每日实盘；同步修 `files[]` 与 `borrow_rate`。
5. **叶川 + 张沛**：R5 / R4 填数字；**张歆洁**：R2/R3 合稿。

## 6. 可选扩展（时间有余再做，不阻塞交付）

| 事项 | 归属 | 说明 |
|---|---|---|
| A8 表达力测量 | 叶川 | A 的信号映射回 `SignalPlan` 的失败率 |
| A' 对照组 | 叶川 | 分离输出契约与 PIT；3 周计划已砍，报告承认混淆 |
| C10 Dashboard | 张沛 | 五页展示 |
| I6 敏感性与稳健性 | 三人 | 换 horizon / 资产 / 复杂度预算 |
| L2 从 envelope 重建指标表 | 张沛 | 比「用已承诺的表」更强，需 B 线解码器接入 |
