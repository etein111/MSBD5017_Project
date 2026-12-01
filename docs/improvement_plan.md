# 四个改进方向 · 设计文档

> 老师总结的四个方向。每个方向给出：**是什么 / 归属模块 / 现状 / 要补什么代码 / 工作量 / pre 怎么体现**。
> 模块口径：`agent`（叶川）· `data`（张歆洁）· `verifier` + `eval`（张沛）。

---

## 方向 1 · Integrity correctness — 审计证明的是「字节」，不是「策略质量」

**是什么。** 我们的链上承诺 + 四级验证器证明的是：**这堆字节在 cutoff 之前就存在、没被篡改、能被逐字节重放**。它**不**证明策略好、不证明收益、也**不**自动防 p-hacking（在样本内反复试到显著）。

**归属。** `verifier`（已实现完整性证明）+ `eval`（质量/过拟合是它的职责）+ `agent`（策略来源）。

**现状。**
- `verifier/levels.py` L0–L3：完整性 ✅
- `verifier/types.py` verdict 语义（complete/partial/failed）：完整性与质量分开 ✅
- `eval/verifiability.py` V_commit/V_partial/V_complete：完整性漏斗 ✅

**要补的代码（小）。**
1. `verifier/report.py` 或 `docs/trust_model.md`：在每份报告头加一行固定声明
   > *"This verdict attests byte integrity and replayability. It is **not** evidence of strategy quality, profitability, or freedom from p-hacking."*
2. `agent/cli.py` 加一个 `--audit-scope` 帮助文本，说明 `execute` 只证明「计划→信号」的确定性，不证明计划聪明。

**工作量。** 0.5 块（主要是措辞 + 一处报告字段）。**不产生新数据。**

**pre 体现。** 已在你第 5 页（"We prove when the input existed — not that the reasoning is sound"）。方向 4 才是「质量/过拟合」的正面回答，两者在 pre 上要**连起来讲**：完整性我们做了，质量与过拟合交给方向 4 的统计。

---

## 方向 2 · Common target / differentiation — 与「同一 Merkle-hash 家族」的共同点与差异

**是什么。** 链上承诺不是新东西（Chainlink Proof-of-Reserve、内容寻址存储、Proofs of existence 都在做「哈希上链」）。要说清我们与它们**共用**什么（哈希承诺、不可篡改时间戳），**差异**在哪（确定性执行器 + 类型化计划 + 泄漏正对照 + 代价分解）。

**归属。** 论述为主，落在 `data`（`dataset_root` 的具体哈希构造）+ 报告 related work。代码几乎不用改，但要**写清一个具体的技术差异**。

**现状。**
- `schemas/canon.py::dataset_root`：**排序文件哈希**（`sha256(join("\n", f"{path}:{sha}" sorted))`），不是 Merkle 树。
- `signal_id`：`keccak256(abi.encodePacked(planHash, datasetRoot, keccak(asset), direction, entryBlock))`。

**要补（文档，不是代码）。** 在 `docs/trust_model.md` 加一节「为什么不改用 Merkle 树」：
- Merkle 树的价值是 **O(log n) 选择性披露**（只公开一个分支证明某个叶子在树里）。
- 我们整包发布、全量验证，**不需要选择性披露**；排序哈希更简单、bit-exact、跨语言无歧义。
- 这是差异化的第一个点：**我们不是「又一个 Merkle 承诺」，而是「承诺 + 可重放执行 + 泄漏正对照」**。

**工作量。** 0.5 块（纯文档）。

**pre 体现。** 加一张对比表（可以放在你开场的「问题」页，或收尾）：

| | 传统哈希上链 | 我们 |
|---|---|---|
| 证明什么 | 某字节存在 | 存在 + **由声明的程序从 pin 数据算出** |
| 数据时点 | 自报 | **区块钉死 + 双 provider 重取** |
| 验证 | 比对哈希 | **重放执行器逐字节** |
| 正对照 | 无 | **故意泄漏，验证器必须抓** |

---

## 方向 3 · Privacy-preserving verification（ZK）— 不公开策略参数也能验信号

**是什么。** 现在验证器要拿到 `plan.json` 明文才能重放。ZK 方向是：**证明 `execute(plan, metrics) = signal` 成立，但不公开 plan 的敏感参数**（θ、模板、甚至资产）。

**归属。** `verifier`（张沛）+ 合约（`SignalLedger.sol`）。**这是四个方向里工作量最大、一个学期最可能做不完的，必须诚实定边界。**

**现状。** 完全没有 ZK 代码。

**要补（先设计，再最小原型）。**

1. 明确「隐藏什么、证明什么」：
   - 隐藏：`theta`、`template_id`、`direction`（策略参数）。
   - 公开：`dataset_root`、`plan_hash`、`signal_hash`、区块引用。
   - 证明：存在一个 plan，其哈希 = 承诺的 `plan_hash`，且 `execute(plan, metrics) == committed signal`。
2. 工具选型：**zkVM（RISC Zero / SP1）优于手写 Circom** —— 执行器是 Python 的 Decimal 算术 + JCS 哈希，用 zkVM 可以「证明一个 Python 程序的执行」，避免把整个执行器翻译成电路。
3. 接入点：合约的 `commitSignal` 现有参数不变；新增一个 `verifyProof`（或离线验证 proof 后返回 receipt），`plan` 明文从 bundle 里移除，代之以 proof。

**工作量。** 3–4 块，且依赖张沛的合约 + 需要新环境（zkVM 工具链）。**建议：本课程内只做「设计 + 一个不接链的 proof-of-concept」（证明 `execute` 在一个极简输入上的 zkVM 执行），完整接链写进 future work。**

**pre 体现。** 作为 future work 一句话带过，诚实说「ZK 是自然的下一步，但证明一个 Decimal 算术 + JCS 的执行器，工作量超出一个学期」。**不要假装做完了。**

---

## 方向 4 · Signal rigor — effect size / CI / regime conditioning / overfitting

**是什么。** 信号结果的统计严谨性：不只报命中率，还要报**效应量、置信区间、按 regime 分层、过拟合控制**。

**归属。** `eval`（张沛）为主，`agent`（叶川）负责产出能让 eval 分层的数据。

**现状（`eval/stats.py` + `eval/leakage.py`）。**

| 项 | 现状 |
|---|---|
| Confidence interval | ✅ `bootstrap_mean_ci`、`bootstrap_difference_ci`（IS-OOS gap CI 已在结果页） |
| Overfitting control | ✅ `deflated_sharpe_ratio`（DSR）、`expected_max_sharpe` |
| **Effect size** | ❌ 只报了命中率差值，没有标准化效应量，也没报 `mean forward return ± CI` |
| **Regime conditioning** | ❌ 没有按 regime 分层 |

**要补的代码（中，能落地，产生新数据）。**

1. **Effect size**（`eval/stats.py` 新增）：
   - `effect_size(treatment, control) -> dict`：报命中率差 + `mean forward return` 差 + Cohen's h（比例效应量）+ 各自 bootstrap CI。
   - 结果页从「57.6% vs 73.3%」升级为「Δ=−15.7 pts, 95% CI [−xx, +yy], Cohen's h = z.z」。
2. **Regime conditioning**（`eval/leakage.py` 或新 `eval/regime.py`）：
   - 每个 cutoff 打一个 regime 标签，**用市场自身的量**（如 `volume_z`、`|price_momentum|` 的阈值），**不能用模型选的 template 当 regime**（那会循环论证）。
   - `regime_summary(records, bins) -> dict`：按 `quiet / normal / volatile` 三层，分别报信号数、命中率、mean return。
   - `agent` 侧配合：`i1_run` 的 run-record 里已经带了 `cutoff_block`，eval 从指标表现算 regime，不用改 agent。
3. **Overfitting 已够**，只需在报告里把 DSR 的数字**显式写出来**（现在算了但没上结果页）。

**工作量。** 1.5 块（effect size 0.5 + regime 0.5 + 报告整合 0.5）。**产生真实新数据，直接进结果页。**

**pre 体现。** 结果页（第 4 页）升级：
- 命中率条 → 加 **effect size + CI**（把 `gap [95% CI]` 从脚注提成主信息）。
- 加一行 **regime 分层**（如「volatile regime 下 LLM 命中率 xx%，quiet 下 yy%」）。
- 加一句 DSR：「在 104 次试验下，DSR 校正后显著性依旧不成立」——这直接回击 p-hacking 质疑。

---

## 汇总：归属 + 优先级 + 谁做

| 方向 | 模块 | 现状 | 要补 | 工作量 | pre 位置 |
|---|---|---|---|---|---|
| 1 Integrity vs quality | verifier + eval | ✅ 完整性 | 报告声明 + 措辞 | 0.5 | 你第 5 页 |
| 2 Merkle family 定位 | data + 报告 | ✅ 排序哈希 | 对比表 + 文档 | 0.5 | 开场/收尾对比表 |
| 3 ZK | verifier | ❌ 无 | 设计 + 最小 POC | 3–4（可砍） | future work |
| 4 Signal rigor | eval + agent | 部分（CI/DSR） | effect size + regime | 1.5 | 结果页升级 |

**建议顺序：** 4 → 2 → 1 → 3（3 视时间决定做不做 POC）。

**三个能立即落地、且进 pre 的：** 方向 4（effect size + regime，张沛）、方向 2（对比表，你）、方向 1（声明措辞，张沛）。
**一个要诚实砍的：** 方向 3（ZK）——设计文档给方案，完整实现写 future work。
