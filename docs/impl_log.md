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
| **A0** | vLLM 服务 + guided JSON + schema 通过率 | ⏳ 作业已提交（`sbatch 763423`），等结果 | 见 §5 |
| A1–A6 | PIT 工具层 / 指标 / Planner / 执行器 / 配置矩阵 | ⬜ 未开始 | — |

**测试：87 passed。** 本地 `.venv`（Python 3.12 开发，目标运行时 3.11）。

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

## 5. A0 验收（待填）

作业 `763423`，`1×H800 / 00:40:00`，预算消耗约 40 GPU·min。

| 指标 | 目标 | 实测 |
|---|---|---|
| guided 下 schema 通过率 | ≥ 95% | ⏳ |
| unguided 下 schema 通过率（对照） | 无要求，用于报告 | ⏳ |
| 单次生成延迟 | — | ⏳ |
| `model_id` | 记录确切版本 | ⏳ |
| cutoff 探测 | 记录原文，仅作弱证据 | ⏳ |

产物：`runs/a0/report.json`、`runs/a0/raw_guided.jsonl`、`runs/a0/raw_unguided.jsonl`。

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
