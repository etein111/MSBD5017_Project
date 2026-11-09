# MSBD5017 项目执行计划

**项目：** Blockchain-Native AI Research Agent for On-Chain Crypto Quantitative Analysis
**对应：** `Q3_project_scope.md`（2026-09-25）
**版本：** v2.3 · 2026-11-08
**状态：** 可执行草案；Gate 0 评审后冻结接口与实验配置
**周期：** **3 周（21 天，2026-11-09 ~ 2026-11-29）**

---

## 0. 一页摘要

**研究问题（精炼后，保留原意）：**

> 给定链上承诺记录、公开的 dataset manifest 与公共链上历史状态，第三方能否独立验证：一个 AI 研究 agent 在产生信号时，只使用了其声明的 cutoff block 之前可用的信息？强制这种可验证性，对信号质量与系统成本的代价是什么？

**核心判断：** 链上承诺只能证明"某个 hash 在某个区块之前存在"，不能证明数据曾被使用、不能证明推理正确、不能排除模型权重内的记忆。因此本项目不把"上链"当作结论，而是把**可验证性的边界**当作研究对象，并用受控实验量化这条边界。

### 0.1 已冻结决策

| # | 决策 | 结论 |
|---|---|---|
| D1 | 团队 | 3 人，Track A/B/C 各一人 |
| D2 | 开发周期 | **3 周（21 天）**，按 §E.4 的 3 周排期 |
| D3 | 信号时点 | 历史回放（IS 3 个月 + OOS 3 个月）+ 实盘 **2 周** |
| D4 | 验证语义 | 确定性计划执行（LLM 只输出 `SignalPlan`） |
| D5 | 部署链 | Sepolia L1 测试网 |
| D6 | 报告语言 | **英文** |
| D7 | 成员信息 | Member 1 叶川（21317834）；Member 2 张歆洁（21360788，数据）；Member 3 张沛（21321823，验证） |
| D8 | 模型选型 | **7B 级、不微调**；主模型 **Qwen2.5-7B-Instruct**（官方 cutoff 口径「2024 年」，配合 2025 Q4 的 OOS 窗口仍成立）；Llama 3.1-8B 因 gated 权重无法获得授权，已排除；见 §E.1.1 |
| D9 | 人力投入 | 每人**每天约 2 小时**（AI 辅助开发），周末不停。单位统一为 **1 工作块 = 2 小时**；21 天中每人可用 19 块（Gate 0 占 2 块） |

**三个必须分开的机制：**

| 机制 | 它证明什么 | 它不证明什么 |
|---|---|---|
| Point-in-Time 强制（工具层 cutoff） | agent 的**已记录查询**都在 cutoff 之内；越界查询被拒绝并留痕 | agent 没有通过其他渠道获取信息；模型权重没有记忆未来 |
| 链上时序承诺 | 某 hash 在 commit block 之前已存在；顺序由链上时间戳给出 | hash 的原像就是实际使用的数据；数据在 cutoff 时点"可被 agent 获取" |
| 独立数据验证 | manifest 中的每个 envelope 与声明块高的规范链状态一致 | operator 没有同时使用未承诺的数据；推理过程正确 |

### 0.2 核心与额外（3 周）

| 类别 | 内容 | 处理 |
|---|---|---|
| **核心（必须完成）** | Gate 0；A / B / C + L；2 资产；6 基础指标；IS 2023 Q4 + OOS 2025 Q4；2 周实盘；原子合约 + Sepolia；验证器 L0–L3；E1 + E3 + E4；英文报告；CLI 验证 | 3 周内必须跑通 |
| **额外（有余量才做）** | A' 校准；表达力测量（A8）；敏感性分析（I6）；自由组合 DSL（模板化之外）；回放窗口延长至 6 个月/窗口；第三个资产 LINK；Dashboard；IPFS / EAS；PBO / CSCV；手续费敏感性；三段式状态机；公共验证页 | 第 3 周有余量再做；不做不影响主结论 |

**判断规则：** 任何任务如果不在"核心"行里，就不进入关键路径；时间不够直接跳过，报告里写"未做"即可。

**人力前提（很重要）：** 三人每人每天约 **2 小时**、AI 辅助开发。所有工作量按 **1 工作块 = 2 小时** 计，容量 19 块/人。这个折算对写代码与写文档成立，对**等待类**任务（RPC 回填、模型下载、交易确认）不成立——所以这类任务必须在第一天挂到后台，人不守着（见 §E.3 的"压得动/压不动"表）。

**交付物：** 一个可运行的 end-to-end 系统（Agent + PIT 数据管线 + 合约 + 四级验证器 + 评估），以及一份明确区分"证明了什么/没证明什么"的 8–10 页英文报告。

---

# Part A — 对原 proposal 的批判性评审

## A.1 已经强的部分

1. **研究问题选得准**：把"可审计性"本身当作对象，而不是假设。2026 年文献都在做链下泄漏控制，但没人让控制本身变成第三方可查。
2. **边界声明清晰**：paper trading、不声称盈利、不做链上执行、不做高频——这让项目在课程尺度内可交付。
3. **方法论承诺 (a)(b)(c) 已经接近正确的表述**，尤其是 (c) 承认"只证明所述输入被及时承诺，不证明推理正确"。
4. **团队分工与系统模块天然对齐**：agent / data / verification 三条线。

## A.2 技术错误或模糊之处

| # | 问题 | 为什么是问题 | 修正 |
|---|---|---|---|
| 1 | "committed before the signal is counted" 未定义"counted" | 承诺在 horizon 结束后也可能被说成"before counted"，时序证明失效 | 定义四个块：`cutoff_block ≤ entry_block < horizon_end_block`，并要求 `commit_block < horizon_end_block`；实盘模式进一步要求 `commit_block ≤ entry_block` |
| 2 | "from on-chain records **alone**" | 验证还需要 manifest 文件与公共 RPC 历史状态，不是"仅链上" | 改为"链上记录 + 公开 manifest + 公共链上历史"；在威胁模型里明确 manifest 可用性是信任点 |
| 3 | 数据集 hash 上链不能证明数据可用时间 | 可以先获取未来数据、再补一个 hash | 工具层 PIT 强制 + envelope 级 `(block_number, block_hash, query, response_hash)` + 第三方按块重取 |
| 4 | "analysis-step hash" 不能证明 LLM 推理 | 只能证明某段文本/计划存在；模型内部过程不可见 | 把"承诺验证"与"计算复现"分开；只对**确定性执行层**做 bit-exact 复现，LLM 只记录指纹 |
| 5 | A/B 两组设计有混淆 | A 与 B 的差异同时包含 PIT 强制、输出契约、锚定三件事 | 改为 A / B / C 三组（B 与 C 共享产物），必要时加 A' 与 L |
| 6 | IS/OOS 性能差直接当泄漏证据 | 也可能来自过拟合、 regime change、样本波动 | 增加**泄漏注入正对照** L；IS/OOS 差只作为描述性"泄漏特征"，不作为因果证明 |
| 7 | "on-chain data only" 但引用 Dune/DefiLlama | 聚合器的历史输出不可按块复现，破坏 provenance 主张 | 主数据源只用原始 RPC（`eth_call`/`eth_getLogs` at pinned block）；聚合器只做交叉校验 |
| 8 | verifiability rate 对 A 恒为 0 | 指标退化为同义反复 | 定义 `V_commit`、`V_partial`、`V_complete` 三个率，并为 A 报告 `V_posthoc` |
| 9 | 样本量未估算 | 周频信号在课程期内不足 30 个，DSR 与 CI 都不可靠 | 做功效分析；MVRS 目标 ≥ 100 信号/配置、扩展目标 ≥ 200；实盘 ≥ 24；明确不做显著性声明 |

## A.3 缺失的内容

- **工具层的 PIT 强制**（拒绝未来块查询、记录所有调用）；
- **泄漏注入正对照**（验证器能否真的抓到违规）；
- **代码版本 / 依赖锁 / 模型指纹** 进入 manifest；
- **四级验证分层**（时序 / 数据完整性 / 管线复现 / 信号一致）；
- **失败分类学**（缺 manifest、hash 不符、块序非法、数据不可得、复现失败、信号不符）；
- **基线的防泄漏构造**；
- **演示设计**（如何让评委在 5 分钟内看到验证在起作用）；
- **明确的 MVRS 与可选扩展边界**。

## A.4 应当简化的内容

- **不要**做三笔交易的 `INIT → DATA_COMMITTED → ANALYSIS_COMMITTED → SIGNAL_COMMITTED` 状态机作为默认。所有产物由同一个 operator 链下生成，分三笔交易只增加 gas 与失败面，不增加可验证性。默认用**原子 commit**；状态机保留为可选模式，并在报告中解释为何不需要它。
- **不要**做 zkML / opML / TEE / ERC-8004 reputation / DAO / 代币化。它们与"第三方独立复核"的叙事冲突或成本不匹配。
- **不要**做持仓集中度、gas 费预测等难以从原始 RPC 稳定计算的指标。
- **不要**引入 LangGraph 作为硬依赖。单 agent 的顺序流程用显式 Python 状态机更可控、更可复现。

## A.5 研究问题是否要改

**不改主问题，只加精确限定。** 原问题的动机与贡献成立；需要修的是"alone"和"timing"的表述。建议最终表述：

> Given on-chain commitment records, a publicly retrievable dataset manifest, and public chain history, can a third party independently verify that an AI research agent produced a signal using only information available at or before its declared cutoff block — and what does enforcing this verifiability cost in signal quality and system resources?

---

# Part B — 精炼后的研究设计

## B.1 研究目标

1. **O1 可验证性**：构建一个系统，使第三方能从链上事件 + manifest + 公共 RPC 独立完成四级验证。
2. **O2 边界刻画**：明确每级验证证明了什么、仍依赖哪些信任假设。
3. **O3 泄漏检测**：用泄漏注入正对照，证明验证器能抓到时序违规，并区分"泄漏"与"泛化失败"。
4. **O4 代价量化**：测量 PIT 强制与链上锚定各自的成本。输出契约的单独成本需要 A' 对照组，列为额外设计（§0.2）；不做时报告只给 A vs B 的合并效应。

## B.2 可检验假设

| ID | 假设 | 主要观测量 | 预期方向（可被推翻） |
|---|---|---|---|
| H1 | 完整锚定配置 C 的 `V_complete ≥ 0.9`，剩余失败可归入预定义失败类别 | `V_complete`、失败分布 | 支持则说明工程可交付；不支持则定位到具体层级 |
| H2 | B 与 C 共享同一产物时，信号质量差为 0；锚定的代价只在 gas/延迟 | B vs C 的命中率差、gas、延迟 | 若出现差异，说明锚定流程引入了选择或时序偏差 |
| H3 | PIT 强制（A→B）会降低 IS 表现、对 OOS 影响较小，从而缩小 IS−OOS 差距 | `Δ = perf_IS − perf_OOS` | 若 Δ 不缩小，说明泄漏不是主因或样本不足 |
| H4 | 泄漏注入配置 L 的时序违规被验证器 100% 检出，且 L 的 IS 表现高于 B | 检出率、L 的 IS/OOS | 若漏检，说明验证器设计有缺口 |
| H5 | （仅在做出 A' 时可检验）输出契约（A→A'）是信号质量代价的主要来源，PIT 本身代价较小 | A vs A' vs B 的质量差 | 3 周周期下 A' 为额外设计；不做则 H5 记为 untested，只报告 A vs B 的合并效应 |

**说明：** 假设方向是预注册的，但结果无论正负都报告。样本量不足时只报告效应量与 CI，不做显著性声明。

## B.3 配置设计（解决 A/B 混淆）

| 配置 | PIT 强制 | 输出契约 | 链上锚定 | 用途 |
|---|---|---|---|---|
| **A** | 否 | 自由文本分析 | 否 | 现状基线（原 proposal 的 A） |
| **A'**（3 周周期下砍掉） | 否 | 类型化 `SignalPlan` | 否 | 原本用于隔离"输出契约"；时间不足，只在报告中承认混淆 |
| **B** | 是 | 类型化 `SignalPlan` | 否 | 隔离 PIT 强制的效果 |
| **C** | 是 | 类型化 `SignalPlan` | **是**（复用 B 的产物） | 完整系统 |
| **L**（正对照） | **故意违反**：允许 cutoff 之后的数据窗口 | 类型化 `SignalPlan` | 可选 | 验证器检出能力与泄漏效应 |

**A' 是什么（一句话）：** 它是"只把输出从自由文本换成结构化计划，其余什么都不变"的对照组。

- **A vs A'**：两者都不做 PIT、都不上链，唯一差别是输出契约 → 测出"被迫写成 `SignalPlan`"损失了多少表达力。
- **A' vs B**：两者都用结构化计划，唯一差别是 PIT 开关 → 测出"时点强制"本身的代价。
- **B vs C**：同一份产物，唯一差别是上链 → 测出"锚定"的代价。

如果只做 A vs B，差异里同时混有"输出契约"和"PIT"两件事，无法归因。**3 周周期下 A' 属于额外设计，默认不做**；报告里承认 A vs B 的混淆，并用 B vs C（纯锚定）与 B vs L（纯泄漏）两个干净对照支撑主结论。若第 3 周有余量，再用 1 资产 × 4 周补一个 A' 校准。

**关键设计：C 复用 B 的产物。** B 先运行并产出 `(datasetRoot, planHash, signalHash)`；C 只负责把这些产物在 horizon 结束前上链。这样 B vs C 是**纯粹的锚定对照**，不受 LLM 非确定性干扰。

**比较能回答什么：**

- **A vs B**：PIT 强制 + 输出契约的合并效应（承认混淆；若做 A' 则可分解）。
- **A vs A'**：输出契约（表达力）的代价。
- **A' vs B**：PIT 强制的净效应。
- **B vs C**：链上锚定的净效应（预期为 0 质量差，只有成本）。
- **B vs L**：泄漏的因果效应（正对照）。

## B.4 贡献声明

1. **PIT provenance 的可验证构造**：envelope 级 `(chain_id, block_number, block_hash, query_spec, response_hash)`，使第三方可在任意独立 RPC 上按块重取并比对；比"承诺一个数据集 hash"强，因为块高给出独立时间坐标。
2. **确定性执行层**：LLM 只产出类型化 `SignalPlan`，执行器是版本化纯函数；使 `signalHash` 可被 bit-exact 重算，解决"LLM 不可复现"导致的验证空洞。
3. **验证边界的分层刻画**：四级验证 + 每级"证明/不证明"表，明确链上承诺不能替代推理审计。
4. **泄漏注入正对照**：用故意违规的配置检验验证器，而不是只报告"我们的系统通过了"。
5. **代价分解**：PIT、输出契约、锚定三者的成本分开测量；链上 trial 计数使 deflation 的 N 可审计（A 的 N 只能自报）。

## B.5 有效性威胁（Threats to Validity）

| 类型 | 威胁 | 处理 |
|---|---|---|
| 内部 | A/B 混淆 | 三组设计 + C 复用 B 产物；可选 A' 分解 |
| 内部 | LLM 非确定性 | 固定模型 ID、temperature=0、prompt hash、每次调用记录指纹；只对执行器做精确复现 |
| 内部 | 数据 provider 差异 | 双 provider 交叉校验；验证器用与生产不同的 provider |
| 外部 | 美股 benchmark 结论迁移到 crypto | 只借方法，不比较数值；说明市场结构差异 |
| 外部 | 模型权重内记忆 | 明确声明不可排除；用 IS/OOS 与 L 做间接观测 |
| 统计 | 样本小、信号跨资产相关 | 按日 block bootstrap；报告有效样本与 CI；不做强显著性声明 |
| 构造 | "验证通过"依赖 manifest 可得 | manifest 内容寻址 + 公开托管；把可用性失败与完整性失败分开报告 |
| 构造 | 回放模式的承诺晚于信号 | 回放与实盘分开报告；只有实盘能支持"承诺先于结果"的强 claim |

---

# Part C — 系统架构

## C.1 总体架构

```mermaid
flowchart LR
  subgraph DC["Ethereum mainnet（archive RPC）"]
    RPC[(Archive node)]
  end

  subgraph TB["Track B — PIT 数据与 Provenance"]
    F[Fetcher<br/>block-pinned] --> CAS[(CAS<br/>sha256)]
    CAS --> MB[Manifest builder<br/>JCS + datasetRoot]
    MB --> PITV[PIT validator<br/>block/time/finality]
    PITV --> PUB[Publish<br/>IPFS / git tag]
  end

  subgraph TA["Track A — Agent 与确定性管线"]
    TL[Tool layer<br/>cutoff guard + call log] --> MT[MetricsTable]
    MT --> PL[LLM Planner]
    PL --> SP[SignalPlan<br/>typed DSL]
    SP --> EX[Deterministic executor<br/>pure function]
    EX --> SR[SignalRecord]
  end

  subgraph TC["Track C — 链上锚定与验证"]
    SC[SignalLedger.sol]
    IDX[Event indexer]
    VER[Verifier L0–L3]
    EVAL[Evaluation]
  end

  RPC --> F
  PUB -->|manifestURI| SC
  MB -->|datasetRoot| SC
  SP -->|planHash| SC
  SR -->|signalHash| SC
  SC --> IDX --> VER
  PUB -->|manifest| VER
  RPC -->|independent re-fetch| VER
  SR --> EVAL
  VER --> EVAL
```

## C.2 模块 1：链上数据获取

### 数据源评估

| 来源 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| **Ethereum archive RPC**（Alchemy 免费档） | 可按任意块高重放；archive 免费；与"第三方可独立重取"一致 | 免费档 `eth_getLogs` 限 500 块/次；30M CU/月 | **主数据源** |
| 第二家 RPC（publicnode / Ankr / drpc） | 独立实现，用于交叉校验 | 速率限制、稳定性不一 | **验证器专用** |
| Dune | SQL 灵活、聚合方便 | 历史结果不可按块复现；免费档 credit 限制 | 仅 sanity check |
| The Graph / Subsquid | 事件索引方便 | subgraph 版本会变，历史输出不保证一致 | 不作为主源 |
| DefiLlama | TVL/volume 现成 | 聚合口径不透明，不可按块重放 | 仅交叉参考 |

**硬规则：** 进入 manifest 的每一个数值，必须能由 `(method, params, block_number)` 在任意 archive RPC 上重放得到。聚合器数据一律不进入 manifest。

### 数据获取的采样策略与 CU 预算（决定方案是否可负担）

指标的"窗口"不能靠逐块 `eth_call` 实现——6 个月窗口约 158 万块，逐块取 `slot0()` 就是 158 万次调用，免费档直接爆配额。实现方式固定为：

| 数据 | 取法 | 成本 |
|---|---|---|
| 价格 / 成交量 / 净流入 | `eth_getLogs` 抓 `Swap` 事件，按块排序后聚合成序列 | 500 块/页 → 6 个月约 3,160 页/池；两池约 6,300 次调用 |
| 流动性深度 | `eth_getLogs` 抓 `Mint`/`Burn`，叠加 `liquidity()` 快照 | 同量级 |
| 状态快照 | `eth_call` 在**固定采样点**取 `slot0`/`liquidity`/Aave 储备 | 每 100 块 1 次 → 约 15,800 次 |
| 信号时点复核 | `eth_call` 在 entry block 精确取一次 | 每信号 1–2 次，可忽略 |

**采样粒度写入 `metrics/1.0`**：序列每 100 块一个样本（3600 块窗口 = 36 个点，足够算 mean/std/zscore）。粒度是版本化的，改粒度等于换指标定义，必须重新生成 manifest。

**CU 粗算：** 6 个月回填 ≈ 40k 次调用 × 平均 30–75 CU ≈ **2–3M CU**，在 30M/月以内；实盘两周可忽略。B1 的吞吐测试要实测这个数并记录在 `docs/`.

**必须第一天验证的假设：** 免费档是否能读 archive 历史状态。若不支持，退路依次为：publicnode/drpc 公共 archive → Alchemy 付费档（约 $49/月）→ 缩短回放窗口到 2025 Q4 单窗口（并在报告中声明）。

### 资产选择标准

- DEX 流动性足够深（Uniswap V3 主池日交易量 > $10M）；
- 有可靠的 USD 计价路径（USDC 池）；
- 在 2025–2026 全窗口有连续数据；
- 数量固定为 **2**（3 周周期下的裁剪），避免选择偏差。

**建议：** ETH/USDC、WBTC/USDC（均取 Uniswap V3 主池）。LINK 留作 stretch。

### 指标集与经济理由

| 指标 | 计算方式（pinned block） | 经济理由 |
|---|---|---|
| `spot_price` | Uniswap V3 `slot0()` + token decimals | 基准价格 |
| `price_momentum` | 过去 W 块的 `spot_price` 变化率 | 趋势延续/反转 |
| `dex_volume_usd` | 过去 W 块 `Swap` 事件的 USD 名义额 | 关注度与流动性消耗 |
| `liquidity_depth` | `liquidity()` 与当前 tick 附近储备 | 冲击成本、脆弱性；`liquidity_change` 由它派生 |
| `net_flow_usd` | 按方向汇总的 swap 净额（买−卖） | 资金流向 |
| `borrow_rate` | Aave V3 `getReserveData()` 的 variable borrow rate | 杠杆成本、风险偏好 |

**6 个基础指标**；`liquidity_change`、`net_flow_z`、`volume_z` 等作为派生量在执行器中计算，不单独进入 manifest。窗口 W 固定为 3600 块（约 12 小时）与 7200 块（约 24 小时）两档，写入 `metrics/1.0` 版本。

### 数据质量与缺失处理

- token decimals 从合约读取并缓存；
- proxy 合约解析实现地址（USDC 等）；
- `Swap` 事件用 `amount0/amount1` 符号判断方向，不用 `sender` 猜测；
- 缺块/重组：等待 2 epoch（约 13 分钟）后视为 finalized；未 finalize 的块不进入 manifest；
- 缺失值：不插值；该信号标记为 `DATA_INCOMPLETE` 并计入失败统计。

## C.3 模块 2：PIT 数据集构建器

### Dataset Manifest schema

```json
{
  "schema_version": "dataset-manifest/1.0",
  "dataset_id": "ds-eth-2025-07-01",
  "chain_id": 1,
  "assets": ["ETH"],
  "start_block": 22800000,
  "end_block": 22843200,
  "cutoff_block": 22843200,
  "cutoff_block_hash": "0x...",
  "feature_defs_version": "metrics/1.0",
  "query_version": "queries/1.0",
  "processing_code_hash": "0x...",
  "canonicalization": "RFC8785-JCS",
  "hash_algorithm": "sha256",
  "files": [
    { "path": "envelopes/0001.json", "sha256": "0x..." }
  ],
  "dataset_root": "0x...",
  "storage": "ipfs://bafy... | https://..."
}
```

**规则：**

- `dataset_root = sha256(join("\n", f"{path}:{sha256}" for sorted(files)) + "\n")`；
- canonicalization 版本写在制品内部；验证器遇到未知版本必须**拒绝**，不得静默降级；
- `processing_code_hash` = git commit + 依赖 lockfile 的 hash；
- `provider`、`fetched_at` 等观测元数据**不进入** envelope hash。

### DataEnvelope

```json
{
  "schema_version": "data-envelope/1.0",
  "chain_id": 1,
  "block_number": 23100000,
  "block_hash": "0x...",
  "block_timestamp": 1760000000,
  "method": "eth_call",
  "params": { "to": "0x...", "data": "0x...", "tag": "0x..." },
  "response": { "...": "..." },
  "provider": "alchemy",
  "fetched_at": "2026-11-08T00:00:00Z"
}
```

### Python 伪代码

```python
# data/build.py
def build_dataset(spec: DatasetSpec) -> Manifest:
    cutoff = get_finalized_block(spec.chain_id)
    assert cutoff.number <= spec.max_block

    envelopes = []
    for q in spec.queries:
        assert q.block_range.end <= cutoff.number, PITViolation(q)
        resp = rpc_call_at(q.method, q.params, q.block_range, provider=spec.provider)
        env = DataEnvelope(
            chain_id=spec.chain_id,
            block_number=q.block_range.end,
            block_hash=get_block_hash(q.block_range.end),
            block_timestamp=get_block_timestamp(q.block_range.end),
            method=q.method,
            params=q.params,
            response=resp,
        )
        envelopes.append(env)

    files = [write_cas(e) for e in envelopes]          # path + sha256
    root = sha256_of_manifest_files(files)
    return Manifest(..., files=files, dataset_root=root)
```

```python
# data/pit.py
def check_pit(manifest: Manifest, commit_block: Block) -> PITResult:
    cutoff = manifest.cutoff_block
    return PITResult(
        block_exists=chain_has_block(manifest.chain_id, cutoff, manifest.cutoff_block_hash),
        finalized=commit_block.number - cutoff >= FINALITY_DEPTH,
        cutoff_before_commit=manifest.cutoff_block_timestamp < commit_block.timestamp,
        entry_after_cutoff=manifest.entry_block >= cutoff,
        horizon_after_entry=manifest.horizon_end_block > manifest.entry_block,
    )
```

### 快照存储与版本管理

- 本地 CAS：`cas/<sha256>`，只读；
- 发布：IPFS（Pinata）或公开 git tag + HTTPS；两者都记录在 `storage`；
- 版本：`dataset_id` 含资产与起始日期；任何重算产生新 `dataset_root`，不覆盖旧版本；
- 历史重建：第三方只需 manifest + 公共 RPC，不需要 operator 的任何服务。

## C.4 模块 3：AI 研究 Agent

### 设计原则

- **LLM 负责解释与结构化决策，Python 负责一切数值计算**；
- **工具层是唯一的链上访问入口**，所有查询带 `as_of_block`，超过 cutoff 直接拒绝并抛 `PITViolation`；
- **LLM 不接触原始 JSON-RPC**，只接触 `MetricsTable` 与工具摘要；
- **执行器是纯函数**，输入 `(plan, metrics, executor_version)`，输出 `Signal`。

### 工具定义

| 工具 | 输入 | 输出 | 职责 | PIT 检查 |
|---|---|---|---|---|
| `get_block_context` | `block_number` | hash, timestamp, base_fee | 上下文 | `block ≤ cutoff` |
| `get_token_metrics` | `asset, as_of_block, window` | price, momentum, volume | 市场 | 区间末端 ≤ cutoff |
| `get_liquidity_metrics` | `pool, as_of_block, window` | depth, Δdepth, spread proxy | 流动性 | 区间末端 ≤ cutoff |
| `get_capital_flows` | `pool, as_of_block, window` | net_flow, swap_count | 资金流 | 区间末端 ≤ cutoff |
| `get_protocol_metrics` | `protocol, asset, as_of_block` | borrow_rate, utilization | 杠杆成本 | `block ≤ cutoff` |
| `calculate_indicators` | `series, ops` | derived series | 确定性计算 | 无 RPC |
| `generate_signal` | `plan` | `SignalRecord` | 校验 DSL + 执行 | plan 的 cutoff |

每次工具调用写入 `runs/<run_id>/tool_calls.jsonl`：

```json
{"seq": 1, "tool": "get_token_metrics", "args": {...},
 "as_of_block": 23100000, "allowed": true,
 "request_hash": "0x...", "response_hash": "0x..."}
```

### Agent 工作流

```mermaid
sequenceDiagram
  participant O as Orchestrator
  participant T as Tool layer（PIT guard）
  participant D as Dataset builder
  participant L as LLM Planner
  participant X as Executor
  participant C as SignalLedger

  O->>O: 选择 cutoff（finalized）
  O->>D: build_dataset(spec)
  D-->>O: manifest + datasetRoot
  O->>T: 请求 MetricsTable
  T->>T: 拒绝 > cutoff 的查询
  T-->>O: metrics + tool_calls.jsonl
  O->>L: metrics + plan JSON Schema
  L-->>O: SignalPlan
  O->>O: schema 校验 + 复杂度预算 + lag 非负
  O->>X: execute(plan, metrics)
  X-->>O: SignalRecord
  O->>C: commit(datasetRoot, planHash, signalHash, ...)
  C-->>O: event SignalCommitted
```

### SignalPlan DSL v1.0

```json
{
  "schema_version": "signal-plan/1.0",
  "plan_id": "uuid",
  "created_at_block": { "chain_id": 1, "block_number": 23100000, "block_hash": "0x..." },
  "asset": "ETH",
  "horizon_blocks": 7200,
  "features": [
    { "id": "f1", "metric": "net_flow_usd", "window_blocks": 3600 },
    { "id": "f2", "metric": "liquidity_change", "window_blocks": 3600 },
    { "id": "f3", "metric": "price_momentum", "window_blocks": 7200 }
  ],
  "transforms": [
    { "id": "t1", "op": "zscore", "input": "f1", "window": 7200 },
    { "id": "t2", "op": "pct_change", "input": "f2", "periods": 3600 }
  ],
  "rule": {
    "type": "threshold",
    "conditions": [
      { "lhs": "t1", "op": ">", "rhs": 1.5 },
      { "lhs": "t2", "op": "<", "rhs": 0.0 }
    ],
    "combine": "all",
    "action": { "direction": "BUY" }
  },
  "reasoning_text": "自由文本，不进入 signal hash"
}
```

**硬约束（schema 层强制）：**

- 所有 `window_blocks` / `periods` ≥ 0；
- 禁止引用 `created_at_block` 之后的数据；
- 算子白名单：`mean, std, zscore, pct_change, diff, rolling_max, rolling_min, rank, ratio`；
- 复杂度预算：`features ≤ 8`、`transforms ≤ 12`、`conditions ≤ 6`；超限拒绝并计数；
- `reasoning_text` 不进入 `signal_hash`，避免"解释"影响可复现性。

**3 周周期下的收紧（A4）：** 规划器只在 **6–8 个预置计划模板**中选择并填写阈值，自由组合上述 DSL 列为额外设计（§0.2）。这样做的三个理由：schema 失败率更低、`plan_hash` 的取值空间可枚举（便于第三方审计与 trial 计数）、7B 模型的表达力与任务匹配。模板本身作为 `feature_defs_version` 的一部分被哈希，改动模板等于换版本。

### Signal 输出 schema

```json
{
  "schema_version": "signal/1.0",
  "signal_id": "0x...",
  "asset": "ETH",
  "direction": "BUY | SELL | HOLD",
  "horizon_blocks": 7200,
  "confidence": 0.0,
  "evidence": [
    { "feature": "net_flow_z", "value": 1.82 },
    { "feature": "liquidity_change_1h", "value": -0.031 }
  ],
  "dataset_id": "ds-eth-2025-07-01",
  "cutoff_block": 23100000,
  "entry_block": 23100000,
  "signal_timestamp": "2026-11-08T00:00:00Z",
  "plan_hash": "0x..."
}
```

`signal_id = keccak256(abi.encode(plan_hash, dataset_root, asset, direction, entry_block))`。

### 防越界访问

1. 工具层是唯一 RPC 入口；LLM 无网络权限。
2. 每个工具先校验 `as_of_block ≤ cutoff`，越界抛 `PITViolation` 并记录。
3. `eth_getLogs` 的 `toBlock` 强制 ≤ cutoff。
4. `generate_signal` 再次校验 plan 的 `created_at_block == cutoff`。
5. 运行结束后，`tool_calls.jsonl` 的 `allowed=false` 计数进入报告（应为 0，L 配置除外）。

## C.5 模块 4：链上锚定合约

### 状态机（默认：原子模式）

```
(none) --commitSignal--> COMMITTED --settle--> SETTLED
```

**为什么不做三段式：** 数据集、计划、信号都由同一 operator 链下生成；分成三笔交易只能证明"operator 按顺序发了三笔交易"，不能证明"产物按顺序生成"。真正有信息量的是 `data_cutoff_block < entry_block < horizon_end_block` 与 `commit_block < horizon_end_block`。三段式保留为可选模式（`commitData` / `commitAnalysis` / `commitSignal`），用于演示，不作为默认。

### Solidity 结构

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

contract SignalLedger {
    enum Status { NONE, COMMITTED, SETTLED }

    struct Commitment {
        bytes32 datasetRoot;
        bytes32 planHash;
        bytes32 signalHash;
        bytes32 codeHash;          // executor + metrics 版本
        bytes32 dataCutoffBlockHash;
        uint64  dataChainId;
        uint64  dataCutoffBlock;
        uint64  entryBlock;
        uint64  horizonEndBlock;
        uint64  committedAtBlock;
        uint32  trialIndex;
        Status  status;
    }

    mapping(bytes32 => Commitment) private _commitments;
    mapping(address => uint32) private _trialCount;
    mapping(bytes32 => bool) private _usedSignalId;

    event SignalCommitted(
        bytes32 indexed signalId,
        address indexed agent,
        bytes32 datasetRoot,
        bytes32 planHash,
        bytes32 signalHash,
        bytes32 codeHash,
        uint64  dataChainId,
        uint64  dataCutoffBlock,
        bytes32 dataCutoffBlockHash,
        uint64  entryBlock,
        uint64  horizonEndBlock,
        uint32  trialIndex,
        string  manifestURI
    );

    event SignalSettled(
        bytes32 indexed signalId,
        bytes32 outcomeHash,
        int8    realizedDirection
    );

    event TrialCommitted(
        address indexed agent,
        bytes32 indexed trialHash,
        uint32  trialIndex
    );

    function commitSignal(
        bytes32 signalId,
        bytes32 datasetRoot,
        bytes32 planHash,
        bytes32 signalHash,
        bytes32 codeHash,
        uint64  dataChainId,
        uint64  dataCutoffBlock,
        bytes32 dataCutoffBlockHash,
        uint64  entryBlock,
        uint64  horizonEndBlock,
        string calldata manifestURI
    ) external returns (uint32 trialIndex);

    function commitTrial(bytes32 trialHash) external returns (uint32 trialIndex);

    function settle(bytes32 signalId, bytes32 outcomeHash, int8 realizedDirection) external;

    function getCommitment(bytes32 signalId) external view returns (Commitment memory);
    function getTrialCount(address agent) external view returns (uint32);
}
```

### 校验条件

- `signalId` 未使用（防重放）；
- `datasetRoot / planHash / signalHash / codeHash` 非零；
- `dataCutoffBlockHash` 非零；
- `dataCutoffBlock < entryBlock`（实盘还要求 `committedAtBlock <= entryBlock`）；
- `entryBlock < horizonEndBlock`；
- `horizonEndBlock - entryBlock` 在 `[MIN_HORIZON, MAX_HORIZON]`（如 100–216000 块）；
- `status == NONE`；
- `settle` 只能在 `block.number > horizonEndBlock` 后调用，且只能一次。

### 链上 vs 链下

| 内容 | 位置 | 理由 |
|---|---|---|
| `datasetRoot`, `planHash`, `signalHash`, `codeHash` | 链上 | 32 字节，需时序 |
| `dataCutoffBlock`, `blockHash`, `entryBlock`, `horizonEndBlock` | 链上 | 时序验证必需 |
| `agent`, `trialIndex`, `status` | 链上 | 身份、计数、状态 |
| `manifestURI` | 事件（不进 storage） | calldata 比 storage 便宜 |
| manifest 文件、envelopes | 链下 CAS/IPFS | 体积大 |
| plan JSON、signal JSON、metrics table | 链下 | 体积大，hash 上链 |
| `tool_calls.jsonl`、LLM 原始输出 | 链下 | 审计用，单独 hash |
| `reasoning_text` | 链下 | 不参与 signal hash |

### Gas 估算（Sepolia 免费；部署到 L2 时参考）

| 操作 | 估算 gas | 说明 |
|---|---|---|
| `commitSignal` | 120k–180k | 6–8 个 storage slot + event |
| `commitTrial` | 40k–60k | 1 个 counter + event |
| `settle` | 30k–50k | 1 个 slot + event |

## C.6 模块 5：独立验证器

### 四级验证

| 层级 | 检查 | 需要什么 | 证明了什么 | 仍依赖什么 |
|---|---|---|---|---|
| **L0 时序** | cutoff block 存在且 finalized；`cutoff_ts < commit_ts`；`cutoff < entry < horizon_end`；`commit < horizon_end` | 链上事件 + 区块头 | 声明的输入时点早于承诺，承诺早于结果 | Sepolia 时间戳可信；区块未重组 |
| **L1 数据完整性** | 每个 envelope 在独立 RPC 上按块重取，JCS hash 一致；block_hash 属规范链 | manifest + 公共 RPC | 承诺的数据与链上历史一致 | manifest 可用；RPC 诚实（双 provider 缓解） |
| **L2 管线复现** | `planHash` 匹配；`codeHash` 匹配；`execute(plan, metrics)` 重算 | plan + 执行器 + code | 信号是所述计划的确定性输出 | 执行器版本可获取；代码未后门 |
| **L3 信号一致** | `signalHash` 匹配；字段与计划一致 | signal JSON | 信号未被替换 | L0–L2 成立 |

**部分验证 vs 完整验证：**

```
V_commit      = 有链上承诺的信号 / 总信号
V_partial     = 通过 L0 + L1 的信号 / 已承诺信号
V_complete    = 通过 L0–L3 的信号 / 已承诺信号
V_posthoc(A)  = 事后公开全部输入后仍可重构的 A 信号 / A 总信号
```

### 失败分类学

| 代码 | 含义 | 层级 |
|---|---|---|
| `MISSING_MANIFEST` | URI 不可达或内容缺失 | L1 |
| `HASH_MISMATCH` | envelope 重取后 hash 不符 | L1 |
| `BLOCK_ORDER_INVALID` | `cutoff ≥ entry` 或 `entry ≥ horizon_end` | L0 |
| `NOT_FINALIZED` | cutoff 块未达 finality | L0 |
| `DATA_UNAVAILABLE` | RPC 无法提供该块数据 | L1 |
| `PROVIDER_DIVERGENCE` | 两家 RPC 结果不一致（单独报告，不直接判篡改） | L1 |
| `CODE_VERSION_UNKNOWN` | `codeHash` 对应的执行器不可得 | L2 |
| `PIPELINE_REPLAY_FAILED` | 执行器重算失败（异常/NaN/预算超限） | L2 |
| `SIGNAL_MISMATCH` | 重算信号与承诺不符 | L3 |
| `PIT_VIOLATION` | 工具调用越界（L 配置应出现） | L0/L1 |

### 验证器伪代码

```python
# verifier/verify.py
def verify(signal_id: str, providers: list[RpcProvider]) -> Report:
    ev = indexer.get(signal_id)
    manifest = fetch_manifest(ev.manifest_uri)

    l0 = check_temporal(ev, manifest, providers)
    if not l0.ok:
        return Report(signal_id, l0, None, None, None)

    l1 = check_envelopes(manifest, providers)
    if not l1.ok:
        return Report(signal_id, l0, l1, None, None)

    l2 = replay_pipeline(ev, manifest)
    if not l2.ok:
        return Report(signal_id, l0, l1, l2, None)

    l3 = check_signal(ev, l2.signal)
    return Report(signal_id, l0, l1, l2, l3)


def check_temporal(ev, manifest, providers):
    cutoff = manifest.cutoff_block
    canon = providers[0].get_block(manifest.chain_id, cutoff)
    return Checks(
        block_exists=canon.hash == manifest.cutoff_block_hash,
        finalized=ev.committed_at_block - cutoff >= FINALITY_DEPTH,
        cutoff_before_commit=manifest.cutoff_timestamp < ev.commit_timestamp,
        order_ok=manifest.cutoff_block < ev.entry_block < ev.horizon_end_block,
        commit_before_horizon=ev.committed_at_block < ev.horizon_end_block,
    )


def check_envelopes(manifest, providers):
    results = []
    for f in manifest.files:
        env = load_cas(f.path)
        resp = providers[1].call_at(env.method, env.params, env.block_number)
        results.append(hash_jcs(resp) == hash_jcs(env.response))
    return Checks(all_match=all(results), details=results)
```

---

# Part D — 实验协议

## D.1 实验矩阵

| 实验 | 研究问题 | 自变量 | 控制变量 | 因变量 | 基线 | 预期观察 | 替代解释 |
|---|---|---|---|---|---|---|---|
| **E1 可验证性** | 锚定是否提升第三方验证成功率？ | 配置 A / B / C | 同数据、同模型、同窗口 | `V_commit`, `V_partial`, `V_complete`, 失败分布 | A 的 `V_posthoc` | C 的 `V_complete ≥ 0.9`；A 的 `V_commit = 0` 但 `V_posthoc` 高 | 失败可能来自 RPC 不稳定而非设计 → 故障注入 + 双 provider |
| **E2 泄漏特征** | PIT 强制是否缩小 IS/OOS 差距？ | 配置 A / B / C（A' 可选） | 资产、日期、模型、prompt、horizon | 方向命中率、平均 forward return、`Δ_IS-OOS` | always-long、随机 | B/C 的 Δ 小于 A | 市场 regime 变化 → 分资产/分季度报告；L 作因果对照 |
| **E3 代价** | 纪律的成本结构是什么？ | 配置 B / C | 同上 | gas、承诺延迟、表达力损失、质量差 | B（无锚定） | C 的质量差 ≈ 0，成本 = gas + 延迟 | 若质量差显著，检查是否 C 复用了不同产物 |
| **E4 泄漏注入** | 验证器能否检测时序违规？ | 注入窗口 Δ ∈ {0, 3600, 21600, 7200×3} 块 | 同模型、同 prompt | 检出率、失败类别、L 的 IS/OOS | B | 违规检出率 100%；L 的 IS 高于 B | 检出可能只因为 manifest 自报 → 检查 L 的 envelope 实际块高 |

## D.2 指标定义

### E1 Verifiability

```
V_commit   = |{s : commit_block(s) < horizon_end_block(s)}| / |S|
V_partial  = |{s : L0(s) ∧ L1(s)}| / |{s : committed(s)}|
V_complete = |{s : L0(s) ∧ L1(s) ∧ L2(s) ∧ L3(s)}| / |{s : committed(s)}|
```

报告时同时给出：
- 每级漏斗图（committed → manifest_ok → data_match → timing_ok → replay_ok → signal_match）；
- 失败类别计数与占比；
- 按资产、按时间段的分层。

### E2 Leakage

```
perf_c = (directional_hit_rate, mean_forward_return)
Δ_c = perf_IS(c) − perf_OOS(c)
```

- 方向命中率为主指标；平均 forward return 为辅；
- 用按日 block bootstrap 给 95% CI；
- **同时报告 N 与有效样本**（同日跨资产信号相关，有效 N 远小于名义 N）；
- 不把 Δ 当作泄漏的因果证明；因果证据来自 E4。

### E3 Cost

| 类别 | 指标 | 主/辅 |
|---|---|---|
| 信号质量 | 方向命中率、精确率、F1 | 主 |
| 风险调整 | 每信号平均收益、Sharpe-like（按信号序列） | 辅 |
| 预测质量 | 平均 forward return | 辅 |
| 验证 | `V_commit`、`V_partial`、`V_complete` | 主 |
| 区块链 | 每信号 gas、总 gas | 主 |
| 系统 | 数据 cutoff → 承诺块的块数与墙钟延迟 | 主 |
| 可复现 | 重放成功率（L2） | 主 |
| 表达力 | A 信号中可写成 `SignalPlan` 的比例；失败原因 | 额外（时间不足则跳过） |

**不做盈利主张。** 所有收益数字标注为 paper trading、毛收益、未计手续费与滑点；手续费敏感性（5/10/20 bps）列为额外设计。

## D.3 基线策略（防泄漏）

| 基线 | 规则 | 防泄漏 |
|---|---|---|
| Always-long | 每日 BUY | 无参数 |
| Random | 按资产/日期固定 seed 随机方向 | 固定 seed |
| MA momentum | `spot_price` 的 3600 块 MA 与 7200 块 MA 交叉 | 只用 entry 之前的数据；MA 窗口末端 ≤ cutoff |
| Net-flow momentum | `net_flow_usd` 的 z-score > 1 → BUY，< −1 → SELL | 同上 |
| Liquidity-change momentum | `liquidity_change` 的正负 | 同上 |
| Rule-based | 两条件组合，参数在 IS 上选，OOS 不再调 | 明确记录选择过程与 trial 数 |

所有基线走同一个 `execute()` 路径（或等价的确定性函数），保证与 agent 可比。

## D.4 统计方法

| 项 | 设定 |
|---|---|
| 资产数 | 2（ETH、WBTC） |
| 信号频率 | 回放：每资产每周 2 次；实盘：每日 1 次 |
| 回放窗口 | **IS（模型训练期内）**：2023-10-01 ~ 2023-12-31；**OOS（cutoff 之后）**：2025-10-01 ~ 2025-12-31 |
| IS / OOS | 按主模型 cutoff 切分；两窗口都取 Q4，减少季节性混淆。若 cutoff **早于** 2024-01，IS 前移到 cutoff 前 3 个月；若 **晚于** 2024-01（如 Qwen2.5 系列），2023 Q4 已在训练期内，IS 保持不动 |
| 实盘窗口 | 2026-11-16 ~ 2026-11-29（2 周，目标 ≥ 24 个信号） |
| Horizon | 7200 块（约 24h） |
| 名义样本量 | 每窗口约 52/配置（2 资产 × 2 次/周 × 13 周）；合计约 104/配置；实盘约 28 |
| 有效样本 | 按日聚合后约 26 个独立日/窗口；跨资产相关需用 block bootstrap |
| 置信区间 | 按日 block bootstrap，10,000 次 |
| 显著性 | 报告 p 值但标注 exploratory；主结论用效应量 + CI |
| 多重检验 | 资产间用 BH-FDR；策略搜索用 DSR |
| 试验计数 | B/C 的 N 来自链上 `trialIndex`；A 的 N 来自运行日志（自报，明确标注） |
| 功效 | N=104（有效日 ~26）；命中率 52% 时名义 95% CI 约 ±9.6%，按有效日算约 ±19%。只能检测极大效应；报告明确写出，不做显著性主张 |

**为什么 IS 用 2023 Q4：** 这是为了让 IS 真正落在模型的训练数据里。以 Qwen2.5-7B-Instruct（官方口径 cutoff = 2024 年）为例，2023 Q4 是"模型可能记住"的窗口，2025 Q4 是"模型没记忆"的窗口；IS/OOS 差才有泄漏含义。两窗口都取 Q4，消除季节性；但相隔两年，regime 差异仍是已知混淆，用 L 正对照分离泄漏效应。

**cutoff 与窗口的联动规则（A0 确认 cutoff 后执行）：**

| 主模型 cutoff | IS 窗口 | 说明 |
|---|---|---|
| ≤ 2024-01 | 2023 Q4 | 训练期内的最后一个完整 Q4 |
| 2024-01 ~ 2025-09（Qwen2.5 系列，官方口径「2024 年」） | 2023 Q4 不变 | 已在训练期内；保持两窗口同为 Q4，季节性控制优先 |
| ≥ 2025-12 | 2024 Q4 | 否则 2025 Q4 也落进训练期，OOS 失效——此时需换模型 |

主模型为 Qwen2.5-7B-Instruct，官方 cutoff 口径是「2024 年」（**粒度到年，不是到月**），因此报告只能声明"2023 Q4 在训练期内、2025 Q4 在其后"，不能给出更细的边界。A0 的日期敏感探测只作定性参考：模型对自身 cutoff 的自述不可靠（实测它自称 2023 年 10 月，还编造了不存在的升级名），**不进入论证链**。**OOS 固定 2025 Q4，不随 cutoff 移动。**

**Trial deflation：**

```
DSR = Φ( (SR − SR0) * sqrt(N−1) / sqrt(1 − γ3*SR + (γ4−1)/4*SR^2) )
```

- `N` 为 `trialIndex`（链上）或运行日志计数；
- 报告 `DSR(N_chain)` 与 `DSR(N_selfreported)` 的差异；
- 引用 *Who Counts the Trials?* 说明更强的 ZK 版本已存在，本项目只做可信计数，不重复其贡献。

---

# Part E — 实施计划

## E.1 技术栈评估

| 技术 | 为什么需要 | 用在哪 | 必要性 | 更简单的替代 |
|---|---|---|---|---|
| Python 3.11 | 全栈主语言；与 SuperPOD `retool` 环境一致，避免为 3.12 重装 vLLM 依赖链 | 所有模块 | **必需** | 3.12（需重装 torch/vllm） |
| `web3.py` | 合约调用与事件 | data / verifier | **必需** | 原生 JSON-RPC（更多样板） |
| Pydantic v2 | schema 校验与 JSON Schema 导出 | 全栈 | **必需** | dataclasses + jsonschema |
| `rfc8785` | JCS 规范化 | manifest / verifier | **必需** | 自写规范化（跨语言风险高） |
| `polars` | 指标计算 | agent/metrics | 推荐 | pandas / numpy |
| vLLM + 7B 开源权重（SuperPOD） | 计划生成；cutoff 与版本可固定 | planner | **必需** | 云 API（cutoff 不透明、版本漂移，仅作抽查） |
| Solidity 0.8.26 + Foundry | 合约与测试 | contracts | **必需** | Hardhat（测试慢） |
| Alchemy 免费档 | archive RPC | data | **必需** | publicnode + 重试（限流更严） |
| 第二家 RPC | 独立重取 | verifier | **必需** | 无（单 provider 无法交叉校验） |
| IPFS（Pinata） | manifest 公开托管 | data | 可选 | 公开 git tag + HTTPS |
| Dune API | 交叉参考 | eval | 可选 | 不用 |
| LangGraph | 多步编排 | agent | **不必要** | 显式 Python 状态机 |
| Streamlit | 演示 dashboard | demo | 推荐 | 静态 HTML + ethers.js |
| scikit-learn | 统计工具 | eval | 可选 | scipy / statsmodels |
| Docker + `uv` | 环境锁定 | 全栈 | 推荐 | `uv` + lockfile |

**原则：** 每一层只选一个必需依赖；可选依赖必须能在一行内替换掉。

### E.1.1 模型选型：7B 级（已定方向，Week 1 确认型号）

模型选型不是"哪个最强"，而是"哪个能让 IS/OOS 与泄漏论证站得住"。四个硬约束：

| 约束 | 为什么重要 | 可接受的选项 |
|---|---|---|
| **训练截止时间已知** | 决定 IS 是否真的"模型见过"、OOS 是否真的"没见过"；也是 parametric look-ahead 论证的前提 | 开源权重模型有公开 cutoff；闭源 API 只能探测/假设 |
| **结构化输出可靠** | `SignalPlan` 必须能通过 schema 校验；失败率直接变成 trial 数与成本 | 支持 JSON Schema / function calling 的模型 |
| **版本可固定** | 3 周周期内 provider 也可能静默升级模型；版本漂移会让复现失败 | 固定 model string；开源权重可自托管 |
| **成本可控** | 回放 104 信号 × 3 个需调 LLM 的配置（A/B/L；C 复用 B 的产物）× 每信号 3–5 次 ≈ 950–1,600 次 | 见下表的粗算 |

**三类候选：**

| 类型 | 代表 | 优点 | 缺点 | 本项目取舍 |
|---|---|---|---|---|
| 前沿闭源 API | Claude Sonnet/Opus、GPT-5.x、Gemini 2.5/3 | 计划质量高、结构化输出稳 | cutoff 不透明、版本漂移、贵 | 仅作 30–50 次抽查，预算 ≤ $50 |
| 开源权重 API | Qwen3-32B/72B、Llama 3.3-70B、DeepSeek-V3 | cutoff 较明确、可固定版本、便宜 | 需付费、结构化输出需重试 | 升级后备方案（7B 不达标时） |
| 本地 GPU（SuperPOD） | Qwen2.5-7B、Llama 3.1-8B | 完全可控、可离线、可复现、边际成本 0 | 需申请 GPU 配额 | **已选为主路径** |

**粗算（回放 104 信号 × 3 配置 × 4 次调用 ≈ 1,250 次；C 复用 B，不额外调用）：**

- 自托管 7B（SuperPOD 单卡 H800）：约 420–1,200 GPU·min，账户预算内；
- 开源权重 API（32B 级）：约 $20–$60；
- 前沿闭源 API：约 $150–$500，超出预算。

**已定取舍（见 §0.1 D8）：** 主路径是 SuperPOD 上的 7B 自托管——这是唯一同时满足"cutoff 可查、版本可固定、成本近零"三个约束的选项。闭源 API 只用于小样本抽查，并把"cutoff 未知"写进威胁模型，用 2025 Q4 的 OOS 窗口降低记忆风险。

#### 结论：7B 足够，不建议训练

**任务画像**：LLM 只需要读一张 20–50 个数值的指标表（约 1–2k tokens），在固定 DSL 里选择 feature / transform / 阈值，输出约 300–600 tokens 的 `SignalPlan`。这是**受约束的结构化选择**，不是开放式研究；数值计算全部由确定性执行器完成。

**推荐配置：**

| 角色 | 模型 | 理由 |
|---|---|---|
| 主模型 | **Qwen2.5-7B-Instruct** | 开放权重、无需授权、单卡 H800 可服务；A0 实测 guided JSON 通过率 20/20；官方 cutoff 口径「2024 年」 |
| ~~主模型（原定）~~ | ~~Llama 3.1-8B-Instruct~~ | 模型卡 cutoff = 2023-12 论证最硬，但权重为 HF gated repo，授权无法获得（HTTP 401），**已排除** |
| 跨模型校验 | **不做**（已定） | 3B 抽查要额外作业与 50–100 GPU·min，而本方案本来就不做显著性主张；报告在 limitation 明写"单模型，未做跨模型复现" |

**关键：不要微调。** 微调会（a）改变训练截止时间，污染 IS/OOS 论证；（b）让复现依赖训练脚本与数据；（c）引入新的泄漏面。用 off-the-shelf instruct 模型 + **guided JSON decoding**（vLLM 的 `guided_json` / xgrammar）即可把 schema 通过率推到接近 100%。

**SuperPod 部署要点**（按 `superpod` skill）：

- 1× H800 80GB 足够：7B bf16 权重约 14GB，剩余显存放 KV cache；
- **两个环境，不要混装**：`retool`（已有 vLLM 0.10.0 / torch 2.7.1 / transformers 4.53.2）只用来跑模型服务；新建 `m5017` 环境跑 agent / 数据 / 验证器（web3, pydantic, rfc8785, polars）。往 `retool` 里装 web3 等包会破坏 verl 的版本约束；
- `sbatch` 必须带 `--account=mscbdtspod2026`、`--partition=normal`；
- **不要在实盘 2 周里 24/7 占卡**：14×1440 = 20,160 GPU-min，超过账户累计预算（约 19,200）。改为每天一个 ~30 分钟的批处理作业（14×30 = 420 GPU-min），或把每日 2 次调用合并成一个 batch；
- 回放约 1,250 次调用（104 信号 × 3 配置 × 4 次）用一个 1–2 小时的短作业批量跑完（含模型加载）；
- 小模型单卡即可，**不要开 TP/SP**（skill §9 坑 10）。

**升级判据**：若 guided decoding 下 schema 通过率仍 <95%，或 >70% 的信号是 HOLD（信号退化），再在同一张 H800 上换 14B/32B 4-bit；不要直接上 70B。

### E.1.2 成本预算（3 周全周期）

| 项 | 估算 | 上限 | 备注 |
|---|---|---|---|
| SuperPOD GPU | 约 1,000–1,500 GPU·min（开发试跑 + 回放 1–2h + 实盘每日 30min × 14） | 账户累计 19,200 | 不 24/7 常驻即安全；每次提交前用 `sacct` 算余量 |
| Ethereum archive RPC | $0（30M CU/月，实际约 2–3M） | 若需付费档 $49/月 | B1 第一天实测 |
| Sepolia gas | $0 | — | 水龙头领测试币；每信号约 80–120k gas，两周 28 笔可忽略 |
| 模型权重 | $0 | — | 开源权重；HF 镜像下载 |
| 数据集托管 | $0 | — | git tag + GitHub raw；IPFS 仅额外设计 |
| 闭源 API 抽查 | ≤ $50 | $50 | 30–50 次调用，仅作稳健性 |
| **合计现金支出** | **$0（必要时 $49）** | **≤ $100** | 主要成本是人力，不是钱 |

## E.2 仓库结构

```
.
├── contracts/                 # Foundry
│   ├── src/SignalLedger.sol
│   ├── test/SignalLedger.t.sol
│   └── script/Deploy.s.sol
├── schemas/                   # Pydantic + JSON Schema + conformance vectors
│   ├── envelope.py
│   ├── manifest.py
│   ├── plan.py
│   ├── signal.py
│   └── vectors/
├── data/
│   ├── fetcher.py             # block-pinned RPC
│   ├── cas.py
│   ├── manifest.py
│   ├── pit.py
│   ├── crosscheck.py
│   └── publish.py
├── agent/
│   ├── tools/                 # PIT-guarded tools
│   ├── metrics/               # metric definitions
│   ├── planner/               # LLM -> SignalPlan
│   ├── executor/              # pure execute(plan, metrics)
│   ├── profiles/              # A, B, C, L（A' 可选）
│   ├── baselines/
│   └── orchestrator.py
├── verifier/
│   ├── indexer.py
│   ├── levels.py              # L0-L3
│   ├── cli.py
│   └── report.py
├── eval/
│   ├── metrics.py             # hit rate, DSR, bootstrap
│   ├── cost.py
│   └── experiments/           # E1-E4 runners
├── datasets/                  # manifests + small fixtures（不入库大文件）
├── docs/
│   ├── trust_model.md
│   ├── data_dictionary.md
│   ├── experiment_config.md
│   └── reproduction.md
├── scripts/
├── tests/
├── pyproject.toml
├── Makefile
└── README.md
```

## E.3 三块并行任务

**分工总览**（详细任务表见下文各 Track）

| 成员 | 线 | 本线任务 | 工作块 | 对外接口 | 关键交付 |
|---|---|---|---|---|---|
| 叶川（Member 1） | Track A | A0–A6（A8 可选） | 15 + I1 2.5 + R5 0.5 = 18 | `DataEnvelope`、`SignalPlan`、`execute()` | 产出 `SignalPlan` 的 agent + 可 bit-exact 重放的执行器 |
| 张歆洁（Member 2） | Track B | B1–B10 | 15 + I3 1.5 + R2/R3 1.5 = 18 | `DatasetManifest`、`datasetRoot` | 第三方仅凭 URI 即可取回并校验的数据集 |
| 张沛（Member 3） | Track C | C1–C8（C10 额外） | 12.5 + I2/I4/I5 2.5 + R1/R4 2.5 = 17.5 | `SignalLedger` ABI、验证报告 | 四级验证器 + 独立复现 harness |

三条线只通过两个已冻结的 schema 耦合：A ↔ B 靠 `DataEnvelope`，C ↔ A/B 靠 fixture 与预置事件。**C7 的独立复现必须由没参与信号生产的人跑**——信号由叶川产出，张沛是天然的第三方，这也是把验证独立成一条线的原因。

### Gate 0 — 串行（三人，2–3 天）

| ID | 任务 | 产出 | 验收 |
|---|---|---|---|
| G1 | 建 repo 骨架、CI、`Makefile` | 目录 + `pyproject.toml` + `foundry.toml` | `make test` 干净环境通过 |
| G2 | 冻结四个 schema + 合约 ABI | `schemas/*` + `ISignalLedger.sol` | 三人 review；每组 3 正例/3 反例 |
| G3 | 冻结实验配置：资产、窗口、horizon、IS/OOS | `docs/experiment_config.md` | 数值写死；变更需记录 |
| G4 | 冻结 `execute()` 签名与版本策略 | `agent/executor/__init__.py` | 签名与 `codeHash` 规则确定 |
| G5 | JCS conformance vectors | `schemas/vectors/*.json` | 重排 key、嵌套、Unicode、大整数全部通过 |
| G6 | 信任模型一页纸 | `docs/trust_model.md` | 每级验证"证明/不证明"写清 |

**Gate 0 之后三线解耦。**

### Track A — Agent 与确定性管线（Member 1 · 叶川）

| ID | 任务 | 产出 | 验收 | 依赖 | 工作块 |
|---|---|---|---|---|---|
| A0 | 模型服务：vLLM 起 7B、guided JSON、cutoff 探测、批量推理脚本 | `agent/llm/` | 20 次调用 schema 通过率 ≥ 95%；记录模型卡 cutoff 与 `model_id` | G2 | 1.5 |
| A1 | PIT 工具层：所有 RPC 入口 + cutoff guard + `tool_calls.jsonl` | `agent/tools/` | 越界查询 100% 拒绝并记录；正常查询返回 `DataEnvelope` | G2 | 3 |
| A2 | 指标集：6 个基础指标 + 派生量，含经济理由与窗口定义 | `agent/metrics/` | 每个指标有单测 + 一个已知块的手算对照 | A1 | 2.5 |
| A3 | `MetricsTable` 确定性构建器 | `agent/metrics/table.py` | 列名/顺序/类型固定；序列化 hash 稳定 | A2 | 1 |
| A4 | LLM Planner：vLLM guided JSON + **模板化计划**（6–8 个模板，LLM 选模板与阈值）+ schema 校验 + 重试 | `agent/planner/` | 100 次调用 schema 通过率 ≥ 95%；记录 model id/version | A0, G2 | 2.5 |
| A5 | 确定性执行器 `execute(plan, metrics, version)` | `agent/executor/` | 纯函数；跨机器同输出；属性测试覆盖窗口边界/除零/NaN | G4, A3 | 3 |
| A6 | 配置矩阵 A / B / C / L（A' 为额外设计） | `agent/profiles/` | C 复用 B 的产物；L 显式允许越界并记录 | A4, A5 | 1.5 |
| A8 | （额外）表达力测量：A 的信号映射回 `SignalPlan` 的失败率 | `agent/expressiveness.py` | 20 条信号手工标注为可表达/不可表达；时间不足可跳过 | A6 | 1 |

**A 线合计 15 工作块**（A7 基线移交 B10，A9 编排器并入 I1，A8 为额外）。

**A 线关键约束：** A 与 B/C 共享同一 `MetricsTable`、同一模型、同一 prompt 骨架；只改"PIT 开关"、输出契约（A 为自由文本）与锚定开关。C 不重新调用 LLM，直接复用 B 的产物。

### Track B — 数据与 PIT Provenance（Member 2 · 张歆洁）

| ID | 任务 | 产出 | 验收 | 依赖 | 工作块 |
|---|---|---|---|---|---|
| B1 | 块锚定抓取器 + 吞吐测试（500 块分页、重试、限速） | `data/fetcher.py` | 90 天窗口吞吐测试通过；正式回填覆盖 6 个月；记录 CU 消耗 | G2 | 2.5 |
| B2 | 内容寻址存储（CAS） | `data/cas.py` | 相同内容只存一份；读取校验 | B1 | 1 |
| B3 | Manifest 构建器：排序、JCS、root、版本 | `data/manifest.py` | 与 G5 向量一致；重排 envelope 顺序 root 不变 | B2 | 2 |
| B4 | PIT 校验器：块存在/规范链/finality/时间序 | `data/pit.py` | 拒绝未来块、孤块、未 finalize 块 | B3 | 2 |
| B5 | 双 provider 交叉校验（抽样 50 条，不做全量双跑） | `data/crosscheck.py` | 差异率与差异原因记录；不把 provider 差异判为篡改 | B1 | 1 |
| B6 | 数据质量：decimals、proxy、mint/burn、logs vs traces | `data/quality.py` | 每个指标有检查项与断言 | B1 | 1.5 |
| B7 | 数据集发布：IPFS / git tag + 公开 URI | `data/publish.py` | 第三方仅凭 URI 可完整取回并校验 | B3 | 1 |
| B8 | Data dictionary（由 schema 与 `metrics/1.0` 生成，手写部分很少） | `docs/data_dictionary.md` | 报告附录直接复用 | B6 | 0.5 |
| B9 | 回放数据集构建：IS/OOS 窗口 + 固定查询集 | `datasets/` | 每个窗口可重建；manifest 版本化 | B3, B4 | 2 |
| B10 | 基线策略（防泄漏）：always-long / random / MA 交叉 | `agent/baselines/` | 与执行器同路径；窗口末端 ≤ cutoff | A5（接口） | 1.5 |

**B 线合计 15 工作块。** B10 从 A 线移交过来：基线与指标表同源，放在 B 线可让 A 线（关键路径）少 1.5 块。

**B 线首要风险：** Alchemy 免费档 `eth_getLogs` 500 块/次 + 30M CU/月。B1 必须先做吞吐测试，再定窗口与池子数。缓解：缓存复用、7 天窗口、第二家 RPC 回填。

### Track C — 合约、验证器与评估（Member 3 · 张沛）

| ID | 任务 | 产出 | 验收 | 依赖 | 工作块 |
|---|---|---|---|---|---|
| C1 | `SignalLedger.sol`：commitSignal / commitTrial / settle / trialIndex | `contracts/src/` | 单测覆盖权限、重复 ID、越界 horizon、trial 自增 | G2 | 2 |
| C2 | Foundry 不变量测试（fuzz 只做关键几条） | `contracts/test/` | trial 单调、signalId 唯一、commit 不可覆盖、settle 至多一次 | C1 | 1 |
| C3 | Sepolia 部署 + 源码验证 + 地址记录 | `script/Deploy.s.sol` | Etherscan 可见源码；deploy block 记录 | C1 | 1 |
| C4 | 事件索引器：按信号/agent/时间增量扫描 | `verifier/indexer.py` | 从 deploy block 起可重建全部事件 | C3 | 1 |
| C5 | 验证器 L0–L3 + 失败分类 + JSON 报告（L0/L1 先做，L2/L3 依赖 A5） | `verifier/` | 正常样本全绿；故障样本精确归因 | C4, A5, B3 | 3 |
| C6 | 故障注入测试集 | `tests/fixtures/faults/` | 篡改 envelope、未来块、错 plan、错 signal、缺 manifest 全部被正确识别 | C5 | 1 |
| C7 | 独立复现 harness：干净机器 + 不同 RPC + 一键脚本 | `verifier/reproduce.sh` + `docs/reproduction.md` | **由未参与信号生产的成员**跑通并签字 | C5 | 2 |
| C8 | 评估框架 + 成本测量：命中率、bootstrap CI、DSR、gas/延迟（PBO 为额外） | `eval/metrics.py`、`eval/cost.py` | 与公式逐项核对；N 来自链上 trialIndex | C1 | 1.5 |
| C10 | Dashboard（额外） | `verifier/web/` | 五页：Signal、Ledger、Verification、Results、Timing | C4 | 2 |

**C 线合计 12.5 工作块**（不含 C10）。

**C 线关键约束：** 验证器必须 import A 的 `execute`，不得重写。跨语言重写会引入 JCS 与数值格式分歧。

### 集成与实验（三人共同）

| ID | 任务 | 产出 | 验收 | 工作块 |
|---|---|---|---|---|
| I1 | 端到端联调 + 编排器：B 配置从抓取到承诺（含 run 目录与产物管理） | 完整 run 日志 + 链上交易 | 验证器对全部信号输出 true；一条命令重跑整个 run | 2.5 |
| I2 | 历史回放实验：A / B / C（A' 为额外设计） | `eval/results/replay/*.json` | 每配置 ≥ 100 信号；IS/OOS 严格分开、不合并 | 1 |
| I3 | 短前瞻实验：每日 1 次，真实承诺 | 链上记录 | ≥ 24 信号；commit block 早于 horizon end | 1.5 |
| I4 | 泄漏注入实验 E4 | `eval/results/leakage/*.json` | 检出率 100%；L 的 IS 高于 B | 0.5 |
| I5 | 第三方复现 | `docs/reproduction_report.md` | 干净环境、不同 RPC、成功率与失败分布 | 1 |
| I6 | （额外）敏感性与稳健性：换 horizon / 资产 / 复杂度预算 | 附录表格 | 结论不因单参数反转，或明确说明 | 1 |

### 报告

**语言：英文。** 写作从 11-20 起与实验并行（R1 先写，R2/R3 11-24 接上），避免最后两天突击。

| ID | 任务 | 验收 | 工作块 |
|---|---|---|---|
| R1 | Intro + RQ + 贡献 | 与 B.4 一致 | 1 |
| R2 | Related work（含文献状态标注） | 不把 preprint 说成已发表 | 1 |
| R3 | 信任模型 + 系统设计（与 R1 合并成"方法"一章） | 与 `trust_model.md` 一致 | 0.5 |
| R4 | 实验协议 + 结果 E1–E4 | 图表可由 `eval/` 复现 | 1.5 |
| R5 | 局限、伦理、结论 | 明确"证明了什么/没证明什么" | 0.5 |

**工作量对账（按人，每天 2 小时，不含额外设计）：**

| 成员 | 本线任务 | 集成/实验 | 报告 | 合计 | 可用 | 余量 |
|---|---|---|---|---|---|---|
| 叶川 | A 线 15 | I1 2.5 | R5 0.5 | **18** | 19 块 | 1 块 |
| 张歆洁 | B 线 15 | I3 1.5 | R2/R3 1.5 | **18** | 19 块 | 1 块 |
| 张沛 | C 线 12.5 | I2 1 + I4 0.5 + I5 1 | R1 1 + R4 1.5 | **17.5** | 19 块 | 1.5 块 |
| 合计 | 42.5 | 6.5 | 4.5 | **53.5** | 57 块 | 3.5 块 |

**这些估算是怎么来的：** 每块按 **2 小时 × AI 辅助**计，约为传统 8 小时估法的 1/3–1/4。这个折算对写代码、写文档、改 schema 成立，但对下面这些不成立：

| 压得动（AI 辅助有效） | 压不动（墙钟时间） |
|---|---|
| 写 PIT 工具层、执行器、验证器 | 6 个月回填的 RPC 限速与重试 |
| 写合约与 Foundry 测试 | Sepolia 交易确认、水龙头领币 |
| 写报告、数据字典、图表 | 模型权重下载、vLLM 冷启动 |
| 调试单模块 | 跨机器复现（干净环境装依赖） |

**因此有两条硬规则：**

1. 所有"压不动"的任务必须在**第一天就挂到后台**跑（回填、模型下载、部署），人只做验收，不守着；
2. 任何任务实际耗时超过估算 **1.5 倍**，当天就按 §E.6 裁剪，不要指望"加班补回来"——每天只有 2 小时，补不了。

**这张表说明三件事：**

1. 三人都在 90% 左右负荷，总余量 3.5 块（约 6%）。可控，但不宽裕。
2. 关键路径是 `A1 → A2 → A3 → A4 → A5 → A6 → I1`，叶川只有 1 块余量——A 线一旦卡住，实验与报告都会被挤压。
3. 张歆洁/张沛在 11-20 之后的余量应主动接手 A 线的验收测试与文档，而不是等满。

**两个检查点：**

- **11-18（第 10 天）**：A1 的 PIT 工具层必须能拒绝越界查询并留痕；B3 的 manifest 必须能被第三方重建；C5a 必须能验 L0/L1。任一不达标 → 当天启动 §E.6 裁剪第 2、3 项。
- **11-24（功能冻结）**：A5 执行器与 A6 配置矩阵必须完成，此后不再加功能，只修 bug 与写报告；新增需求一律记为 "future work"。

## E.4 里程碑与并行甘特

```mermaid
gantt
    title 3 周执行计划（2026-11-09 ~ 2026-11-29）
    dateFormat  YYYY-MM-DD
    axisFormat  %m-%d
    section Gate 0
    G0 接口与配置冻结            :g0, 2026-11-09, 2d

    section Track A 叶川（15 工作块）
    A0 vLLM 服务                 :a0, 2026-11-11, 2d
    A1 PIT 工具层                :a1, 2026-11-13, 3d
    A2 指标集                    :a2, 2026-11-14, 3d
    A3 MetricsTable              :a3, 2026-11-17, 1d
    A4 Planner（模板化）         :a4, 2026-11-18, 3d
    A5 执行器                    :a5, 2026-11-20, 3d
    A6 配置矩阵                  :a6, 2026-11-23, 2d
    I1 编排 + 端到端联调         :i1, 2026-11-24, 3d
    R5 结论/局限                 :r5, 2026-11-27, 1d

    section Track B 张歆洁（15 工作块）
    B1 抓取器 + 吞吐测试         :b1, 2026-11-11, 3d
    B2 CAS                       :b2, 2026-11-13, 1d
    B3 Manifest                  :b3, 2026-11-14, 2d
    B4 PIT 校验                  :b4, 2026-11-16, 2d
    B5 双 provider 抽样校验      :b5, 2026-11-18, 1d
    B6 数据质量                  :b6, 2026-11-19, 2d
    B7/B8 发布 + 数据字典        :b7, 2026-11-20, 1d
    B9 回放数据集                :b9, 2026-11-21, 2d
    B10 基线策略                 :b10, 2026-11-22, 2d
    I3 实盘运维（2 周）          :b11, 2026-11-16, 13d
    R2/R3 相关工作 + 方法        :b12, 2026-11-24, 2d

    section Track C 张沛（12.5 工作块）
    C1 合约                      :c1, 2026-11-11, 2d
    C2 不变量测试                :c2, 2026-11-13, 1d
    C3 Sepolia 部署              :c3, 2026-11-13, 1d
    C4 事件索引器                :c4, 2026-11-14, 1d
    C5a 验证器 L0/L1             :c5a, 2026-11-15, 2d
    C6 故障注入                  :c6, 2026-11-17, 1d
    C8 评估框架 + 成本           :c8, 2026-11-18, 2d
    R1 引言                      :c10, 2026-11-20, 1d
    C5b 验证器 L2/L3             :c11, 2026-11-24, 2d
    C7 独立复现                  :c12, 2026-11-25, 2d
    I2 回放实验                  :c13, 2026-11-26, 1d
    I4 泄漏注入                  :c14, 2026-11-27, 1d
    I5 第三方复现报告            :c15, 2026-11-27, 1d
    R4 实验结果                  :c16, 2026-11-28, 2d
```

**为什么这张图和任务表对得上：** 每个工作日 ≈ 1 个工作块（2 小时），串行推进。叶川的 A 线 15 块从 11-11 排到 11-23，之后做 I1；张歆洁、张沛的线在 11-20 前后收尾，转入集成与写作。上一版甘特把 15 块压进 9 天，是不可执行的。

**关键路径：** `G0 → A0 → A1 → A2/A3 → A4 → A5 → A6 → I1 → C5b → C7 → I5 → R4`。A 线任何一天延期，直接吃掉末端实验时间——这就是 11-18 检查点存在的理由。

**允许的重叠：** A4（Planner）只需要 `SignalPlan` schema 与 `model_id`，可在 A2/A3 之前用 mock `MetricsTable` 开发；A5 只需 G4 冻结的签名。所以 A2/A3 与 A4/A5 可以交错，这是 A 线唯一的加速空间。**不允许**的是跳过 A1 的 PIT guard——它是整个论证的地基。

**硬约束：** 实盘必须在 **2026-11-16** 开始，否则 2 周窗口装不下 11-29 的截止。11-16 ~ 11-23 用**固定规则计划**（手写 `SignalPlan` JSON，不走 LLM）跑通抓取 → manifest → commit → verify 全链路；11-24 起 A6 就绪后切换为 LLM 生成计划。两者走**同一套**承诺与验证代码，区别只在计划从哪来——所以 rule-plan 这一段本身也是对管线的每日回归测试。报告中明确区分 rule-plan live（约 16 信号）与 LLM-plan live（约 12 信号），并说明前者不构成"LLM agent 的实盘证据"。

**额外设计的触发条件：** 若 **11-26** 时核心实验（I2 + I4）已完成、报告初稿已成形，再用剩余时间考虑 A'、Dashboard、IPFS/EAS；否则直接跳过，报告中写 "not attempted"。

**报告与实验并行：** R1（引言）11-20 由张沛开始，R2/R3（相关工作、方法）11-24 由张歆洁开始，都不等实验结果；R4/R5 在 11-27 动笔、11-29 定稿。**不要留到最后两天写报告**——按这张排期，最后两天只剩写作与修图。

**并行说明：**

- A ↔ B 通过 `DataEnvelope` 解耦；B 未就绪时 A 用 mock envelope。
- C ↔ A/B 通过 fixture 解耦：C5a（L0/L1）11-15 就能开工，不依赖 A5；C5b（L2/L3）11-24 接入真执行器。
- C8 只依赖信号 JSON 格式，可与 A 并行；C1 的 `trialIndex` 也可先于 A 完成。
- B10 基线只依赖 `execute()` 签名（G4），不依赖 A5 实现——B 可用 stub 先写。
- 唯一串联点：Gate 0 与 I1。

## E.5 MVRS 与可选扩展

**MVRS（21 天内、每天 2 小时下必须完成）：**

- 2 个资产（ETH、WBTC）；
- 6 个基础指标；
- 配置 A / B / C + L（正对照）；
- 双窗口回放：IS 2023 Q4 + OOS 2025 Q4（各约 52 信号/配置）+ 2 周实盘（约 28 信号，其中 LLM 计划约 12 个、规则计划约 16 个）；
- 原子 commit 合约 + Sepolia 部署；
- 验证器 L0–L3；
- E1 + E3 + E4；
- CLI 验证报告 + 一页静态总览。

**额外设计（有余量才做，按优先级）：**

1. A' 校准（1 资产 × 4 周，约 16 信号；用于分解 A vs B 的混淆）；
2. 回放窗口 3 → 6 个月/窗口；
3. 第三个资产 LINK；
4. 自由组合 DSL（模板化之外）；
5. Dashboard（Streamlit）；
6. IPFS 发布；
7. EAS schema 互操作；
8. PBO / CSCV；
9. 手续费敏感性；
10. 三段式状态机。

## E.6 21 天内时间不足时的裁剪顺序

**触发条件：** 11-18 检查点未过（A1 / B3 / C5a 任一不达标），或任一任务耗时超过估算 1.5 倍。当天启动，不等到最后一周。

1. **额外设计全部跳过**（A'、A8、Dashboard、IPFS/EAS、PBO、手续费敏感性、三段式状态机、公共验证页、I6）；
2. 回放窗口 3 个月 → 2 个月/窗口；
3. 指标 6 → 4（保留 `spot_price`、`net_flow_usd`、`liquidity_depth`、`price_momentum`）；
4. 泄漏注入梯度 4 档 → 2 档（0 与 7200 块）；
5. 基线从 3 个 → 1 个（只留 always-long），随机与 MA 交叉记为 future work；
6. 实盘改为 1 资产每日 1 次（14 信号），把另一资产的时间让给 C7 独立复现。

**不能砍：** Gate 0、A5 执行器、C5 验证器、C7 独立复现、I2/I3/I4（含 2 周实盘）。这五项构成核心论证。

---

# Part F — 演示设计

## F.1 十分钟演示脚本

1. **选资产与日期**：选择 ETH、2026-11-05。
2. **显示 cutoff**：屏幕给出去块高与块 hash。
3. **抓取数据**：展示 `DataEnvelope` 与 manifest 预览（文件数、root）。
4. **运行 agent**：展示 `SignalPlan`（feature/transform/rule）与被拒绝的越界查询（0 条）。
5. **提交承诺**：点击 commit，给出 Sepolia 交易链接与区块号。
6. **展示信号**：方向、horizon、evidence、signal hash。
7. **运行验证器**：四级绿灯，展示漏斗。
8. **故障注入**：现场篡改一个 envelope，重跑验证器 → L1 变红，失败类别 `HASH_MISMATCH`。
9. **对比 A/B/C**：命中率、IS/OOS、gas、延迟四张小图。
10. **展示 trial 计数**：链上 trialIndex 与 DSR 的 N。

## F.2 Dashboard 结构（Streamlit，五页）

| 页面 | 内容 | 目的 |
|---|---|---|
| Signal Explorer | 资产/日期选择、cutoff、plan、signal、evidence | 展示研究流程 |
| Commitment Ledger | 事件列表、tx 链接、区块高度、trial 计数 | 展示链上时序 |
| Verification Report | 四级漏斗、失败分类、重取对比 | **核心页**：展示验证在起作用 |
| Experiment Results | A/B/C/L 的 IS/OOS、成本表 | 展示研究结论 |
| Timing Diagram | `cutoff → entry → commit → horizon_end` 时间轴 | 直观展示时序 |

**原则：** dashboard 展示**验证与实验**，不展示 K 线图。

---

# Part G — 风险与兜底

| # | 风险 | 影响 | 兜底 |
|---|---|---|---|
| R1 | Alchemy 配额不足（30M CU / 500 块 getLogs） | 抓取失败、延期 | B1 先测吞吐；缩窗口；缓存复用；第二家 RPC 回填；必要时降到 2 资产 |
| R2 | 回放模式的承诺晚于信号，强 claim 不成立 | 结论被削弱 | 回放与实盘分开报告；实盘用 2–3 周每日信号提供强 claim |
| R3 | 样本量小、跨资产相关 | 统计不可靠 | 不做显著性声明；block bootstrap；报告有效 N；L 作因果对照 |
| R4 | LLM 输出不稳定 / API 版本漂移 | schema 失败、不可复现 | 结构化输出 + 重试；记录 model id/version；失败计入 trial；固定 prompt hash |
| R5 | JCS 跨实现分歧 | 重构假阴性 | 单语言验证器；G5 向量；失败时区分实现分歧与内容不符 |
| R6 | Sepolia 不稳定或重置 | 链上记录丢失 | 记录 deploy block；本地事件快照灾备；必要时迁移 Base Sepolia 并在报告说明 |
| R7 | A/B/C 混淆 | 归因错误 | C 复用 B 产物；A' 可选；同模型同 prompt 同数据 |
| R8 | 验证器误报（provider 差异） | 可信度受损 | 双 provider + `PROVIDER_DIVERGENCE` 单独分类 + 故障注入 |
| R9 | 范围蔓延 | 无法交付 | §A.4 简化清单 + MVRS 边界；新增需求走变更记录 |
| R10 | "验证通过"依赖 manifest 可得 | 信任假设未说明 | manifest 内容寻址 + 公开托管；可用性失败与完整性失败分开报告 |
| R11 | 时间不足 | 交付不完整 | 11-18 检查点 + E.6 裁剪顺序；MVRS 优先 |
| R12 | 免费 RPC 不支持 archive 历史状态，或 CU 超 30M/月 | 回放数据取不到 | B1 第一天实测；退路：公共 archive → 付费档（$49/月）→ 缩到单窗口并声明 |
| R13 | 实盘前 8 天只能用规则计划 | 实盘 LLM 信号仅约 12 个 | 报告分段列出两种模式的信号；主结论不依赖 live 样本量 |

---

# Part H — 一页修订版研究提案（英文，可直接提交）

> 用途：导师/助教要一份"最终要做什么"的简短说明时，直接贴这一节。正文仍是中文任务指南。

**Title.** *Verifiable Point-in-Time Discipline: Can On-Chain Commitment Make an LLM Research Agent's Input Provenance Independently Checkable — and What Does It Cost?*

**Problem.** LLM agents that analyse on-chain data are exposed to look-ahead bias in two places: the data pipeline (a snapshot taken after the fact) and the model weights (memorised outcomes). The 2025–2026 literature has produced off-chain mitigations — Point-in-Time models, decoding-time correction, leakage-safe tool registries, determinism harnesses — but each of them asks the reader to *trust the operator's assertion* that the control was applied. None makes that control independently checkable.

**Research question.** Given only an on-chain commitment record, a published dataset manifest, and public archival chain state, can a third party verify that an AI agent used only information available at its declared cutoff block when it produced a signal? And what does enforcing that verifiability cost, in signal quality and in system overhead?

**Contribution.**

1. **A measurement, not a slogan.** We define a four-level verification ladder (L0 temporal → L1 data integrity → L2 pipeline replay → L3 signal consistency) and report the fraction of signals that survive each level, per configuration.
2. **A clean attribution design.** Three configurations on identical data — **A** (free-form, no PIT), **B** (typed `SignalPlan`, PIT-enforced, off-chain), **C** (B's exact artifacts, on-chain committed). B vs C isolates anchoring; A vs B captures the combined cost of PIT plus output contract. A deliberately leaky **L** config serves as a positive control for the verifier.
3. **A stated boundary.** We separate what commitment proves (a hash existed before a block) from what it does not (the data was used, the reasoning is sound, the weights contain no memory). Model weights are explicitly outside the audited surface.

**System.** A PIT-guarded tool layer over Ethereum archive RPC writes every query into a content-addressed `DataEnvelope`; a builder emits a hashed `DatasetManifest`; a 7B open-weight model (Qwen2.5-7B-Instruct, official knowledge cutoff "2024", **no fine-tuning**, guided JSON) emits a typed `SignalPlan` within a whitelisted DSL; a pure Python executor turns the plan into a signal, so replay is bit-exact; a Solidity contract on Sepolia timestamps the manifest root, plan hash, signal hash, cutoff block hash and entry/horizon blocks before the outcome is observable.

**Evaluation.** Two assets (ETH, WBTC), in-sample 2023 Q4 versus out-of-sample 2025 Q4 (≈104 signals per configuration), plus a two-week live window from 2026-11-16. Metrics: verifiability rates `V_commit`/`V_partial`/`V_complete`, the in-sample minus out-of-sample gap, gas and commitment latency, and detection rate on injected timing violations.

**What this will and will not show.** It will show whether third-party verification of PIT inputs is achievable at this scale, and what discipline costs. It will **not** claim profitability, will not claim the agent's reasoning is sound, and — with ≈104 signals — will not make significance claims; results are reported as effect sizes with bootstrap confidence intervals.

**Deliverables.** (1) end-to-end system: agent, PIT data pipeline, contract, four-level verifier, evaluation harness; (2) a public verification CLI and one-page static summary; (3) an 8–10 page English report that separates what was proven from what was not.

**Scope limits.** On-chain data only; paper trading; no real funds or on-chain execution; no zk/TEE/DAO/tokenisation; two assets, one horizon; no generalisation claims beyond the stated set.

**Timeline.** Three weeks: 2026-11-09 ~ 2026-11-29. Live window 2026-11-16 ~ 2026-11-29; report drafted in parallel from 2026-11-18.

---

# 附录 A — 文献状态与引用纪律

| 文献 | 状态 | 使用注意 |
|---|---|---|
| Look-Ahead-Bench, arXiv:2601.13770 | arXiv preprint（2026-01） | 代码在 GitHub；迁移到 crypto 需说明域差异 |
| Gençay, *What survives honest evaluation?*, arXiv:2608.27734 | arXiv preprint（2026-08） | 只借方法（typed plan、deflation），不借数值 |
| FinCAD, arXiv:2605.24564 | EMNLP 2026 Main（已接收） | 引用 v2（2026-08） |
| DFAH, arXiv:2601.15322 | ICLR 2026 workshop；v4（2026-10） | **只引 v4**；v2 的相关系数已被作者撤回 |
| *Who Counts the Trials?*, SSRN 7187038 | SSRN preprint（2026-07） | 出处需谨慎；只作为"已有更强 ZK 版本"的对照 |
| ERC-8004 实证研究, arXiv:2606.26028 | arXiv preprint（2026-06） | 用于说明 reputation 不可依赖 |
| CryptoBench, arXiv:2512.00417 | arXiv v5（2026-05） | 用于说明 LLM 在 crypto 预测上的弱表现 |
| ERC-8274 | ERC 草案 | 用于验证范式分类（zk/op/tee/attestation） |

**纪律：**

1. preprint 不写成 "published"；
2. 不引用未读过的数字；
3. 不把 hackathon 项目（Aevum、Argus、NEXUS）当作学术基线，只作为 prior art；
4. 不声称本项目"首次"做链上承诺；只声称"首次测量其对 LLM agent PIT 输入的可验证性与代价"。

---

# 附录 B — 待确认事项

以下事项在 Gate 0 前逐项确认。~~删除线~~ 项已拍板，保留记录以便追溯；未划掉的仍需你确认。

1. ~~课程 DDL / 开发周期~~ → **已定：3 周（2026-11-09 ~ 2026-11-29）**，按 §E.4 的 21 天排期；实盘 11-16 开始。
2. ~~LLM provider、模型 ID、预算~~ → **已定：Qwen2.5-7B-Instruct（主模型）、7B 级开源权重、不微调、SuperPOD 单卡 vLLM 服务**，见 §E.1.1。原定主模型 Llama 3.1-8B 因 HF gated 权重授权无法取得而排除；Qwen 已下载并在 A0 实测 guided JSON 20/20。已确认：
   - 权重路径 `/scratch/.../models/Qwen2.5-7B-Instruct`（15 GB，14 个文件，校验通过）；
   - guided JSON 通过率 20/20（unguided 0/20），服务形态为 OpenAI 兼容接口 + `--guided-decoding-backend xgrammar`；
   - cutoff 只能引用官方「2024 年」口径，A0 的日期探测自述不可靠，不进入论证链。
3. ~~A' 配置~~ → **已定：3 周周期内不做**，列为额外设计（§0.2、§E.6）。报告承认 A vs B 的混淆，用 B vs C 与 B vs L 两个干净对照支撑主结论。
4. ~~实盘窗口~~ → **已定：2 周**（2026-11-16 ~ 2026-11-29），目标 ≥ 24 个信号；若第 1 周产物未就绪，11-16 ~ 11-17 用规则化计划兜底。
5. ~~报告语言~~ → **已定：英文**；写作从第 2 周起与实验并行，第 3 周定稿。
6. ~~成员姓名与学号~~ → **已定**：叶川 21317834 / 张歆洁 21360788（数据）/ 张沛 21321823（验证），与 `Q3_project_scope.md` 一致。
7. ~~是否要 Dashboard~~ → **已定：不做**。3 周周期下用 CLI 报告 + 一页静态总览；Streamlit 仅作为额外设计。
8. **GPU 分钟预算**：SuperPOD 账户累计上限 19,200 GPU·min。本方案用每日约 30 分钟的批处理推理作业（见 §E.1.1），3 周合计显著低于上限；**不要在实盘期 24/7 常驻服务**。

---

# 附录 C — 关键设计决策记录（ADR 摘要）

| ID | 决策 | 理由 | 替代方案与为何不选 |
|---|---|---|---|
| ADR-1 | 原子 commit，而非三段式状态机 | 同一 operator 链下生成全部产物，分段交易不增加可验证性 | 三段式：gas 高、失败面大、证明力相同 |
| ADR-2 | LLM 只输出 `SignalPlan`，执行器纯函数 | 使第三方可 bit-exact 重算；LLM 本身不可复现 | 转录重放：依赖模型版本，重算不保证一致 |
| ADR-3 | C 复用 B 的产物 | 使 B vs C 成为纯锚定对照 | 独立运行 C：LLM 非确定性引入混淆 |
| ADR-4 | 主数据源只用原始 RPC | 聚合器历史不可按块复现 | Dune/DefiLlama 主源：provenance 主张失效 |
| ADR-5 | Sepolia L1 测试网 | 免费；block time 作为客观时钟的叙事最干净 | Base Sepolia：L2 时间戳由 sequencer 设定，需多解释一层 |
| ADR-6 | 不做 zk / TEE / ERC-8004 reputation | 成本不匹配；信任假设与叙事冲突；reputation 可被 Sybil 操纵 | zkML：LLM 不可行；TEE：硬件信任 |
| ADR-7 | 用泄漏注入 L 作正对照 | IS/OOS 差不能单独证明泄漏 | 只报告 IS/OOS：无法区分泄漏与过拟合 |
| ADR-8 | 失败分类学 + 双 provider | 避免把基础设施问题误判为篡改 | 单一 provider：无法区分 |
| ADR-9 | 主模型改为 Qwen2.5-7B-Instruct | Llama 3.1-8B 权重为 HF gated repo，授权无法取得；Qwen 开放权重、A0 实测 guided JSON 20/20 | 坚持 Llama：无法下载，项目无法开始；换 14B：下载与推理成本上升，cutoff 同样只有年粒度 |

---

*本计划中的文献结论均来自 2026-11-08 的公开检索；未标注为"已接收"的均为 preprint。实验数值为设计目标，不是已获得的结果。*
