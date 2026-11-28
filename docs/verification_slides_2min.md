# ④ 验证部分 · 2 分钟（张沛）

> 位置：① 问题+总览 → ② 数据（张歆洁）→ ③ Agent（叶川）→ **④ 验证（张沛）** → ⑤ 收尾。
> 两张幻灯片，约 2 分钟；英文口播 + 中文说明。所有数字来自 `eval/results/`、
> `docs/reproduction_report.md`、`report/R3_trust_model.md` §3.4。

---

## Slide 4A — 四级验证：一个外人能查到什么

**On-slide（英文，建议直接放）**

> **L0 Timeline** — cutoff block exists, hash matches, finalized; `cutoff < entry < horizon`
>
> **L1 Data** — every file digest + every envelope re-fetched on a *second* provider; nothing read past the cutoff
>
> **L2 Replay** — committed `planHash` + known `codeHash`; `execute(plan, table)` reproduces the decision
>
> **L3 Record** — `signalId` re-derived from the commitment; `signalHash` matches
>
> **Result: 104 replay + 34 live signals → `V_complete = 1.000`, 0 failures**

**中文说明（给自己看的）**

- 四关是**逐级递进**的：L0 过不了就不做 L1，L1 过不了就不做 L2，所以漏斗的每一级都是"证据走到哪"。
- L0 只用链上块头，L1 只用公开数据和第二个 RPC，L2/L3 只用 bundle 里的 `plan.json`/`table.json`/`signal.json`。
- 数字：回放 104 个 LLM 信号、实盘 34 个真实承诺，全部 `complete`；失败直方图为空。

**Script（约 45 秒）**

> Verification is four checks, each answering a narrower question than the last.
> L0 checks the timeline: the cutoff block exists, its hash matches, and it was final
> before the commitment. L1 checks the data: every file digest, every RPC answer
> re-fetched from a second provider, and no answer read past the cutoff. L2 replays the
> signal: the committed plan plus a known executor must reproduce the decision. L3
> checks the record itself. On 104 replay signals and 34 live commitments, all four
> levels pass — `V_complete = 1.000`, zero failures.

---

## Slide 4B — 它证明什么，不证明什么

**On-slide**

> **Proves** — the bytes existed before the block · the dataset is the chain's history at that height · the signal is the deterministic output of the stated plan · the record was not swapped
>
> **Does not prove** — strategy quality · profitability · freedom from p-hacking · that the reasoning is sound · that the weights contain no memory
>
> **Positive control (E4)** — inject a real after-cutoff envelope: **100% caught**, **0 false positives** on the clean control

**中文说明**

- 这一页是**边界**，也是老师最关心的"你们到底证明了什么"。一句话：我们证明的是**输入及时 + 可重放**，不是**策略好**。
- E4 是唯一能证明"验证器不是摆设"的实验：从真 bundle 里塞一条真实读到的 cutoff 之后 envelope，重算 manifest/signal/commitment，让时间线成为唯一缺陷；Δ=3,600/21,600/43,200 三档全部 `PIT_VIOLATION`，Δ=0 对照 `complete`。
- 跨链细节只放在 backup：Sepolia 高度 ~12.1M、主网 ~26.4M，不能比块高，所以 L0 比时间戳（768 s finality、12 s/块）；实盘承诺提前 entry 336–475 块。

**Script（约 60 秒）**

> What does that prove? Four things: the bytes existed before the block, the dataset is
> the chain's history at that height, the signal is the deterministic output of the
> stated plan, and the published record was not swapped afterwards. What it does not
> prove is equally important: it is not evidence of strategy quality, profitability or
> freedom from p-hacking, and it says nothing about whether the model's weights contain
> the future. A verifier that has only seen clean inputs is untested, so we built a
> positive control: a real bundle with one real envelope read after its cutoff, fully
> committed. The verifier catches it at L1 in every injected window, and the clean
> control stays `complete`. That is the causal evidence in this project.

---

## 备用事实（答问）

| 问题 | 答 |
|---|---|
| 验证器凭什么算"独立"？ | L1 在**第二个 provider** 上重取每条 envelope；回放用内存录像（标 `same_capture=true`），C7 用 Flashbots 块头 + dRPC 重取（标 `provider` 名与 `sampled`） |
| L1 抽样多少？ | 回放 `max_envelopes=0`：2,894/2,894 全取；I5 独立复现 16/2,894（`sampled: true`，概率性结论）；文件摘要永远全查 |
| 实盘真的"承诺先于 entry"吗？ | 是。34 个承诺发送前读主网 head，最小提前 **336 块**、中位 **475 块**；cutoff→承诺中位 **3,895 s**（L0 要求 ≥768 s） |
| 跨链怎么比？ | 高度不可比（Sepolia ~12.1M vs 主网 ~26.4M），L0 比块时间戳，`finality_depth=64 × 12 s`；合约的 `COMMITTED_AFTER_ENTRY` 跨链恒真，由提交器发送前用主网 head 检查并记进回执 |
| 验证要花多少钱？ | Sepolia 上 0；每信号 gas 中位 **1,034,185**（34 个真实承诺，总 35,259,946），主网只是代理成本，不是现金 |
| 有失败过吗？ | 没有完整性失败；34 个实盘共 **18 次重跑**，全是基础设施（dRPC 408、GitHub raw 503/缺文件、本机连接被拒），没有一次 digest/replay/binding 不一致 |
| 为什么 L1 通过不等于数据被用了？ | 承诺只能证明字节存在且可重取；"agent 真的读了它"不在审计面内，写在 `docs/trust_model.md` |
| 为什么不能证明策略好？ | 完整性 ≠ 质量（改进方向 1）：每份报告头都打印这句话；质量由 R4 的效应量/CI/regime 回答 |
| 最弱的一环？ | 同链/跨链的时间比较依赖链上时间戳；manifest 本身不在链上（只有 root）；模型权重不在审计面内 |
| 合约源码能看吗？ | 能：Etherscan 两份均已 verified（2026-11-28），Sourcify `exact_match`、Blockscout `Pass - Verified`；见 `docs/sepolia_deployment.md` *Source verification* |
| 一句话总结 | 我们把"输入及时 + 可重放"变成第三方可查的；不把"策略好"混进这个 claim。 |
