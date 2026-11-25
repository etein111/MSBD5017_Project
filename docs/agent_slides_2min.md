# Agent 部分 · 2 分钟讲解

> 叶川 · Track A（agent）。英文讲稿，中文说明。时长 ~2 分钟（约 280 词 @ 140–150 wpm）。

---

## 0. 你在 PPT 里的位置

团队按**数据流**顺序讲最顺：

```
① 问题 + 系统总览      （叶川，~30s）
② 数据 PIT             （张歆洁，2min）
③ Agent ← 你在这里     （叶川，2min）
④ 合约 + 验证          （张沛，2min）
⑤ 结果 + 下一步        （收尾）
```

**结论：你在「中段偏后」——紧接在数据之后、验证之前。** 理由：数据是「输入」，agent 是「把输入变成信号」，验证是「检查信号」。你上一环交给你的东西（钉死的数据）是你开场的抓手，你产出的东西（可重放的信号）正好交给下一环去验证。这样三人的话能自然衔接。

如果你同时讲①（问题），那你就是「最前 + 中段」两处出场。

---

## 1. Slide 1 — Agent 的职责（≈ 30s）

**On-slide:**

> **Agent: turns pinned data into a verifiable signal — by choosing, not computing.**
>
> - Input: point-in-time data from Track B.
> - Output: a typed `SignalPlan` that anyone can replay.
> - The agent **never places a trade** and **never computes a number**.

**Script:**

The agent sits between the data and the verification. It takes the point-in-time data my teammate just described, and turns it into a signal. The key decision we made: the agent **chooses, it does not compute**. It never calculates a number, and it never places a trade — it only emits a plan that anyone can replay and backtest.

---

## 2. Slide 2 — 怎么做：选而不算（≈ 45s）

**On-slide:**

> **Choosing, not computing.**
>
> - 7 strategy templates, fixed in code.
> - The LLM picks: **template + direction + threshold** — nothing else.
> - A **deterministic executor** turns that choice into a signal, bit-for-bit.

**Script:**

How? We give the model seven strategy templates — trend-following, mean-reversion, and so on — all fixed in code. The model only picks **one template, one direction, and one threshold**. It cannot invent a metric, an operator, or a window.

Then a **deterministic executor** turns that choice into a signal. Same input, same output, every time — so a third party can recompute it bit-for-bit. That's what makes verification possible downstream.

---

## 3. Slide 3 — 诚实边界 + 回应老师（≈ 45s）

**On-slide:**

> **We prove *when* the input existed — not that the reasoning is sound.**
>
> - ✅ Committed before outcome; replayable; verifiable.
> - ❌ Not: profitability, or "the reasoning was correct".

**Script:**

One thing we state carefully, because it's easy to overclaim: what we commit to is **when the input existed**, not **that the reasoning was sound**. The chain proves timing; the replay proves the signal follows from the inputs. It does not prove the strategy is good, or profitable.

And that's exactly the scope the reviewers asked us to keep narrow. On their suggestions — automated template discovery and an agent loop that tunes its own parameters — we've marked both as the natural next step, not part of this semester's claim.

---

## 4. Slide 4 — 转场（≈ 10s）

**On-slide:**

> **A plan, a hash, ready to be committed — handing off to verification.**

**Script:**

So the agent's output is one typed plan with one hash — nothing else. That hash is exactly what my teammate commits on-chain and verifies. Over to the verification.

---

## 5. 老师评语 → 怎么融入

| 老师建议 | 落在谁 | 你怎么处理 |
|---|---|---|
| **Distinguish timely input commitments from proof of sound reasoning** | Agent（你） | Slide 3 原话回应，这是你这段最重要的诚实句 |
| **Adaptive template (automated template discovery)** | Agent（你） | 放 future work，Slide 3 一句话带过 |
| **Explore an agent loop for tuning parameters** | Agent（你） | 同上，Slide 3 与「automated discovery」并提 |
| **Have the agent write strategy code for review/backtest, not place trades** | Agent（你） | Slide 1 已强调「never places a trade, emits a plan to replay/backtest」——我们本来就是这么做的，讲出来即可 |
| **Narrow the research question to fit the timeline** | 全体 | Slide 3 收口「这是本学期的 scope」 |
| **RPC rate / block-range / historical limits, cache + backoff** | 数据（张歆洁） | 不在你这段，但 Q&A 备好一句 |
| **Binance / Birdeye / OKX APIs** | 数据（张歆洁） | 同上 |
| **ZK-proof validation to hide parameters** | 合约/验证（张沛） | 不在你这段 |
| **Cross-chain timestamped provenance** | 合约/验证（张沛） | 不在你这段 |
| **APIs for DeFi trading bots** | 全体 future work | 可放收尾页 |

**原则：** 你这段只认领落在 agent 上的评语（timely input / adaptive template / agent loop / 不直接下单），其余留给对应队友，避免抢话、也避免这段超时。

---

## 6. Agent 相关备答（被追问时用）

**Q: 模型到底算了什么？**
It computes nothing. It only reads a pre-computed table and picks template + direction + threshold. Every number is computed by the deterministic executor.

**Q: 那模型有什么价值？**
It's the decision layer — which regime, which template, how aggressive the threshold. That choice is real judgment; the arithmetic is just replayable mechanics.

**Q: 7 个模板是不是太少？**
Deliberately bounded — it makes the plan hash enumerable and the trial count auditable. Automated template discovery is the future work, exactly as the reviewer suggested.

**Q: 你的 agent 会自己下单吗？**
No. It emits a plan for review and backtesting. Trading is out of scope for this research.

**Q: 温度 0 能保证可复现吗？**
It removes sampling noise, and we record prompt hash + model id. We only require the executor to be bit-exact; the plan is replayed, not regenerated.
