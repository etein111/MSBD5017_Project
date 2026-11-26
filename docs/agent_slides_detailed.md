# Agent 部分 · PPT 详细版（含图表 + 真实数据）

> 叶川 · AI agent 部分。每页给：**PPT 上放什么**（含图表画法 + 真实数据）+ **讲稿**（英文）。
> 数据全部来自本地真实跑出的结果（`runs/i1-gpu-demo`、`runs/replay-final`），不是示意。

---

## 位置（不变）：数据之后、验证之前

```
① 问题+总览 → ② 数据(张歆洁) → ③ Agent(你) → ④ 验证(张沛) → ⑤ 收尾
```

---

## Slide 1 — Agent 的职责（≈ 30s）

### PPT 上放什么

**标题：** `Agent: turns pinned data into a verifiable signal — choosing, not computing.`

**图 A —— 三环链路（横向流程图）：**

```
  ┌──────────┐      ┌─────────────────┐      ┌──────────┐
  │  Data    │ ───▶ │      Agent       │ ───▶ │ Verify   │
  │  (data)  │      │  ← 高亮这一格      │      │(verifier)│
  │ PIT 数据  │      │ 选模板，不算数      │      │ L0–L3    │
  └──────────┘      └─────────────────┘      └──────────┘
```

PPT 画法：三个圆角矩形 + 两个箭头；中间矩形用主题色高亮、放大。下面三行小字分别标「张歆洁 / 叶川 / 张沛」。

**三个要点（右侧或下方，各一行）：**

- **Input** — point-in-time data (data layer)
- **Output** — a typed `SignalPlan` anyone can replay
- **Never places a trade · never computes a number**

### 讲稿

The agent sits between the data and the verification. It takes the point-in-time data my teammate just described, and turns it into a signal. The key decision: the agent **chooses, it does not compute**. It never calculates a number, and it never places a trade — it only emits a plan that anyone can replay and backtest.

---

## Slide 2 — 选而不算（≈ 45s）

### PPT 上放什么

**标题：** `Choosing, not computing: 7 templates, one choice, one deterministic signal.`

**图 B —— 答题卡 → 计划（纵向流程，这是你的核心机制图）：**

```
   7 templates (fixed in code)          ← 写死
        │
        ▼  LLM 只选三样
   ┌─────────────────────────┐
   │ { template_id,          │
   │   direction,            │
   │   theta }               │   ← 答题卡 PlanChoice
   └─────────────────────────┘
        │
        ▼  build_plan 确定性展开
   ┌─────────────────────────┐
   │ SignalPlan              │
   │   f1 > 0.01, action=BUY │   ← 完整计划，带 hash
   └─────────────────────────┘
        │
        ▼  执行器 execute()
        signal (BUY / SELL / HOLD)   ← 谁算都一样
```

**图 C —— 7 模板表（真实，缩小字号放角落或独立小表）：**

| 模板 | 触发条件（BUY） | θ 范围 |
|---|---|---|
| `flow_pressure` | 12h 净流入 z-score > θ | 0.5–3.0 |
| `volume_spike` | 12h 成交量 z-score > θ | 0.5–3.0 |
| `trend_follow` | 12h 动量 > θ | 0.2%–5% |
| `mean_reversion` | 24h 动量 < −θ | 0.2%–5% |
| `liquidity_shock` | 12h 流动性下降 > θ 且放量 | 5%–50% |
| `carry_regime` | 借贷利率 < θ 且动量 > 0 | 1%–15% |
| `confirmed_breakout` | 24h 动量 > θ 且放量 | 0.5%–10% |

> PPT 提示：7 个全放会挤，建议主图只放图 B（答题卡→计划），7 模板表放在 Slide 3 例子旁边作为「模型可选的菜单」，或作为 backup slide。这里先给全表供你取舍。

### 讲稿

How? We give the model seven strategy templates — trend-following, mean-reversion, and so on — all fixed in code. The model only picks **one template, one direction, and one threshold**. It cannot invent a metric, an operator, or a window.

Then a **deterministic executor** turns that choice into a signal. Same input, same output, every time — so a third party can recompute it bit-for-bit. That's what makes verification possible downstream.

---

## Slide 3 — 一个真实例子（≈ 45s）★ 最出彩的一页

### PPT 上放什么

**标题：** `One real run, end to end — WETH @ block 18,259,265 (Qwen2.5-7B).`

**图 D —— 真实例子卡片（纵向五段，从上到下，全真实数据）：**

```
① 模型看到的指标（节选 3 行）
   price_momentum @3600 = 2.53%
   price_momentum @7200 = 3.31%
   volume_z        @3600 = 1.65

② 模型的回答（7.85 s）
   {"template_id":"trend_follow","direction":"BUY",
    "theta":"0.01","reasoning_text":"Bullish as 12h momentum is positive."}

③ 展开成计划
   f1 > 0.01   (trend_follow)

④ 执行器算
   BUY · confidence 0.015 · evidence f1 = 0.0253

⑤ 验证 L0–L3
   L0 ✓  L1 ✓  L2 ✓  L3 ✓   →  verdict: complete
```

**图 E —— 验证勾选（也可独立一行小徽章）：**

`L0 时序 ✓ · L1 数据 ✓ · L2 复现 ✓ · L3 信号 ✓ = complete`

> PPT 画法：五段用「向下箭头」串联的卡片流，每段一行小标题 + 一两个值；第⑤段用绿色对勾强调。这张图是全场记忆点，值得做精致一点。

### 讲稿

Let me show one real run. At block 18,259,265, the model saw twelve-hour momentum of 2.5% and volume a z-score of 1.65. It answered: trend-following, buy, threshold 1% — "bullish, momentum is positive."

That expands to the plan `momentum > 1%`. The executor evaluated it — buy, with the actual evidence attached. And the verifier passed all four levels: timing, data, replay, signal — **complete**.

So this is the whole loop, on real data with a real model, in about eight seconds.

---

## Slide 4 — 诚实边界 + 下一步（≈ 10s）

### PPT 上放什么

**标题：** `We prove when the input existed — not that the reasoning was sound.`

**两行：**

- ✅ Committed before outcome · replayable · verifiable
- ❌ Not: profitability, or "the reasoning is correct"

**Future work（回应老师，小字两行）：**

- automated template discovery · an agent loop that tunes its own parameters

**转场一句：** `One plan, one hash → handed to verification.`

### 讲稿

One thing we state carefully: we commit to **when the input existed**, not **that the reasoning was sound**. And on the reviewers' suggestions — automated template discovery, an agent loop that tunes its own parameters — we've marked both as the natural next step. My teammate takes the plan's hash and verifies it on-chain.

---

## 附录：图表数据源（供你核对/再导出）

| 数据 | 值 | 来源文件 |
|---|---|---|
| LLM 指标表 | `price_momentum@3600=0.025317`, `@7200=0.033068`, `volume_z@3600=1.647726` | `runs/i1-gpu-demo/…/steps/06_prompt.json` |
| LLM 输出 | `trend_follow / BUY / 0.01 / "Bullish…"`，7.854 s | `…/steps/07_model_response.json` |
| 计划 | `f1 > 0.01`，`plan_hash 0x50addcaa…` | `…/steps/08_plan.json` |
| 执行结果 | `OK / BUY / confidence 0.0153 / f1=0.0253` | `…/steps/09_result.json` |
| 验证 | `complete`，L0 12 / L1 5792 / L2 7 / L3 9 | `…/steps/15_verification.json` |
| 全量回放（rule） | B 104 信号 V_commit=0；C 104/104 复用、V_complete=100%；IS 73.3% / OOS 66.7% | `runs/replay-final/eval/table.md` |
| 方向分布 | IS：BUY 9 / HOLD 37 / SELL 6；OOS：BUY 12 / HOLD 34 / SELL 6 | `runs/replay-is|replay/summary.json` |

## 演讲者提示

- **重点时间押在 Slide 3**：那个真实例子是全场的记忆点，宁可在这里多停 5 秒，也不要念 7 个模板名。
- **Slide 2 的 7 模板表可剪**：如果时间紧，只放图 B（答题卡→计划），7 模板表放到 backup。
- **被问「这是 LLM 还是规则」**：Slide 3 是 LLM（1 个真实信号）；全量 104 是规则基线。主动说清，别让专家误读。
- **被问「模型价值在哪」**：它做的是 regime 判断 + 阈值松紧，算术交给执行器。
