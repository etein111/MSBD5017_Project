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
| 1 | 把 `ychuan/i1-orchestrator` 合入 main | 🟡 **PR #2 已开**（19 文件，+4813/−34，`MERGEABLE`/`CLEAN`） | 需一位队友 review；跨线改动 `verifier/levels.py` 请张沛确认 |
| 2 | 用 **rule 源**跑一版 I1 真实回放（CPU，无 GPU） | ✅ 已完成 | IS+OOS 共 104 信号/配置（B/C），C 从 B 复用；见 impl_log §5.9 |
| 3 | 用 **LLM 源**跑一版 I1（vLLM + guided JSON），带打点 | ✅ 已完成 | 作业 782414：真实 IS 数据 + Qwen2.5-7B，1 个信号，`verdict=complete`；打点在 `runs/i1-gpu-demo/` |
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
| 4 | I1 分支未合入（PR #2 已开） | I2 依赖的 run-record 生产者 | 叶川 + 一位 reviewer | review PR #2 → 合入；`verifier/levels.py` 需张沛签字 |
| 5 | 回填数据位置未交接 | 叶川的第 2 项 | 张歆洁 | 给出 B9 目录 + B3 数据集路径 |
| 6 | GPU 预算（19200 GPU·min） | LLM 源回放 | 叶川 | 跑前 `scripts/preflight.py --slurm`；先小样本 |

## 4. 跨线确认清单（勾掉即销项）

| # | 事项 | 状态 |
|---|---|---|
| 1 | `signal_id` = `abi.encodePacked`（129 字节），5 个向量逐字节一致 | ✅ C 线已确认，A 线 §8.4 可销项 |
| 2 | `borrow_rate` 标度与 A2 一致（1e27 ray → fraction） | ⬜ 待张歆洁 × 叶川核对 |
| 3 | `files[]` 必须含 `artifacts/metrics_table.json` | 🟡 I1 已强制并补上；B 线发布路径待改 |
| 7 | 文件摘要约定：B 用 `envelope_hash()`，C 用字节哈希 | 🟡 PR #2 已兼容两侧并有回归测试；**待张沛 review 后合入** |
| 4 | I2 的 L1 抽样规模写进 R4 | ⬜ 待张沛定 |
| 5 | 实盘窗口起始日（11-16）与信号节奏 | ⬜ 待张歆洁确认 |
| 6 | 回放与实盘的承诺时序分开报告（R2 风险） | ✅ 已在 R4 §5.6 / R5 §6.4 写明 |

## 5. 建议的开工顺序

1. **张沛**：Sepolia 部署（解 I3 的锁）→ `forge test` → 抽样规模决策。
2. **叶川**：合入 I1 分支 → 用 rule 源跑真实回放 → 交接 run records。
3. **张沛**：拿 run records 跑 I2 → 出 E1/E2/E3 表。
4. **张歆洁**：Sepolia 就绪后启动 I3 每日实盘；同步修 `files[]` 与 `borrow_rate`。
5. **叶川 + 张沛**：R5 / R4 填数字；**张歆洁**：R2/R3 合稿。

## 7. I1 真实运行（作业 782414）暴露的问题

2026-11-15 在 SuperPOD 上跑的一次真实链路（IS cutoff 18,259,265，2,894 envelope，Qwen2.5-7B，
verdict `complete`）。以下是**从产物里实际读出来的**问题，按是否阻塞 I2/I3 排序。

| # | 问题 | 证据 | 影响 | 责任 | 修法 |
|---|---|---|---|---|---|
| 1 | **`forward_return` 没算** | `12_run_record.json` 为 `null`；父数据集到 18,908,894，而 `horizon_end=18,266,565` 在其中 | I2 的 E2（命中率/收益）跑不了 | 叶川 | `i1_replay_from_dataset.py` 从父数据集取 entry 与 horizon 末的状态样本，算 `exit/entry−1` 写进 `meta.json`（不进 manifest） |
| 2 | **`commit_timestamp` 缺失** | `16_run_record_final.json` 为 `null` | E3 的秒级延迟不可测（块级延迟 = 100 可用） | 叶川 | `RecordingSubmitter` 回执带 `timestamp`（`cutoff_ts + 12×(block−cutoff)`） |
| 3 | **trialIndex 每个进程从 1 重置** | `trial_index=1`（`RecordingSubmitter(start_index=1)`） | DSR 的 `N` 跨 run 不可审计 | 叶川 + 张沛 | 回放用持久化计数器或按 `(config, cutoff, asset)` 派生；实盘用链上 `trialIndex` |
| 4 | **失败的 LLM 调用不计入 trial** | 每次调用是一次试验，但只有成功出记录才 +1 | `N` 被低估，deflation 偏乐观 | 张沛 + 叶川 | 用合约已有的 `commitTrial(hash)` 记录未产出信号的试验；I1 在 `ProfileError` 时也写 trial |
| 5 | **L1 每条 envelope 产生 2 条 check** | `15_verification.json` 833 KB / 5,820 条；2,894×2 | 5.5 万 envelope 的真实窗口会生成 11 万条，报告不可读 | 张沛 | 按计数聚合，只保留前 N 条失败明细（文件摘要检查已经这么做） |
| 6 | **`same_capture=true`** | `15_verification.json` notes | L1 不是独立证据 | 张沛 | C7 用两个实时 RPC 端点（脚本已支持 `--data-rpc/--independent-rpc`） |
| 7 | **`confidence` 跨模板不可比** | 结果 0.0153 = `|0.025317−0.01| / max(0.01,1)` | 报告里像"把握很小"；z-score 模板的分母又是 θ 本身 | 叶川 | 改成相对余量 `|lhs−rhs|/|rhs|`，或在定义里写明它只做模板内比较 |
| 8 | **首次模型调用 7.85 s（含 CUDA graph 捕获）** | `07_model_response.json` | 直接拿它算 E3 延迟会偏高 | 叶川 | 跑批前发一条 warmup，统计时剔除 |
| 9 | **θ 又等于默认值 0.01（1/1）** | `07_model_response.json` | 可能仍有阈值锚定，影响表达力结论 | 叶川（分析）+ 张沛（I2） | I2 统计 θ 与默认值重合率、跨 cutoff 分布 |
| 10 | **`manifest_uri` 是本地 `file://`** | `11_commit.json` | 第三方无法凭承诺取回数据集 | 叶川 + 张歆洁 | 把 bundle 发布到 GitHub release/IPFS 后用公开 URI 重跑承诺 |
| 11 | **`agent` 地址是占位符** | `i1_gpu_demo.verify_run` 用 `0xa1…` | 链上事件里的 agent 与真实签名者不一致 | 叶川（I3） | 用 `LedgerSubmitter` 返回的真实地址 |
| 12 | **`liquidity_change` 单窗口 −54%** | `04_table.json`（3600） | 可能是真实 LP 撤离，也可能是解码/单位问题 | 张歆洁 | B6 加一条：单窗口 `liquidity_change` 超阈值时抽查对应 Mint/Burn 日志 |
| 13 | **trace 的 bundle/artifacts 载荷列全部 2.9k 文件** | `14_bundle.json` 268 KB、`17_artifacts.json` 558 KB | 打点文件臃肿 | 叶川 | 回显已只列前 6 项；JSON 里可改为摘要 + 单独清单文件 |
| 14 | **preflight 的 GPU 预算检查在本账号不可用** | 集群 `sacctmgr show account` 权限拒绝 | 无法自动核对累计 GPU 分钟 | 叶川 | 改用 `sacct -A` 估算；或向管理员要只读权限；暂时人工记账 |
| 15 | **I1 的 `dataset_root` ≠ B9** | bundle 把指标表纳入 `files[]` | I2 必须用 I1 的 manifest，不能拿 `points.json` 对账 | 张歆洁 + 张沛 | B 线正式发布时同步包含指标表（见 §4 第 3 条） |

**2026-11-15 代码审查：** PR #2 提交前做了一轮 high-effort 审查，10 条发现全部属实并已修（窗口标签校验、C 不允许重新决策、trial 计数与时间戳、非 envelope 文件、只给一个 RPC、记录绑定、单点失败隔离、预算检查不可读、slurm preflight 漏 `--slurm`），每条有回归测试，486 passed。

**2026-11-15 已修（叶川）：** #1 前瞻收益由父数据集计算；#2 回执带区块时间戳；#3 `trials.json` 持久计数（B 的决策也占一个 trial）；#8 跑批前 warmup；#13 文件清单单独落盘；#14 预算上限可用 `GPU_LIMIT_MIN` 或默认 19200。
#4 部分解决：失败的调用会先占用一个 trial 号，但还没有链上 `commitTrial` 事件（等 I3）。

**结论：** 阻断 I2 的 #1–#3 已修；#4–#6 仍需张沛（trial 事件、L1 聚合、独立 RPC）。

## 6. 可选扩展（时间有余再做，不阻塞交付）

| 事项 | 归属 | 说明 |
|---|---|---|
| A8 表达力测量 | 叶川 | A 的信号映射回 `SignalPlan` 的失败率 |
| A' 对照组 | 叶川 | 分离输出契约与 PIT；3 周计划已砍，报告承认混淆 |
| C10 Dashboard | 张沛 | 五页展示 |
| I6 敏感性与稳健性 | 三人 | 换 horizon / 资产 / 复杂度预算 |
| L2 从 envelope 重建指标表 | 张沛 | 比「用已承诺的表」更强，需 B 线解码器接入 |
