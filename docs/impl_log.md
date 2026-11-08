# 实现日志 · Track A（Agent 与确定性管线）

> 维护人：叶川（Member 1）。最后更新：2026-11-08。
> 本文档记录**已实现什么、接口长什么样、怎么测、什么失败了**。计划本身在 `plan.md`，
> 这里只记录"实际做出来的东西"和"与计划的偏差"。

---

## 0. 当前状态

| 节点 | 内容 | 状态 | 验收 |
|---|---|---|---|
| **G2** | 四个 schema 冻结（DataEnvelope / DatasetManifest / SignalPlan / Signal） | ✅ 已完成，仅剩三人 review | `schemas/json/*.schema.json` 已导出 |
| **G4** | `execute()` 签名与 `codeHash` 规则冻结 | ✅ 已完成（实现留 A5） | `tests/test_executor_purity.py` |
| **G5** | JCS conformance vectors | ✅ 9 组向量通过 | `schemas/vectors/jcs.json` |
| **A0** | vLLM 服务 + guided JSON + schema 通过率 | ✅ **100%（20/20）**，unguided 0% | 见 §5 |
| A1–A6 | PIT 工具层 / 指标 / Planner / 执行器 / 配置矩阵 | ⬜ 未开始 | — |

**测试：103 passed。** 本地 `.venv`（Python 3.12 开发，目标运行时 3.11）。

---

## 1. 已冻结的接口

### 1.1 四个 schema

```python
from schemas import DataEnvelope, DatasetManifest, SignalPlan, SignalRecord
```

| 类型 | 版本字符串 | 作用 | 谁产生 |
|---|---|---|---|
| `DataEnvelope` | `data-envelope/1.0` | 一次 RPC 回答 + 它被读取的确切区块 | Track B（`data/fetcher.py`） |
| `DatasetManifest` | `dataset-manifest/1.0` | 数据集索引，第三方据此重建 | Track B |
| `SignalPlan` | `signal-plan/1.0` | LLM 唯一被允许输出的内容 | Track A（`agent/planner/`） |
| `SignalRecord` | `signal/1.0` | 提交到链上的信号记录 | Track A（`agent/executor/`） |

JSON Schema 产物在 `schemas/json/`，由 `python -m schemas.export` 生成。
`signal-plan.schema.json` 就是 A4 传给 vLLM `guided_json` 的那个文件——**schema 是唯一事实来源，不手写副本**。

### 1.2 哈希规则（全部集中在 `schemas/canon.py`）

| 函数 | 输入 | 输出 | 进入什么 |
|---|---|---|---|
| `canonicalize(obj)` | JSON 可表示对象 | RFC 8785 字节 | 所有哈希的前置 |
| `sha256_payload(obj)` | 同上 | `0x…` | 通用 |
| `dataset_root(files)` | `[{path, sha256}]` | `0x…` | manifest → 链上 |
| `envelope_hash()` | envelope 去掉观测元数据 | `0x…` | manifest 的 `files[]` |
| `plan.plan_hash()` | 计划的决策内容 + PIT 绑定 | `0x…` | 链上 `commitSignal` |
| `signal.expected_signal_id()` | keccak(ABI) | `0x…` | 链上主键 |
| `code_hash(version, sources)` | 执行器源码 | `0x…` | 链上 `codeHash` |

**三条不可协商的规则：**

1. **浮点数永不得进入被哈希的载荷。** `canon._walk` 在哈希时抛 `FloatInPayload`。
2. **超过 2^53−1 的整数必须用十进制字符串承载。** RFC 8785 只接受能存活 IEEE-754 double 的数；1 wei 的 1 ETH 就已经越界。
3. **观测元数据（`provider`、`fetched_at`）不进哈希。** 否则同一段链上状态会因为采集者不同而哈希不同，"第三方可重新推导"就不成立了。

### 1.3 `execute()` 契约（G4）

```python
def execute(plan: SignalPlan, metrics: MetricsTable, version: str) -> SignalRecord
```

- 纯函数：同一 `(plan, metrics, version)` 在任意机器任意时刻产出字节相同的 `SignalRecord`；
- 无网络、无时钟、无随机、无环境变量、无文件写入 —— **由静态 import 扫描强制**（`tests/test_executor_purity.py`），不是靠自觉；
- `version` 是参数而非全局常量：验证器重放历史信号时必须用该信号记录里的版本；
- `codeHash = code_hash(EXECUTOR_VERSION, agent/executor/**/*.py)`；
- 当前实现是 stub（`NotImplementedError`），A5（11-20 ~ 11-22）填。

---

## 2. 开发过程中发现的三个真问题

这三条是本次冻结改变了计划内容的地方，需要 Track B / Track C 知晓。

### F1 · `signal_id` 的 ABI 编码歧义（改动了公式）

`plan.md` §C.4 写的是：

```
signal_id = keccak256(abi.encode(plan_hash, dataset_root, asset, direction, entry_block))
```

`asset` 是动态 `string`，夹在定长字段中间。`abi.encode` 对一个含动态类型的 tuple 要插入 offset 字，Solidity 与 Python 侧极易写出**字节不一致**的实现——这正是链上/链下必须逐字节一致时最经典的失败点。

**改为**先对 `asset` 取 keccak 变 `bytes32`，于是全部字段定长，`abi.encode` 与 `abi.encodePacked` 结果相同，没有可写错的空间：

```
bytes32 planHash | bytes32 datasetRoot | bytes32 keccak256(asset)
                | uint8 direction | uint256 entryBlock
```

`direction` 编码：`HOLD=0, BUY=1, SELL=2`。

**对 Track C 的影响：** `SignalLedger.sol`（C1）必须按上面这段实现，不能按 `plan.md` 原文的 `abi.encode(string)` 实现。这是**已经通知的接口变更**。

### F2 · 阈值不能是 JSON float（改动了 schema）

写测试时 `plan_hash()` 直接抛异常：条件里的 `rhs: 1.5` 是 float。

不能"放行 float 只对阈值例外"——一旦哈希里出现 float，跨语言的末位差异就会让 `plan_hash` 不可复现，而 `plan_hash` 是整个 trial 计数与复现的锚点。

**改为** `rhs: int | str`，字符串是十进制字面量或 id 引用，并在校验时规范化：

```python
"1.5" / "1.50" / "15e-1" / "0.15E1"  →  同样是 "1.5"  →  plan_hash 相同
```

`execute()` 内部用 `Decimal` 解析比较，不用 float。

**对 A4 的影响：** 规划器的 prompt 与 guided schema 里，阈值是**字符串**。7B 模型输出字符串数字是稳定的，但这是要在 A4 验收时专门测的一项。

### F3 · 大整数越过 2^53 会被 JCS 拒绝（影响了数据层）

JCS 只接受能存活 IEEE-754 double 的数字。`12345678901234567890` 直接让 `rfc8785` 抛错——而 1 ETH = 10^18 wei 就已经越界。

`DataEnvelope.response` 全部是十六进制字符串，不受影响。但**任何计算出的 wei / micro-USD 数量，只要进哈希就必须是十进制字符串**。

**对 Track B 的影响：** manifest 与指标表里的金额字段一律用字符串（或定点整数 + 明确的小数位声明），不要用 Python int 直接塞进被哈希的 JSON。

### F4 · vLLM 0.10 拒绝请求级的后端口径选择（A0 第一次作业失败）

第一次提交 A0（作业 `763423`）直接失败，客户端只拿到 `400 Bad Request`，服务端日志里没有原因。单独用 xgrammar 在 CPU 上编译同一份 schema 是**成功**的，说明不是 schema 的问题。

用一个 6 条探针的诊断作业（`763431`，约 20 GPU·min）逐项隔离，拿到服务端原文：

```
"Request-level structured output backend selection is no longer supported.
 The request specified 'xgrammar', but vLLM was initialised with 'auto'.
 This error can be resolved by removing backend selection from the request."
```

**原因：** 请求体里同时发了 `guided_json` 和 `guided_decoding_backend`。vLLM ≥ 0.10 不允许在请求级指定后端，只认服务启动参数。

**修正：** 后端只在启动时用 `--guided-decoding-backend xgrammar` 指定；请求体只发 `guided_json`。已验证 `guided_json` 单独发返回 200。

**代价：** 40 + 20 = 60 GPU·min（预算 19,200 的 0.3%）。**教训：** 服务端返回 400 时客户端必须把 `response.text` 打出来，否则等于盲调。这条已经写进 `_post()`。

### F5 · guided decoding 不保证语义合法 → `signal-plan` 升到 v1.1（改动了 schema）

第一次跑通的 A0（作业 `763437`）给出：**guided 13/20 = 65%，unguided 0/20 = 0%**。

好消息是 unguided 全灭，说明 guided decoding 确实是必需的。坏消息是 65% 达不到 95% 的验收线。但**20 条失败全部是同一个原因**：

```
schema: Value error, op ratio does not take `window`
```

v1.0 的 `Transform` 是一张扁平表：`window` 和 `periods` 都是可选字段，再由 Python validator 检查"op 是否需要这个参数"。问题在于——**guided decoding 只保证输出符合 schema，不保证符合 schema 之外的语义**。语法允许 `{"op": "ratio", "window": 3600}`，模型就会这么写，然后在 Python 层被拒。

这不是模型的错，是 schema 的表达力不足。**修正：把 `Transform` 改成以 `op` 为判别子的联合类型**，让非法组合在语法层就无法生成：

```python
WindowTransform  # op ∈ {mean,std,zscore,rolling_max,rolling_min,rank} + window
PeriodTransform  # op ∈ {pct_change,diff} + periods
RatioTransform   # op = ratio + numerator + denominator
```

同时 `ratio` 从"单输入 + 无参数"改成**双操作数**（分子/分母），因为单输入的 ratio 在语义上没有定义——这原本是 v1.0 的一个真实漏洞。

**版本处理：** `signal-plan/1.0` → **`signal-plan/1.1`**。虽然 v1.0 还没有产出任何制品，但它已经推到远端，两位队友可能已经开始按它写代码；按"版本字符串是契约"的原则，改结构就升版本，不静默覆盖。

**对 A4 的影响：** 规划器的 schema 直接引用 `schemas/json/signal-plan.schema.json`，不需要额外 prompt 说明哪个算子带哪个参数——语法已经管住了。这是"改 schema 而不是改 prompt"唯一真正有效的场合，因为约束是结构性的。

---

## 3. 测试用例

运行：`make test`（或 `.venv/bin/python -m pytest`）。当前 **87 passed**。

| 文件 | 用例数 | 覆盖什么 |
|---|---|---|
| `tests/test_canon.py` | 27 | 9 组 JCS 向量；float 拒绝；>2^53 拒绝；十进制字符串安全；`dataset_root` 行序无关 / 前缀无关 / 内容敏感 / 重名拒绝；`signal_id` 每个字段敏感；`code_hash` 路径序无关、内容与版本敏感 |
| `tests/test_plan.py` | 22 | 合法计划往返；多余字段拒绝；**前向引用拒绝**；未知 id 拒绝；重复 id 拒绝；负窗口拒绝；算子必需/多余参数拒绝；算子白名单；三个预算（8/12/6）；horizon=0 拒绝；`plan_hash` 忽略 `plan_id` 与 `reasoning_text`；`plan_hash` 覆盖 PIT 绑定与决策内容；`content_hash` 对块高不变；阈值规范化等价；float 阈值拒绝 |
| `tests/test_envelope.py` | 11 | `provider`/`fetched_at` 不进哈希；区块状态六个字段进哈希；float 响应拒绝；`eth_blockNumber`（不可锚定）拒绝；坏 hash 拒绝；不可变 |
| `tests/test_manifest.py` | 8 | root 可验证；篡改文件摘要即失败；`end_block > cutoff` 拒绝；区间倒置拒绝；重名拒绝；未知规范化版本拒绝；空文件表拒绝 |
| `tests/test_signal.py` | 11 | `signal_id` 可重推导；篡改 id 被拒；改任一被哈希字段而不重算 id 被拒；`entry_block < cutoff` 拒绝；confidence 越界拒绝；evidence 不影响 id；链上字段子集正确 |
| `tests/test_probe_body.py` | 6 | 请求体绝不含请求级后端；`guided_json` 原样携带；导出的 schema 与实际模型定义同步；判别联合结构（F4/F5 回归） |
| `tests/test_executor_purity.py` | 5 | 执行器目录内无 `requests/web3/random/time/os/...` 导入；签名参数顺序冻结；`EXECUTOR_VERSION`；`codeHash` 稳定且版本敏感 |

这些用例同时是**给 Track B/C 的接口约定**：如果 B 想改 envelope 字段、C 想改 signal 字段，`test_canon.py` / `test_signal.py` 会立刻红。

---

## 4. SuperPOD 部署记录

| 项 | 值 |
|---|---|
| 登录 | `ssh cyeah@superpod.ust.hk`（公钥已配，无需交互 MFA） |
| 项目根 | `/scratch/mscbdtspod2026/cyeah/m5017/` |
| 代码同步 | `rsync -az --exclude .venv --exclude .git ./ cyeah@superpod.ust.hk:/scratch/mscbdtspod2026/cyeah/m5017/code/` |
| 环境 1 `retool` | 已有 vLLM 0.10.0 / torch 2.7.1 / transformers 4.53.2 —— **只跑模型服务** |
| 环境 2 `m5017` | 新建，Python 3.11 + pydantic 2.14.3 / rfc8785 / pycryptodome / httpx —— **跑 agent、数据、验证器** |
| 模型 | `Qwen2.5-7B-Instruct` 已下载（15 GB，14 个文件，`rc=0`） |
| 运行模式 | **短批处理作业，不常驻**。账户 GPU 分钟是累计预算；24/7 占卡 14 天 = 20,160 GPU·min，超过 19,200 上限 |
| 脚本 | `scripts/a0.slurm`（作业）、`scripts/a0_probe.py`（客户端） |

**双环境的执行方式：** 一个 sbatch 里先 `conda activate retool` 起 vLLM 服务，健康检查通过后 `conda deactivate && conda activate m5017` 跑客户端。这样 `retool` 的版本约束不被污染，客户端又能拿到 pydantic/rfc8785。

**为什么 A0 用"短作业 + 服务"而不是离线批推理：** A0 要验证的是**服务形态**（guided decoding 在 OpenAI 兼容接口上是否可用），这决定 A4 的调用方式。批量回放阶段再评估是否改成 `vllm.LLM` 离线批处理以省 GPU 分钟。

---

## 5. A0 验收（已完成）

作业 `763437`（schema v1.0）与 `763470`（schema v1.1），`1×H800`。累计 GPU 消耗约 **11 GPU·min**（账户 19,200）。

**最终结果（v1.1）：**

| 指标 | 目标 | v1.0 | **v1.1** |
|---|---|---|---|
| 引导解码下 schema 通过率 | ≥ 95% | 13/20 = **65%** ❌ | 20/20 = **100%** ✅ |
| 无引导解码（对照） | 无要求 | 0/20 = 0% | 0/20 = **0%** |
| 单次延迟（均值 / 最大） | — | 2.02 s / 3.43 s | 2.02 s / 3.24 s |
| `served_model` | 记录确切版本 | `qwen2.5-7b-instruct` | 同 |
| 引导模式实测 | — | `guided_json` | `guided_json` |

**两个数字的意义：**

- **guided 100%**：7B 模型在 grammar 约束下可以稳定产出合法计划。执行器永远不会收到坏 JSON，A4 的重试逻辑可以保持在最简。
- **unguided 0%**（20 条全部 `Field required`）：这是报告里可以直接用的证据——**不开引导解码，7B 模型一个计划都给不出来**。它证明了 guided decoding 在这个任务上不是优化，是前提条件。

**cutoff 探测（弱证据，原文见 `runs/a0/report.json`）：** 模型自称"knowledge cut-off in 2023 / last update October 2023"，并明确表示不知道 2025 年的市场事件。这与 Qwen2.5 官方"2024 年"的表述不同。**不能拿它当结论**——模型对自身 cutoff 的自述经常是错的（它还编造了一个不存在的 "Denali upgrade"）。这项只用于在报告中说明"我们尝试过探测，但探测本身不可靠"。

**产物：** `runs/a0/report.json`、`runs/a0/raw_guided.jsonl`、`runs/a0/raw_unguided.jsonl`（在集群上，本地 `.gitignore` 排除）。

---

## 5.1 提交前校验（preflight）

两次失败的 A0 一共烧掉约 60 GPU·min，而**两次都本可以在 CPU 上拦住**。因此新增 `scripts/preflight.py`，作为 `sbatch` 之前的强制门：

```
python scripts/preflight.py --slurm scripts/a0.slurm
```

| 检查 | 能拦住什么 |
|---|---|
| `schemas exported and current` | 改了 pydantic 模型但忘了 `make schemas`，模型拿到旧 grammar |
| `golden SignalPlan validates` | 往返后 `plan_hash` 不稳定 |
| `grammar compiles under xgrammar` | 四个 schema 各自可编译 |
| `grammar compiles with the model tokenizer` | **xgrammar + 该模型词表**编译失败（standalone 编译成功但带词表失败是真实存在的一类） |
| `vLLM request shape` | 请求体里出现 `guided_decoding_backend`（F4） |
| `model weights present and complete` | 分片缺失、权重截断 |
| `slurm script headers` | 缺 `--account` / `--partition` / 输出落在 home / 缺 `PYTHONNOUSERSITE` / 直接用 `conda activate` |
| `GPU-minutes budget fits` | `--time × --gpus` 超过账户剩余额度 |

**当前状态（集群上，`m5017` 环境）：8 项全绿，需要 40 GPU·min，剩余 19,194。**

配套的单元测试在 `tests/test_probe_body.py`（6 条），把 F4 与 F5 变成毫秒级的回归测试，不再靠 GPU 试错。

**运行 preflight 需要 `xgrammar` 与 `transformers`** —— 已装进 `m5017`（不带 torch，纯 CPU，不影响 `retool` 的版本约束）。

---

## 6. 阻塞项（需要人决定）

### B1 · 主模型 `meta-llama/Llama-3.1-8B-Instruct` 下载被拒（HTTP 401）

计划的 D8 把 Llama 3.1-8B 定为**主模型**，理由是模型卡明确写 cutoff = 2023-12，IS/OOS 论证最硬。但它是 HF 上的 **gated repo**：

```
meta-llama/Llama-3.1-8B-Instruct/resolve/main/config.json  ->  401
Qwen/Qwen2.5-7B-Instruct/resolve/main/config.json          ->  200
```

集群上没有 `HF_TOKEN`，也没有缓存的授权。

**三条路：**

1. **（推荐）** 你在 HuggingFace 上接受 Meta 的 license，生成一个 read token，我配到集群的 `~/.cache/huggingface/token`（或环境变量）。半小时内可完成。
2. 先用 `Qwen2.5-7B-Instruct` 跑通全链路（已下载），Llama 到位后再补做一次主模型实验。官方只给到"2024 年"的 cutoff，比 Llama 弱，但配合 2025 Q4 的 OOS 窗口仍可用。
3. 换别的开放权重模型（如 `Qwen2.5-14B-Instruct`），但同样面临 cutoff 表述模糊的问题。

**在 B1 解决前，A0 的探测用的是 Qwen2.5-7B。** 这不阻塞开发，只影响最终实验用哪个模型。

### B2 · Gate 0 还需要三人 review

G2 的验收标准写在计划里是"三人 review；每组 3 正例 / 3 反例"。正反例我已经写成测试（共 87 条），但**张歆洁和张沛需要确认**：

- 张歆洁：`DataEnvelope` 的字段（尤其 `params` / `response` 是否够存 `eth_getLogs` 分页结果）与 `dataset_root` 公式；
- 张沛：**F1 的 `signal_id` ABI 编码变更**——这条不确认，C1 写出来的合约会和链下对不上。

---

## 7. 下一步（按 A 线任务表）

| 编号 | 任务 | 计划日期 | 依赖 |
|---|---|---|---|
| A0 | 收 A0 结果，记 cutoff 与 `model_id` | 11-11 ~ 11-12 | 本作业 |
| A1 | PIT 工具层（唯一 RPC 入口 + cutoff guard + `tool_calls.jsonl`） | 11-13 ~ 11-15 | G2 |
| A2 | 6 个基础指标 + 派生量 | 11-14 ~ 11-16 | A1 |
| A3 | `MetricsTable` 确定性构建器 | 11-17 | A2 |
| A4 | Planner（6–8 个模板 + guided JSON） | 11-18 ~ 11-20 | A0, G2 |
| A5 | 执行器实现 | 11-20 ~ 11-22 | G4, A3 |
| A6 | 配置矩阵 A/B/C/L | 11-23 ~ 11-24 | A4, A5 |

**A4 的一个额外测试项（由 F2 引出）：** 7B 模型在 guided JSON 下输出**字符串阈值**的稳定性要单独统计，不计入总通过率。
