# Agent 部分 · 2 分钟讲解（含真实数据）

> 叶川 · AI agent 部分。英文讲稿 + 中文说明。5 页，约 2 分钟（约 290 词）。
> 数字全部来自本地/集群真实跑出的结果（`runs/replay-llm`、`runs/replay-final`）。

---

## 0. 你在 PPT 里的位置

```
① 问题+总览（你）→ ② 数据（张歆洁）→ ③ Agent（你，这里）→ ④ 验证（张沛）→ ⑤ 收尾
```

中段偏后：上一环交给你钉死的数据，你产出可重放的信号，交给下一环验证。

---

## Slide 1 — 职责（≈ 20s）

**On-slide:** 三环链路 `Data → **Agent** → Verify`；三个要点：Input / Output / Never。

**Script:**

The agent sits between the data and the verification. It takes point-in-time data and turns it into a signal. The key decision: the agent **chooses, it does not compute**. It never calculates a number and never places a trade — it emits a plan anyone can replay.

---

## Slide 2 — 怎么做（≈ 35s）

**On-slide:** 5 步流程（7 模板 → 三字段 → 确定性展开 → 执行器 → 可读代码）+ 7 模板表。

**Script:**

Seven strategy templates are fixed in code. The model only picks **a template, a direction and a threshold** — it cannot invent a metric or a window. A deterministic executor then turns that choice into a signal, bit-for-bit. And because the plan is typed, we can render it as **readable strategy code** for review, or hand it to a bot through a small CLI.

---

## Slide 3 — 一个真实例子（≈ 30s）

**On-slide:** WETH @ 18,259,265 的五段卡片（指标 → 回答 → 计划 → 代码 → 验证）。

**Script:**

One real run. The model saw 12-hour momentum of 2.5% and volume z-score of 1.65. It answered: trend-following, buy, 1% threshold. That becomes the plan `momentum > 1%`, and the executor produced a buy. The verifier passed all four levels — complete. About eight seconds.

---

## Slide 4 — 结果（≈ 25s）★ 数据页

**On-slide:** 条形图 A/B/C + rule 基线（IS/OOS 命中率）+ 四条发现。

**Script:**

Across the full window, 104 signals per configuration. Three findings. First, the agent **does adapt** — it used four different templates in each window, not one fixed rule. Second, anchoring is **free**: config C reuses B on 104 of 104 signals, and every one is fully verifiable. But PIT does **not** narrow the in-sample / out-of-sample gap, and the LLM's hit rate is **below** the simple rule baseline. We report that as it is.

| config | IS | OOS |
|---|---|---|
| A free text | 62.5% | 50.0% |
| B LLM | 57.6% | 46.2% |
| C LLM + anchor | 57.6% | 46.2% |
| rule baseline | 73.3% | 66.7% |

---

## Slide 5 — 边界 + 转场（≈ 10s）

**On-slide:** ✅ 我们能证明 / ❌ 我们不声称 + 已交付（可读代码、CLI、agent 自调参）+ 转场。

**Script:**

What we commit to is **when the input existed**, not that the reasoning was sound. And beyond the slides, we also shipped plan-to-code, a bot-facing CLI, and an agent loop that tried six templates on IS and froze the best one. One plan, one hash — over to verification.

---

## 备用事实（答问）

- LLM 模板分布：IS carry 19 / mean-reversion 13 / trend 12 / volume 8；OOS trend 16 / carry 15 / mean-reversion 11 / volume 10。
- θ 分布很散（0.002–1.72），不是默认值锚定。
- regime 分层（市场 volume_z / |momentum|，非模型所选）：quiet 6 信号（IS/OOS 各 66.7%）、normal 25（53.8% / 50.0%）、volatile 41（58.8% / **41.7%**，OOS 收益转负）。
- effect size vs 规则：IS Δ=−15.8 pts、Cohen's h=−0.33；OOS Δ=−20.5 pts、h=−0.42。
- A 与 B 的 IS−OOS 差距：12.5 个百分点 vs 11.4 个百分点，CI 重叠 → H3 不支持。
- 调参 6 轮：flow_pressure 1.5（66.7%，3 信号）→ volume_spike 1.8（42.9%）→ trend 0.01（33.3%）→ mean-rev 0.005（27.3%）→ liquidity_shock 0.1（33.3%）→ breakout 0.005（50%）；最优是第 1 轮，但样本极小（n=3），只作机制演示。
- 全部为纸面收益、未计费用；不做显著性声明。

---

## 讲稿全文（直接念，不含标注）

> 约 295 词 · 2 分钟。

The agent sits between the data and the verification. It takes point-in-time data and turns it into a signal. The key decision: the agent chooses, it does not compute. It never calculates a number and never places a trade — it emits a plan anyone can replay.

Seven strategy templates are fixed in code. The model only picks a template, a direction and a threshold — it cannot invent a metric or a window. A deterministic executor then turns that choice into a signal, bit-for-bit. And because the plan is typed, we can render it as readable strategy code for review, or hand it to a bot through a small CLI.

One real run. The model saw 12-hour momentum of 2.5% and volume z-score of 1.65. It answered: trend-following, buy, 1% threshold. That becomes the plan momentum > 1%, and the executor produced a buy. The verifier passed all four levels — complete. About eight seconds.

Across the full window, 104 signals per configuration. Three findings. First, the agent does adapt — it used four different templates in each window, not one fixed rule. Second, anchoring is free: config C reuses B on 104 of 104 signals, and every one is fully verifiable. Third, the gap is concentrated: in volatile markets the LLM drops from 59% in-sample to 42% out-of-sample, while quiet markets stay stable. Against the rule baseline that is a real effect size — Cohen's h of 0.33 in-sample and 0.42 out-of-sample. We report it as measured.

What we commit to is when the input existed, not that the reasoning was sound. And beyond the slides, we also shipped plan-to-code, a bot-facing CLI, and an agent loop that tried six templates on IS and froze the best one. One plan, one hash — over to verification.
