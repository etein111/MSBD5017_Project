# Interim Report — 3-Minute Presentation (English + 中文)

**Course / topic:** MSBD5017 · Topic 2 — Blockchain-Native AI Research Agent for On-Chain Crypto Quant.
**Team:** Ye Chuan (agent), Zhang Xinjie (data), Zhang Pei (contracts & verification).
**Length:** ~3 minutes, 4 slides (~420 words script @ ~140 wpm).

---

## Slide 1 — Title & Problem (≈ 45 s)

**Title:** *Verifiable AI Signals for On-Chain Crypto Trading*
**中文标题：** *可验证的链上加密交易 AI 信号*

**On-slide (layout):**

> **Team & roles**
>
> - **Ye Chuan** — AI agent & deterministic pipeline (Track A)
> - **Zhang Xinjie** — on-chain data & provenance (Track B)
> - **Zhang Pei** — smart contract & verification (Track C)
>
> **Problem: AI "research agents" can't prove when they knew something.**
>
> - Crypto backtests from LLM agents look great — until you realize the model may have "seen" the future.
> - No one can tell whether the data was actually available *before* the signal.
> - Result: results that don't reproduce in live trading, and no trust.

**中文排版：**

> **成员与分工**
>
> - **叶川** — AI 代理与确定性管线（Track A）
> - **张歆洁** — 链上数据与溯源（Track B）
> - **张沛** — 智能合约与验证（Track C）
>
> **痛点：AI「研究代理」无法证明它是在什么时候知道某条信息的。**
>
> - 用大模型做加密回测看起来很好——直到你发现模型可能「看过」未来。
> - 没人能判断数据是不是在信号发出*之前*就真的可获取。
> - 结果：回测无法在实盘中复现，也没有信任可言。

**Speaker script:**

Good morning. I'm Ye Chuan; our team of three builds a **blockchain-native AI research agent** for on-chain crypto trading. I handle the agent and its deterministic pipeline; **Zhang Xinjie** builds the data and provenance; **Zhang Pei** builds the contract and verification.

The pain point: people now use LLMs as analysts — the model reads data, forms a view, recommends a trade. But a recommendation is only credible if you can prove *when its information became available*. If a model "remembers" an asset rose later, you get a backtest that looks great and fails live. Today no one can audit *when* an AI agent's data came from — so you can't trust the signal. That's what we're solving.

**中文讲稿：**

早上好。我是叶川；我们三人团队在做**链上加密交易的「区块链原生」AI 研究代理**。我负责代理与确定性管线；**张歆洁**负责数据与溯源；**张沛**负责合约与验证。

痛点：现在人们把大模型当分析师——模型读数据、形成判断、给出交易建议。但一条建议只有在你能证明「它的信息是何时可获取的」时才可信。如果模型「记得」某资产后来涨了，你就会得到看起来很漂亮、实盘一跑就崩的回测。今天没人能审计 AI 代理的数据是*什么时候*来的——所以你无法信任这条信号。这正是我们要解决的。

---

## Slide 2 — Solution & Innovation (≈ 50 s)

**On-slide (layout):**

> **Solution: make every AI signal auditable by anchoring it to the blockchain.**
>
> 1. **Point-in-time data** — every data read is pinned to a block and hash.
> 2. **Typed plan, not prose** — the model only picks a strategy template + threshold, never computes numbers.
> 3. **Deterministic executor** — the plan becomes a signal through a pure, bit-exact function.
> 4. **On-chain commitment** — the hashes go on-chain *before* the outcome.
> 5. **Independent 4-level verifier** — anyone re-checks L0–L3 from public data alone.

**中文排版：**

> **方案：把每一条 AI 信号锚定到区块链上，让它可被审计。**
>
> 1. **时点数据** — 每一次数据读取都钉死到某个区块及其哈希。
> 2. **类型化计划，而非散文** — 模型只选一个策略模板 + 一个阈值，不计算数字。
> 3. **确定性执行器** — 计划通过一个纯函数、逐字节精确地变成信号。
> 4. **链上承诺** — 哈希在结果揭晓*之前*上链。
> 5. **独立四级验证器** — 任何人仅凭公开数据就能重查 L0–L3。

**Speaker script:**

Our solution has five parts.

First, **point-in-time data**: every read is pinned to a block and its hash. Second, a **typed plan** — the model picks one of seven templates and a threshold, never computes numbers. Third, a **deterministic executor** turns the plan into a signal bit-for-bit. Fourth, the hashes are **committed on-chain before the outcome**. Fifth, an **independent four-level verifier** re-checks everything from public data alone.

The key idea: we don't just claim the system is honest — we treat **verifiability as a measured quantity**, with a deliberate-leak control proving the verifier catches cheating.

**中文讲稿：**

我们的方案有五部分。

第一，**时点数据**：每次读取都钉死到区块及其哈希。第二，**类型化计划**——模型只从七个模板里选一个并给阈值，从不计算数字。第三，**确定性执行器**把计划逐字节地变成信号。第四，哈希在结果揭晓**之前**就**上链承诺**。第五，**独立四级验证器**仅凭公开数据复验。

关键点：我们不只是*声称*系统诚实，而是把**可验证性当作可度量的量**，并用「故意泄漏」的对照证明验证器真能抓住作弊。

---

## Slide 3 — Current Progress (≈ 60 s)

**On-slide (layout):**

> **Progress: all three tracks built, end-to-end verified.**
>
> - **Data** — 2 published datasets (WETH/WBTC, IS + OOS), ~55k block-pinned records each, content-addressed.
> - **Agent** — 7-template planner (guided JSON, Qwen2.5-7B) + deterministic executor.
> - **Contract & verifier** — `SignalLedger.sol` + L0–L3 verifier, 10 fault classes, **486 tests**.
> - **End-to-end** — real data + real model passed **all four verification levels**.
> - **Full replay** — config C reuses B on **104/104** signals; **100% verifiable**.

**中文排版：**

> **进展：三条线全部完成，端到端已通过验证。**
>
> - **数据** — 2 个已发布数据集（WETH/WBTC，样本内 + 样本外），各约 5.5 万条区块钉死记录，内容寻址。
> - **代理** — 7 模板规划器（guided JSON，Qwen2.5-7B）+ 确定性执行器。
> - **合约与验证器** — `SignalLedger.sol` + L0–L3 验证器，10 类故障注入，**486 个测试**。
> - **端到端** — 真实数据 + 真实模型，**四级验证全部通过**。
> - **全窗口回放** — 配置 C 在 **104/104** 个信号上复用了 B；**100% 可验证**。

**Speaker script:**

Where are we? All three tracks are built and the pipeline runs end-to-end.

On **data**, we published two real datasets — WETH and WBTC, in- and out-of-sample — about 55,000 block-pinned records each. On the **agent**, a seven-template planner driven by Qwen-2.5-7B plus a deterministic executor. On **verification**, the on-chain ledger contract and the four-level verifier — 486 tests passing.

And the whole pipeline ran on **real data with a real model** and passed **all four levels**. In a full-window replay, the committed config reuses the base config **byte-for-byte on 104 of 104 signals** — so anchoring adds zero signal change, and **100% of signals are fully verifiable**. That answers our core question: a third party *can* verify the signal, and we now measure what that costs.

**中文讲稿：**

进展如何？三条线全部建好，管线端到端跑通。

**数据**上，我们发布了两套真实数据集——WETH 和 WBTC，样本内与样本外——各约 5.5 万条区块钉死记录。**代理**上，Qwen-2.5-7B 驱动的七模板规划器加确定性执行器。**验证**上，链上账本合约与四级验证器——486 个测试通过。

整条管线用**真实数据加真实模型**跑通，并**通过了全部四级验证**。在全窗口回放中，「上链」配置在 **104 个信号中的 104 个**上**逐字节复用了基线配置**——锚定不改变信号，**100% 的信号可被完整验证**。这回答了我们的核心问题：第三方*能*验证这条信号，而代价我们也已开始度量。

---

## Slide 4 — What's Next (≈ 30 s)

**On-slide (layout):**

> **Next steps (final stretch to Nov 29).**
>
> - **Live deployment** on Sepolia — real on-chain commitments, daily signals.
> - **Scale the replay** — LLM-generated signals across IS/OOS (not just the rule baseline).
> - **Write the English report** — turn the measurements into the final analysis.

**中文排版：**

> **下一步（冲向 11 月 29 日的最后一程）。**
>
> - **Sepolia 实盘部署** — 真实链上承诺，每日信号。
> - **规模化回放** — 用 LLM 生成的信号跑样本内/样本外（不只是规则基线）。
> - **撰写英文报告** — 把测量结果整理成最终分析。

**Speaker script:**

The final stretch. We'll **deploy live on Sepolia** for real on-chain commitments and daily signals, **scale the replay** to LLM-generated signals across both windows, and **write the full report**.

Thank you — happy to take questions.

**中文讲稿：**

最后一程。我们会在 **Sepolia 实盘部署**，记录真实链上承诺和每日信号；把回放**扩展到 LLM 生成的信号**；并**写成完整报告**。

谢谢，欢迎提问。

---

## Notes for the speaker

- **Time check:** aim for Slide 1 ≈ 45 s, Slide 2 ≈ 50 s, Slide 3 ≈ 60 s, Slide 4 ≈ 30 s. Rehearse twice against a timer.
- **Avoid detail** (as requested): don't name every module or schema; keep the five-point solution and the four progress bullets.
- **The one number to land:** "100% of signals fully verifiable, with zero quality change from anchoring."
- **If asked** about the leak control (config L): "we inject a deliberately contaminated run and confirm the verifier detects it 100% of the time — that's how we know the verifier isn't vacuous."
- **Backup facts** (not on slides, in case of questions): executor is bit-exact; model = Qwen2.5-7B-Instruct; replay = IS 2023Q4 / OOS 2025Q4; rule-baseline hit rate IS 73.3% / OOS 66.7%.

**中文·演讲者提示：**

- **时间控制：** 第 1 页约 45 秒、第 2 页约 50 秒、第 3 页约 60 秒、第 4 页约 30 秒，对着计时器排练两遍。
- **避免细节：** 不报模块名、schema 名；只保留五点方案和四条进展。
- **要落地的唯一数字：** 「100% 的信号可被完整验证，且锚定不改变信号质量」。
- **被问泄漏对照（配置 L）时：** 「我们注入一条故意被污染的运行，并确认验证器 100% 能检出——这正是我们证明验证器并非空转的方式。」
- **备用事实（不上幻灯片，备答问）：** 执行器逐字节精确；模型为 Qwen2.5-7B-Instruct；回放为样本内 2023Q4 / 样本外 2025Q4；规则基线命中率样本内 73.3% / 样本外 66.7%。
