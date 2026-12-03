# 实现日志 · Track C（合约、验证器与评估）

> 维护人：张沛（Member 3）。最后更新：2026-11-15。
> 本文档记录**已经做出来什么、怎么用、和计划的偏差、还差什么**。
> 计划本身在 `plan.md`，这里只写"实际存在的东西"。
> 建议先读 §1（十分钟看懂你负责的部分），再按 §5 跑一遍。

---

## 1. 你负责的三件事，用一句话说清

| 计划里的任务 | 一句话解释 | 代码在哪 |
|---|---|---|
| **链上锚定合约**（C1–C3） | 把"我用了哪份数据、哪个计划、哪个信号"的四个哈希写进一条链上交易，这样时间由区块时间证明，不由我们口头证明 | `contracts/` |
| **独立验证器**（C4–C7） | 任何第三方只拿链上记录 + 公开数据集 + 公共 RPC，就能分四级检查"这个信号是不是用截止点之前的数据算出来的" | `verifier/` |
| **评估**（C8 + I2/I4/I5） | 统计验证通过率、IS/OOS 差距、gas 与延迟，并做"故意泄漏"的正对照来证明验证器真的能抓错 | `eval/` |

报告里写的 R1（引言）和 R4（实验与结果）在 `report/`。

---

## 2. 当前状态

| 节点 | 内容 | 状态 | 验收 |
|---|---|---|---|
| **C1** | `SignalLedger.sol`（commitSignal / commitTrial / settle / trialIndex） | ✅ 完成 | 26 项行为测试全通过（§3.1） |
| **C2** | Foundry 不变量测试 + fuzz | ✅ 完成 | `forge test` 21/21（11-17 部署前，含 invariant）；本地 solc+EVM 26 条等价断言复跑通过 |
| **C3** | Sepolia 部署脚本 + 验证 + 记录表 | 🟡 **已部署**（11-17，张歆洁代跑，张沛复核链上状态），Etherscan 源码验证未做 | 地址与区块见 `docs/sepolia_deployment.md` |
| **C4** | 事件索引器 | ✅ 完成 | 从 deploy block 起可重建全部事件 |
| **C5** | 验证器 L0–L3 + 失败分类 + JSON 报告 | ✅ 完成 | 正常样本全绿，10 类故障全部精确归因；L0 跨链时间戳修复（§11.2），L1 按类聚合（§11.3） |
| **C6** | 故障注入测试集 | ✅ 完成 | 10/10 代码+层级命中（§3.2） |
| **C7** | 独立复现 harness | ✅ 完成（离线可跑；混合模式已加） | 干净机器复现 + 签字见 `docs/reproduction_report.md` |
| **C8** | 评估框架（命中率、bootstrap CI、DSR、gas/延迟） | ✅ 完成 | 与公式逐项核对，有单测 |
| **I2** | 历史回放实验 | 🟡 全量运行中 | B/C 各 104 信号，IS/OOS 分开；结果进 `eval/results/replay/` |
| **I4** | 泄漏注入实验 E4 | ✅ 真数据完成（§11.4） | 检出率 1.000、误报率 0.000，`eval/results/leakage/injection.json` |
| **I5** | 第三方复现报告 | 🟡 真数据 spot check 已跑通 | `docs/reproduction_report.md` 待填全量与签字 |
| **R1** | 引言 + 研究问题 + 贡献 | 🟡 初稿；口径需改（A 未跑） | `report/R1_intro.md` |
| **R4** | 实验协议 + E1–E4 结果 | 🟡 骨架；等 I2 数字 | `report/R4_results.md` |

**Python 测试：** 我新增 97 条 + 11-17 的 L1 聚合/E4 真数据/跨链 L0 回归，全部通过；合并
歆洁的 submitter 后全量 `pytest` **0 failed**（500+ 条，skip 为 `cast`/`anvil` 与 `xgrammar`
未安装）。全量见 §6。

---

## 3. 我实际做出来的东西

### 3.1 合约（`contracts/`）

```solidity
SignalLedger(minHorizon, maxHorizon, requireCommitBeforeEntry)
  commitSignal(...)  -> trialIndex     // 一次原子提交，11 个参数
  commitTrial(hash)  -> trialIndex     // 记录"试了但没出信号"的试验
  settle(signalId, outcomeHash, dir)   // 只有提交者能调用，horizon 之后，且只能一次
  getCommitment / getTrialCount / isSignalIdUsed / deriveSignalId
```

三个必须知道的设计决定（都在 `contracts/README.md` 里有理由）：

1. **原子提交，不做三段式状态机**（ADR-1）。三段式只是让同一个人发三笔交易，
   不增加任何可验证信息。
2. **`signalId` 不在链上重算**。冻结的 ABI 里没有 `asset` 和 `direction`，而这两个
   都是 `signal_id` 原像的一部分。所以由**验证器**在 L3 用 commitment 自己的字段
   重算并比对；`deriveSignalId` 作为链上参照实现，供测试和第三方比对。
3. **每次 commit 都让 trialIndex +1**。这是 DSR 里那个 `N` 的审计来源；
   `commitTrial` 是为了让"没有产出信号的试验"也能上链，否则 N 只统计成功的。

**本地如何验证的（重要）：** 这台机器上装不了 Foundry（GitHub 被墙），所以我
用 npm 的 `solc 0.8.26` + `@ethereumjs/vm` 起了一个真实 EVM，把合约编译后部署并
跑了 **26 项断言，全部通过**，其中包括：

* 字段存储、事件、trial 自增、按 agent 分别计数；
* 重复 signalId / 零哈希 / `cutoff>=entry` / `entry>=horizonEnd` / horizon 越界 /
  超过 horizon 仍提交 —— 全部被正确拒绝，且断言的是 **revert 原因字符串**；
* `settle` 的三个条件（非提交者 / 未到期 / 重复）；
* live 模式拒绝 `commit > entry`、接受 `commit == entry`；
* **`deriveSignalId` 与 Python 的 5 个 `signal_id` 向量逐字节一致** —— 这条就是
   叶川在 `docs/impl_log.md` §6 B2 里等张沛确认的 **F1 阻塞项**，现在确认完毕。

`forge test` 用的正式测试集在 `contracts/test/SignalLedger.t.sol`（20 个单测 +
1 个 fuzz + 2 个不变量）。我用一个 `forge-std` 桩把它整体编译通过了一遍，
所以语法与类型是验证过的，只差真正跑一次。

### 3.2 验证器（`verifier/`）

四级，逐级给"证明了什么 / 没证明什么"（完整表在 `docs/trust_model.md`）：

| 级别 | 检查 | 失败码示例 |
|---|---|---|
| **L0 时序** | cutoff 块存在且哈希对上、finalized、`cutoff<entry<horizon_end`、`commit<horizon_end`、horizon 在策略区间 | `NOT_FINALIZED`、`BLOCK_ORDER_INVALID` |
| **L1 数据完整性** | 每个文件摘要对上、每个 envelope 在**第二个 provider** 上重取一致、块哈希/时间戳属规范链、没有 envelope 越过 cutoff、`dataset_root` 与链上一致 | `HASH_MISMATCH`、`PIT_VIOLATION`、`PROVIDER_DIVERGENCE`、`DATA_UNAVAILABLE` |
| **L2 管线复现** | `planHash` 对、`codeHash` 是我们手上的执行器、plan 绑定 cutoff、`execute(plan, table, version)` 重算 | `CODE_VERSION_UNKNOWN`、`PIPELINE_REPLAY_FAILED` |
| **L3 信号一致** | `signalId` 可从 commitment 重推导、`signalHash` 对上、所有决策字段与重算一致 | `SIGNAL_MISMATCH` |

**一个我加进去、计划里没写的判断：** L1 发现"第二个 provider 和 envelope 不一致"
时，会回头问第一个 provider。

* 第一个和 envelope 一致 → 报 `PROVIDER_DIVERGENCE`（基础设施问题，不是造假）；
* 两个都和 envelope 不一致 → 报 `HASH_MISMATCH`（真的不对）。

理由：**误判别人造假，比漏判更伤这个项目的论点**（plan.md §G R8 也是这个意思）。

**C 线硬约束的遵守：** 验证器直接 `import agent.executor.execute`，没有重写一份
（计划 §E.3 明确禁止）。`codeHash` 对不上时它**拒绝**重放，而不是拿今天的代码
硬算一个"看起来对"的结果。

### 3.3 评估（`eval/`）

| 模块 | 内容 |
|---|---|
| `eval/stats.py` | 命中率、按天 cluster 的 bootstrap CI、正态分位数（自己实现，不引 SciPy）、DSR |
| `eval/outcomes.py` | forward return；outcome **必须来自独立价格源**，不能来自数据集（否则验证器会替泄漏背书） |
| `eval/verifiability.py` | `V_commit` / `V_partial` / `V_complete` / `V_posthoc` 与漏斗 |
| `eval/leakage.py` | IS−OOS 差距 + 独立重采样的差值的 CI；明确写"这是描述，不是因果" |
| `eval/cost.py` | gas、延迟（块为主、秒为辅）、B vs C 质量差（期望值 0，非 0 就是 bug） |
| `eval/injection.py` | E4：Δ ∈ {0, 3600, 21600, 43200} 块的泄漏注入 |
| `eval/replay.py` | 一条命令把 `runs/replay/<config>/*.json` 变成 `eval/results/replay/{summary.json,table.md}` |

**E4 的实测结果（合成数据）：检测率 1.000，误报率 0.000。** Δ=0 的干净对照没被
误伤，Δ>0 的每一档都精确报 `PIT_VIOLATION`。

---

## 4. 与计划的偏差（都写清理由）

| # | 计划写的 | 实际做的 | 为什么 |
|---|---|---|---|
| 1 | Foundry 0.8.26 + `forge test` | 测试集照写（`contracts/test/*.t.sol`），但本地用 solc+EVM 跑等价断言 | 这台机器与 GitHub 之间 TLS 不通，装不了 Foundry。**代码本身没有妥协**，`forge test` 在任何有 Foundry 的机器上就能跑 |
| 2 | `signal_id` 用 `abi.encode` | 实际是 `abi.encodePacked`（129 字节） | F1 冻结的 Python 实现是 packed；`abi.encode` 会把 `uint8` 补成 32 字节、得出不同结果。已在合约注释与测试里钉死 |
| 3 | 合约内部重算 `signalId` | 改为验证器在 L3 重算 | 冻结 ABI 里没有 `asset`/`direction`；不改 ABI 就在链上算不出来 |
| 4 | `settle` 谁都能调 | 只有提交者能调 | 结果哈希是自报的、且不可逆，任何人都能写就是给别人留了一个永久贴错标签的口子 |
| 5 | L1 只用 `providers[1]` 重取 | 不一致时回问 `providers[0]` 来归因 | 区分"基础设施分歧"与"数据被改"，见 §3.2 |
| 6 | E4 的 Δ 列表 `{0, 3600, 21600, 7200×3}` | `{0, 3600, 21600, 43200}` | 原列表最后两个是同一个数，重复没有信息量 |
| 7 | `V_posthoc(A)` 要报 | 报 `null` + 说明 | 它需要把 A 的自由文本映射回 `SignalPlan`（A8），3 周计划里砍掉了。**不能编一个数** |
| 8 | 验证器可能重建指标表 | 现阶段用 manifest 里的 `metrics_table.json` | 它的摘要进了 `dataset_root`，L1 会校验；但"从原始 envelope 重建再比对"需要 B 线解码器，尚未接入。每份报告都写 `table_source` 说明这一点 |

**另外动了两处别人的文件（都是极小的、必要的）：**

* `schemas/export.py`：`write_text` 加 `newline="\n"`。Windows 上重新导出会写 CRLF，
  让 `tests/test_probe_body.py` 的"schema 是否最新"误报。加上之后跨平台一致。
* `pyproject.toml` / `.gitignore` / `Makefile`：加依赖（`eth-abi`、`httpx`）、
  忽略本地工具目录、加 Track C 的 make 目标。

---

## 5. 怎么跑（你可以直接照抄）

**前置：** Python 3.11。在仓库根目录打开 PowerShell：

```powershell
python -m pip install -e ".[dev]"
```

### 5.1 一条命令看完整效果（推荐先跑这个）

```powershell
python -m verifier.cli demo --out runs/demo
```

它会：造一份自洽的合成数据集 → 跑 L0–L3 → 再以"第三方"身份从 deployment 块重建
账本并复验一遍 → 把 `report.json`、`summary.json`、`reproduction.json` 写进
`runs/demo/`。看到 `verdict: complete` 就对了。**这份数据是合成的**，命令自己会
打印警告，别把数字写进报告。

### 5.2 跑测试

```powershell
python -m pytest -q                       # 全量
python -m pytest tests/test_verifier_faults.py -q   # 只看 10 类故障
```

### 5.3 合约测试（需要 Foundry，可选）

```bash
cd contracts
forge install foundry-rs/forge-std --no-commit
forge test -vv
```

### 5.4 评估（用合成示例数据，只为验证代码能跑通）

```powershell
python scripts/tooling/make_example_records.py
python -m eval.replay --runs eval/results/example/runs --out eval/results/example --synthetic
```

输出里会有一张表；**那是合成数据**，文件里自带 `"synthetic": true` 和一行警告。

### 5.5 重新生成 `signal_id` 向量（改了 `schemas/canon.py` 之后必须跑）

```powershell
python scripts/tooling/gen_signal_id_vectors.py
```

---

## 6. 测试现状

### 6.1 我新增的（88 条）

| 文件 | 条数 | 覆盖 |
|---|---|---|
| `tests/test_verifier_commitment.py` | 9 | 事件签名与 topic0、日志解码、calldata、129 字节原像、`signal_hash` 的浮点禁令 |
| `tests/test_verifier_levels.py` | 15 | 正样本四级全绿、L0 三种违规、L2 拒绝未知 codeHash、manifest 与 table 一致性、路径逃逸、内存 bundle |
| `tests/test_verifier_faults.py` | 15 | 10 类故障逐个断言"代码 + 层级"，另有 3 条断言基础设施类失败**不算检出** |
| `tests/test_verifier_indexer.py` | 7 | 扫描、地址/topic 过滤、重复事件计数不覆盖、JSONL 往返 |
| `tests/test_verifier_cli.py` | 6 | demo / index / verify / reproduce / 失败退出码 / 两条链 |
| `tests/test_contract_vectors.py` | 5 | 向量与 `schemas.canon` 一致、Solidity 库含同样摘要、合约事件字段 |
| `tests/test_eval_stats.py` | 11 | 正态互逆、HOLD 不算 miss、bootstrap 确定性、DSR 随 N 下降 |
| `tests/test_eval.py` | 18 | run-record 校验、outcome、V_* 三个率、IS/OOS 不合并、成本、B vs C 期望 0 |
| `tests/test_eval_injection.py` | 2 | E4 检出率 1.0 / 误报率 0.0 |
| `tests/test_verifier_scale_and_ledger.py` | 9 | L1 抽样（数量、确定性、按 dataset_root 取键、`sampled` 标志）、`build_chain_commit` 与合约 require 一一对应 |
| **合计** | **97 + 11-17 新增** | 全量：**pytest 0 failed**（500+ 条；skip 为 `cast`/`anvil` 与 `xgrammar` 未安装，与 C 线无关） |

### 6.2 已知的两条历史遗留告警

`python -m ruff check .` 在 `tests/test_canon.py`（`B017`）和
`tests/test_metrics_table.py`（`UP038`）有 2 条告警。这是 ruff 升到 0.17 后新规则
触发的、Track A 的既有代码，**不是我这条线引入的**，我没有动它们（改别人的测试
需要他确认）。我的文件 `ruff check` 全通过。

---

## 7. 还差什么（需要你或队友动手）

| # | 事项 | 谁 | 说明 |
|---|---|---|---|
| 1 | **回复叶川：F1 确认** | 你 | 直接回一句"F1 确认，按 `abi.encodePacked`（129 字节）实现，向量已核对"。他 §8.4 里这条一直标着"无进展" |
| 2 | **Sepolia 部署** | 你 | 需要私钥 + 水龙头测试币。按 `docs/sepolia_deployment.md` 跑两条命令，把地址与 deploy block 填进那张表 |
| 3 | **C7 干净机器复现** | 你 | 按 `docs/reproduction.md` 跑一次，把 `docs/reproduction_report.md` §4 的表填完并签字。这是 I5 的验收 |
| 4 | **I2 真实回放** | 等叶川 I1 | I1 每产出一个信号就写一份 `run-record/1.0` JSON 到 `runs/replay/<config>/`；格式见 `eval/records.py` 顶部。数据齐了之后跑 `python -m eval.replay --runs runs/replay --out eval/results/replay`（**不要加 `--synthetic`**） |
| 5 | **R4 换真数字** | 你 | `report/R4_results.md` 里的表格是合成示例，真数据出来后替换，并删掉"SYNTHETIC"标注 |
| 6 | **接 B 线解码器（可选，加分）** | 你 | 把 L2 的 `table_source` 从"manifest 里的表"升级成"从 envelope 重建的表"，`docs/trust_model.md` 里已经写明这是更强但未实现的构造 |

---

## 8. 给队友的两条对接说明

**给叶川（Track A / I1）：**

1. 我确认 F1：`signal_id` 就是
   `keccak256(abi.encodePacked(planHash, datasetRoot, keccak256(asset), uint8 direction, uint256 entryBlock))`，
   共 129 字节。合约侧有 `deriveSignalId`，5 个向量在
   `contracts/test/vectors/`，Python 与 Solidity 逐字节一致。
2. 真正上链时请用 `verifier.commitment.commit_signal_calldata(...)` 生成 calldata，
   不要自己拼 ABI；`signal_hash` 也用 `verifier.commitment.signal_hash(record)`，
   它已经定义成"排除 confidence/evidence/timestamp"的形式，跟验证器完全一致。
3. I1 写 run 记录时，字段照 `eval/records.py` 的 `SignalOutcome`
   （`schema_version = "run-record/1.0"`），`forward_return` 用十进制字符串，不要 float。

**给张歆洁（Track B）：**

1. 发布 manifest 时，请把 `artifacts/metrics_table.json` **也列进 `files[]`**。
   验证器靠这个把指标表纳入 `dataset_root`；不列进去的话 L2 重放就没有被承诺的输入。
2. 第三方复现时用的是第二个 provider 重取 envelope。如果 B 线抓取时对返回值做过
   任何重编码（例如把 hex 大小写规范化），请告诉我 —— 那会让 L1 误报
   `PROVIDER_DIVERGENCE`/`HASH_MISMATCH`。
3. `docs/data_dictionary.md` 里 `borrow_rate` 的单位（ray→fraction，1e27）与 A2 的
   标度必须一致，这条在叶川 §8.3 里还标着待联调。

---

## 9. 文件清单（我新增的）

```
contracts/
  foundry.toml  README.md
  src/SignalLedger.sol
  test/SignalLedger.t.sol
  test/vectors/signal_id.json          # 生成物
  test/vectors/SignalIdVectors.sol     # 生成物
  script/Deploy.s.sol
verifier/
  __init__.py  errors.py  types.py  commitment.py  chain.py  store.py
  artifacts.py  levels.py  verify.py  report.py  indexer.py  reproduce.py
  ledger.py  faults.py  demo.py  cli.py
eval/
  __init__.py  records.py  stats.py  outcomes.py  verifiability.py
  leakage.py  cost.py  injection.py  replay.py
  results/README.md  results/example/…（合成示例）
scripts/
  gen_signal_id_vectors.py  make_example_records.py
tests/
  test_verifier_commitment.py  test_verifier_levels.py  test_verifier_faults.py
  test_verifier_indexer.py  test_verifier_cli.py  test_contract_vectors.py
  test_verifier_scale_and_ledger.py
  test_eval_stats.py  test_eval.py  test_eval_injection.py
docs/
  trust_model.md  reproduction.md  reproduction_report.md
  sepolia_deployment.md  track_c_handover.md（本文）
report/
  R1_intro.md  R4_results.md
README.md（仓库总览，新增）
```

---

## 10. 队友两条消息带来的改动（2026-11-15 追加）

### 10.1 歆洁"每个窗口 5.5 万条记录"——这条改变了 L1 的实现

原来 L1 的做法是"每条 envelope 都在第二个 provider 上重取"。5.5 万条 × 2 个 provider
× 每条信号，等于每条信号要跑几小时 RPC，I2 根本跑不完。**已改：**

* 新增 `VerifyConfig.max_envelopes`（命令行 `--max-envelopes N`）。
  `0` = 全部（默认，唯一能给出"证明"的档位），`N>0` = 抽样。
* 抽样键是 `sha256(dataset_root, path)` 排序取前 N —— **可复现**，而且
  **operator 不能决定哪些被抽到**（键里含已上链的 root）。
* 每份报告新增 `integrity` 段：`files_checked`、`envelopes_total`、
  `envelopes_checked`、`sampled`；文本报告里会打印
  `4/4 envelopes re-fetched (all)` 或 `... (SAMPLED: L1 is probabilistic)`。
* 文件摘要仍然**全查**（本地读取，便宜）；只有 RPC 重取被抽样。
* 跨信号共享一个 block-header 缓存（`verify(..., cache=...)`），同高度不重复请求。

**必须在报告里写的话：** 抽样通过是概率性的，不是证明。`docs/trust_model.md` 已加
一段，R4 的 E1 表也要在 `V_partial` 旁边写抽样规模。

### 10.2 叶川要的"锚定回执格式"确认——补上缺的那一环

`AnchorReceipt`（A 线）只有 4 个哈希字段，而 `commitSignal` 要 11 个参数。
**C 线的答复是：**

1. **链上回执就是 `SignalCommitted` 事件本身**，不需要新的数据结构。离线回执只需
   `mode="chain"` + `commit_block` + 区块头时间戳；其余字段都能从事件里恢复
   （事件按 `signal_id` 索引）。这条已写进 `verifier/ledger.py` 顶部。
2. 新增 `verifier/ledger.py`：
   * `build_chain_commit(record, manifest=..., code_hash=..., horizon_end_block=..., manifest_uri=...)`
     → 11 个参数，**并且把合约的每一条 require 在链下先查一遍**
     （cutoff<entry、entry<horizon_end、dataset_root/dataset_id/cutoff 一致、code_hash 格式）；
   * `.calldata()` → 可直接发交易的字节；`.as_event()` → 事件 payload；
   * `LedgerSubmitter` 协议：真钱包和测试里的假提交器可以互换。
3. **`ExecutionResult` 确认**：C5 就是按 A6 的说明实现的 —— 拿 `ExecutionResult`
   逐字段比对（`status/direction/confidence/evidence/cutoff_block/plan_hash`），
   `ExecutorError` 映射成 `PIPELINE_REPLAY_FAILED`（不是 HOLD），`signal_id` 用
   `build_signal_record` 而不是自己重算。

**给叶川的一句话回复**（可直接发）：

> C 线三条都确认了。①ABI 按 plan.md §C.5 原样实现，另加 `deriveSignalId` 供比对；
> 注意 `signal_id` 是 `abi.encodePacked`（129 字节），不是 `abi.encode`。
> ②回执不用改结构：链上回执就是 `SignalCommitted` 事件，离线回执加 `mode="chain"`+
> `commit_block`+时间戳即可。③`ExecutionResult` 按你 §5.6 的说明实现，已验证。
> I1 组装 `commitSignal` 参数请直接调 `verifier.ledger.build_chain_commit()`，别自己拼。

### 10.3 歆洁 merge 到 main 之前必须先定的一件事

她的 manifest 生成器（B3）只哈希传进来的 `files[]`，所以问题不在她，而在**组装**：

* `files[]` **必须包含** `artifacts/metrics_table.json`。否则我的 L2 没有
  "被承诺的输入"，会报 `MISSING_MANIFEST`，而且这个错误看起来像她的数据有问题。
* 发布（B7）时要带上这个文件本体，不然第三方拿到了 root 却取不到内容。
* 顺便提醒她 `borrow_rate` 的标度要跟 A2 对齐（1e27 ray → fraction）：这条**我的
  验证器查不出来**（定义错了照样能复现），只能靠人核对，已经写进 `trust_model.md`。

### 10.4 这三条对"还差什么"的更新

§7 那张表新增两行：

| # | 事项 | 谁 | 说明 |
|---|---|---|---|
| 7 | 确认 `files[]` 含 metrics table | 你 ↔ 歆洁 | 在她 merge 之后、I2 之前必须确认；用 `python -c "import json;print([f['path'] for f in json.load(open('.../manifest.json'))['files'] if 'metrics' in f['path']])"` 查 |
| 8 | I2 跑之前定抽样规模 | 你 | `--max-envelopes` 选多少要写进 R4；建议先算一次全量要多久（55k × 2 次 RPC）再决定 |

---

## 11. 2026-11-17 更新：C3 复核、跨链修复、I2/I4/I5 落地

这一节记的是 11-17 一天里做掉的事，逐条对应 `docs/remaining_todo.md` 里张沛的行。

### 11.1 C3 部署：已由张歆洁代跑，我复核了链上状态

她按 `docs/sepolia_deployment.md` 把两份 `SignalLedger` 部署到 Sepolia
（分支 `xinjie/sepolia-deploy`，说明见 `docs/sepolia_handoff.md`），我没有改合约源码。
我另用 `https://ethereum-sepolia-rpc.publicnode.com`（head `12,154,681`）在**不接触部署
私钥**的情况下读回：

| | live ledger | replay ledger |
|---|---|---|
| address | `0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17` | `0x0302a0224F9347EBc88124453a80EB7898B3aC93` |
| deploy block | `12153590` | `12153592` |
| `minHorizon` / `maxHorizon` | 100 / 216000 | 100 / 216000 |
| `requireCommitBeforeEntry` | `true` | `false` |
| code size | 4107 B | 4107 B |

C2 也随之销项：她在部署前跑过 `forge test`，21/21（含 invariant）。这台机器仍没有
Foundry，但我这边保留的 solc 0.8.26 + `@ethereumjs/vm` 等价断言（26 条）也复跑通过。

### 11.2 跨链区块号 bug：确认属实，已修（歆洁 §7 提的那条）

她指出的四处比较里，真正会让**真实承诺**过不了验证器的是 L0 的两条。修法：

* `l0.finalized`：两条链不同（`data_chain_id != settlement.chain_id`）时，把
  `finality_depth` 个块按 12 s/块换算成秒，比较两个块的**时间戳**；同链仍按块高比较。
* `l0.commit_before_horizon`：跨链时比较"承诺时间戳 − cutoff 时间戳"与
  `(horizon_end − cutoff) × 12 s`；同链仍按块高比较。
* 每条 check 的 detail 写明是 `cross-chain` 还是块高模式，报告里能区分"块证明"与
  "时间上界"。
* 合约里的 `COMMITTED_AFTER_ENTRY` / `COMMITTED_AFTER_HORIZON_END` 跨链时确实恒真：
  冻结 ABI 不带主网时间戳，改不了；已写进 `docs/trust_model.md` 的信任假设，并注明
  强 claim 由提交器在发送前用主网 head 检查、把 head 记进回执（她的
  `verifier/submitter.py` 已经这么做）。

同时修掉 demo 的两处时间不自洽：`CUTOFF_TIMESTAMP` 与它注释里的 2026-10-01 差 9.33 天，
以及 settlement 链额外 +1,000,000 s 的偏移。现在两条链共用 UTC 时钟，跨链检查才有意义。

### 11.3 L1 报告聚合

`remaining_todo.md` §6 第 5 条（每条 envelope 两条 check）已修：L1 现在按**失败类别**
聚合，成功折叠成一条 `l1.envelopes_verified`，失败保留"类别 + 计数 + 最多 3 个例子"。
2,894 个 envelope 的信号从 ~5,800 行降到 5 行；55k 的窗口不会再产出 11 万行。
计数仍进 `integrity.*`，失败类别仍决定 verdict（有回归测试）。

### 11.4 I4（E4）：真数据正对照

`eval/injection.py` 新增 `run_real_injection`：拿一份**已承诺的回放 bundle**，从 B7
公开数据集里取一条真实的、cutoff 之后 `Δ` 块的 `eth_call`，把它加进 `files[]`，
重算 manifest root、signal_id、signal_hash 和 commitment，让**时间线成为唯一缺陷**，
再交给真验证器。结果写在 `eval/results/leakage/injection.json`（`synthetic: false`）：
Δ ∈ {3,600, 21,600, 43,200} 三档全部 `PIT_VIOLATION`，Δ=0 对照 `complete`，
检出率 1.000、误报率 0.000。

### 11.5 I5 / C7：混合模式 + 真双 provider spot check

* `verifier.cli` 新增 `--settlement-recording`：settlement 用录像（回放承诺不在
  Sepolia），data 链走**两个真实主网 RPC**。
* `verifier.reproduce` 支持 `bundle-index.json`（`signal_id → 目录`），因为 I1 的
  bundle 目录按 run_id 命名；索引路径只能落在发布根目录内。
* 新增 `scripts/tooling/c7_prepare.py`：把一次 I1 回放变成第三方输入（`events.jsonl` +
  `settlement-recording.json` + bundle index），并在 `meta.json` 里写明
  "settlement 是 replay 模式，不能支撑 commit<=entry"。
* 实测（1 个信号、8 个 envelope）：`V_complete=1.000`，L0–L3 全绿，
  `data-a=blastapi`、`data-b=dRPC`（两家不同 provider），报告标 `sampled: true`。
* **干净环境 spot check（I5，11-17 22:0x 完成）**：fresh clone（`82dd314`）+ 新 venv，
  12 个信号（IS/OOS 各 6，stride 8 均匀取），每信号 16/2,894 envelope，
  data-a=Flashbots（块头）、data-b=dRPC（重取），**12/12 `complete`、`V_complete=1.000`、
  失败直方图为空、9.1 分钟**。聚合结果 `eval/results/reproduction/summary.json`，
  完整报告与限制见 `docs/reproduction_report.md`。
* 一个**基础设施限制**要写进报告：blastapi 不支持归档高度的 `eth_getLogs`（HTTP 400），
  flashbots 白名单里没有 `eth_call`/`eth_getLogs`，所以最终配置是
  "Flashbots 查块头、dRPC 重取载荷"——两家不同 operator，但载荷重取仍是 dRPC
  （与抓取同一 family）。报告必须写清这一点，不能笼统说"双 provider 全查"。

### 11.6 可移植性：干净机器上两条 test 失败的原因

`pydantic` 2.9 导出的 JSON Schema 与仓库里冻结的字节不同（多/少 `enum`、
`additionalProperties`），2.7–2.9 都会让 `test_exported_schemas_are_up_to_date` 误报；
另外 `core.autocrlf=true` 的 Windows checkout 会写 CRLF，字节比较同样误报。修法：
`pyproject.toml` 把下界提到 `pydantic>=2.11`（2.11+ 逐字节复现冻结文件），
新增 `.gitattributes` 强制 LF。这两条是干净机器复现（C7）能一次通过的前提。

### 11.7 review 结论（歆洁的 submitter）

`verifier/submitter.py` 的设计我认可：私钥只进 `cast`、从事件里读 `trialIndex`（不是
本地计数）、先核对合约的 `requireCommitBeforeEntry` 再发、发送前用主网 head 检查
`commit <= entry` 并把两个 head 记进回执。两条备注（不阻塞）：

1. `check_entry_pending` 用了 `JsonRpcChain._rpc`（私有方法）；建议 `chain.py` 暴露一个
   `block_number()`，语义更清楚。
2. `scripts/live/commit_live.py` 的 `DEFAULT_CAST` 指向 `.venv/foundry/bin/cast`；
   换机器时要么装 Foundry，要么传 `--cast`。

### 11.8 还差什么（2026-11-28 更新）

| # | 事项 | 谁 | 状态 |
|---|---|---|---|
| 1 | I2 全量回放（B/C 各 104，IS/OOS 分开） | 张沛 | ✅ 11-17 完成：`eval/results/replay/`，C 的 `V_complete=1.000` |
| 2 | R4 填真数字、R1 改口径（A 未跑） | 张沛 | ✅ 11-17 填 I2/E4；11-28 补 I3 实盘（34 信号、gas 中位 1,034,185、提前 entry 336–475 块） |
| 3 | 首笔真实承诺冒烟 | 张歆洁 | ✅ 11-18 完成；I3 到 11-26 共 34 个，全部 `complete` |
| 4 | Etherscan 源码验证 | 张沛 | ✅ 11-28 完成：标准 JSON 提交后两份合约均 verified（源码 11,121 字符，solc 0.8.26）；Sourcify `exact_match`、Blockscout `Pass - Verified`。见 `sepolia_deployment.md` *Source verification* |
| 5 | C10 Dashboard / L2 从 envelope 重建指标表 / I6 | 张沛 | ⬜ 可砍的加分项，未做；报告已写 not attempted |
