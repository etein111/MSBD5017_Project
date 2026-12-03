# 实现日志 · Track A（Agent 与确定性管线）

> 维护人：叶川（Member 1）。最后更新：2026-11-12。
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
| **A1** | PIT 工具层（唯一 RPC 入口 + cutoff guard + `tool_calls.jsonl`） | ✅ 已完成 | 越界 100% 拒绝，见 §5.2 |
| **A2** | 6 个基础指标 + 3 个派生量 + 定点标度 | ✅ 已完成 | 手算对照，见 §5.3 |
| **A3** | `MetricsTable` 确定性构建器 | ✅ 已完成 | 见 §5.4 |
| **A4** | Planner（7 个模板 + `planner-choice` guided JSON） | ✅ 已完成（guided 20/20） | 见 §5.5 |
| **A5** | 确定性执行器 `execute()` + 记录组装 | ✅ 已完成 | 见 §5.6 |
| **A6-pre** | 配置矩阵的 prompt 消融（4 变体） | ✅ 已完成，`regime-v2` 胜出（20/20 accepted + regime 分离） | 见 §5.7 |
| **A6** | 配置矩阵 A/B/C/L（`agent/profiles/`） | ✅ 已完成（代码 + CPU 测试；E1/E2 实跑归 I1） | 见 §5.8 |
| **I1** | 端到端编排器（`agent/orchestrator.py` + `scripts/pipeline/i1_run.py`） | ✅ 已完成；rule / LLM 双源、bundle + run-record + commit 落地 | 见 §5.9 |

**测试：512 passed, 3 skipped**（含队友新合入的测试）（A1 +31、A2 +33、A3 +26、A4 +50、A5 +32、A6-pre +9、prompt 迁移净 +1、A6 +22、I1 +27、模型客户端 +7、GPU 打点演示 +6；其余为 B/C 线随 main 合入的测试）。本地 `.venv`（Python 3.12 开发，目标运行时 3.11）。
本轮改动的文件 `ruff check` 全通过；仓库全量 `ruff check .` 仍有少量历史遗留告警（`schemas/*`、`scripts/a0_*`、`tests/test_canon.py`），是 ruff 升到 0.17 后新规则触发的，与本轮无关，留作单独的清理提交。

**新增依赖：** Track C 的 `eth-abi`（verifier 的 ABI 编解码），已在 `pyproject.toml` 声明。个人部署环境（如 SuperPOD 的 `m5017`）需自行安装——这是环境配置，不属于项目范围。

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

### 1.3 `execute()` 契约（G4，A5 修订）

```python
def execute(plan: SignalPlan, metrics: MetricsTable, version: str) -> ExecutionResult
def build_signal_record(result, plan, *, dataset_id, dataset_root,
                        entry_block, signal_timestamp) -> SignalRecord
```

- 纯函数：同一 `(plan, metrics, version)` 在任意机器任意时刻产出相同的 `ExecutionResult`；
- 无网络、无时钟、无随机、无环境变量、无文件写入 —— **由静态 import 扫描强制**（`tests/test_executor_purity.py`），不是靠自觉；
- `version` 是参数而非全局常量：验证器重放历史信号时必须用该信号记录里的版本；
- `codeHash = code_hash(EXECUTOR_VERSION, agent/executor/**/*.py)`；
- **修订原因：** 原冻结的返回类型 `SignalRecord` 无法由 `(plan, metrics, version)` 构造——它需要
  `dataset_root`、`entry_block`（cutoff 之后才决定的未来值）和 `signal_timestamp`（观察时间）。
  现在 `execute` 只产出决策，`build_signal_record` 负责附加身份并派生 `signal_id`。调用形状
  `execute(plan, metrics, version)` 不变。C5/B10 需要知道这条改动。

---

## 2. 开发过程中发现的七个真问题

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

### F6 · 开放的小数位数让模型在 float 的二进制展开上死循环（改动了 `planner-choice`）

A4 第一次 guided 探针（作业 `765534`）**20 条全部失败**，`theta` 形如：

```
"0.02000000000000000488281250000000048828125..."
```

0.02 的精确二进制表示正是 `0.020000000000000004…`，模型在 `48828125` 上反复重复，直到 `max_tokens` 截断——连 JSON 的右引号都没有闭合。同一批 prompt 的 unguided 运行 20/20 通过，说明模型不是不会填，而是**无界文法给了它一条可以无限走下去的路径**。

这和 F2 是同一个根：float 不能进哈希。这里更进一步——float 的精确展开本身会变成生成的吸引子。修法不是调大 `max_tokens`（那只是让循环晚一点被截断），而是把位数写进文法：

```text
^-?[0-9]{1,4}(\.[0-9]{1,9})?$
```

修复后重新提交（作业 `765555`）：guided 20/20，θ 恰好在文法允许的第 9 位停下（`"0.020000000"`），规范化后得到与 unguided `"0.02"` **完全相同的 `plan_hash`**——"文法收窄 → 规范化 → 哈希"这条链是通的。回归测试用这次真实产生的字符串：`tests/test_planner.py::test_unbounded_decimal_expansion_is_rejected`。

### F7 · 冻结的 `execute() -> SignalRecord` 无法纯函数实现（改动了 G4 的返回类型）

Gate 0 冻结的签名是 `execute(plan, metrics, version) -> SignalRecord`。实现 A5 时发现
`SignalRecord` 需要四个**不属于** `(plan, metrics)` 的值：

- `dataset_root` 来自 `DatasetManifest`（L1 的产出）；
- `entry_block` 是交易将落到的块，L0 只要求 `>= cutoff`，由 runner 在**看到结果之后**选定——相对
  metrics 表是个未来值；
- `signal_timestamp` 是观察时间，纯函数里读时钟正是 purity gate 明令禁止的；
- `dataset_id` 同理，是数据集的标识，不是市场的函数。

不改签名的话只有两条路：在 `execute` 里读全局/时钟（直接违反 G4 的纯性判据），或者塞占位值
事后再回填（"同一输入必然同一输出"就再也无法事后验证）。两种都会把纯性从**可测试的属性**
退化成**一句承诺**——而 C5 的重放正是靠这个属性成立的。

修法（已确认）：拆成两段。

```python
execute(plan, metrics, version) -> ExecutionResult          # 决策，可由输入完全复算
build_signal_record(result, plan, *, dataset_id, dataset_root,
                    entry_block, signal_timestamp) -> SignalRecord   # 附加身份，派生 signal_id
```

调用形状 `execute(plan, metrics, version)` 不变，`codeHash` 的覆盖范围也不变。代价是 **C5 与 B10
拿到的返回类型变了**：它们需要执行 `ExecutionResult` 的字段比对，再用 `build_signal_record`
组装记录。这条必须转告 C 线（见 §5.6）。

---

## 3. 测试用例

运行：`make test`（或 `.venv/bin/python -m pytest`）。当前 **473 passed**（含 B/C 线随 main 合入的测试）。

| 文件 | 用例数 | 覆盖什么 |
|---|---|---|
| `tests/test_canon.py` | 27 | 9 组 JCS 向量；float 拒绝；>2^53 拒绝；十进制字符串安全；`dataset_root` 行序无关 / 前缀无关 / 内容敏感 / 重名拒绝；`signal_id` 每个字段敏感；`code_hash` 路径序无关、内容与版本敏感 |
| `tests/test_plan.py` | 22 | 合法计划往返；多余字段拒绝；**前向引用拒绝**；未知 id 拒绝；重复 id 拒绝；负窗口拒绝；算子必需/多余参数拒绝；算子白名单；三个预算（8/12/6）；horizon=0 拒绝；`plan_hash` 忽略 `plan_id` 与 `reasoning_text`；`plan_hash` 覆盖 PIT 绑定与决策内容；`content_hash` 对块高不变；阈值规范化等价；float 阈值拒绝 |
| `tests/test_envelope.py` | 11 | `provider`/`fetched_at` 不进哈希；区块状态六个字段进哈希；float 响应拒绝；`eth_blockNumber`（不可锚定）拒绝；坏 hash 拒绝；不可变 |
| `tests/test_manifest.py` | 8 | root 可验证；篡改文件摘要即失败；`end_block > cutoff` 拒绝；区间倒置拒绝；重名拒绝；未知规范化版本拒绝；空文件表拒绝 |
| `tests/test_signal.py` | 11 | `signal_id` 可重推导；篡改 id 被拒；改任一被哈希字段而不重算 id 被拒；`entry_block < cutoff` 拒绝；confidence 越界拒绝；evidence 不影响 id；链上字段子集正确 |
| `tests/test_probe_body.py` | 6 | 请求体绝不含请求级后端；`guided_json` 原样携带；导出的 schema 与实际模型定义同步；判别联合结构（F4/F5 回归） |
| `tests/test_metrics_table.py` | 26 | 15 列顺序固定；表必须止于 cutoff；网格缺块/重复/跨 cutoff 的 swap/缺 borrow rate 全部拒绝；历史不足报 `DataIncomplete`；成交量与手算一致；swap 输入乱序后 hash 不变；payload 无 float；系列全为 int |
| `tests/test_metrics.py` | 33 | 9 个指标的定义与手算对照（ETH/USDC $400、WBTC/USDC $62,500）；窗口左开；swap 按自身块定价；缺样本 `DataIncomplete`；z-score 的 ddof=0 与零方差；定点半偶舍入与按标度往返 |
| `tests/test_tools_pit.py` | 31 | **A1 拒绝矩阵**：5 个保留标签、越界三种写法、非法类型、缺 tag、`eth_getLogs` 无界/倒置/越界；被拒绝时 provider 零调用；journal 字段集冻结、`seq` 单调、拒绝可行哈希；正常查询的 envelope 锚定与哈希；配置 L 的 `leaky` 标记 |
| `tests/test_planner.py` | 42 | 7 个模板的 θ 范围与指标引用合法；目录 hash 稳定；模板 × 方向 14 种组合都能生成 `SignalPlan`；未知模板/多余字段/float 阈值/非十进制串/超长小数展开全部拒绝；θ 规范化后 `plan_hash` 不变；`reasoning_text` 不进 hash；SELL 翻转比较符并右端取负（常数也镜像）；prompt 含 cutoff 与全模板、无 float/无 live tag；导出 schema 的 enum 与代码一致并在 xgrammar 下可编译 |
| `tests/test_a4_probe.py` | 8 | 探针请求体无请求级 backend（F4 回归）；3 张合成表各 15 列且全为 int；每张表的 prompt 含 cutoff/全模板/无 live tag；评分阶梯 json→schema→range→accepted 各自可触发；`--dry-run` 通过 |
| `tests/test_executor.py` | 31 | 条件真/假与方向；all/any；6 个比较符；rhs 为节点/整数/小数；定点标度（spot_price $2000）；窗口 mean/zscore 与手算一致；零方差→`DATA_INCOMPLETE`；rolling max/min/rank；pct_change/diff、零分母、历史不足；ratio；transform 链；窗口必须是采样间隔整数倍；资产/cutoff/未知指标/缺列的配置错误；200 组随机输入的属性测试（不抛异常、无 NaN、可重复）；`build_signal_record` 的 id 可重推导、entry<cutoff 与跨计划复用被拒 |
| `tests/test_executor_purity.py` | 6 | 执行器目录无网络/时钟/随机导入；`execute` 签名与返回类型（G4 修订后为 `ExecutionResult`）；`build_signal_record` 签名；`EXECUTOR_VERSION`；`codeHash` 稳定且版本敏感 |
| `tests/test_a6_ablation.py` | 9 | 四个 prompt 变体注册；baseline 冻结为 1.0、生产 prompt == regime-v2；no-default 只删默认值子句；各变体含 cutoff 与全模板；request 仅 `guided_json`；dry-run |
| `tests/test_profiles.py` | 22 | 四个 profile 的旋钮与 `reuse` 不变量；B/C `artifact_hashes` 相等（复用）；C 锚定 B 的产物；A 无 plan/record；L 越界被记录、strict 层拒绝同查询；四条线同表；guided schema 与导出文件一致 |
| `tests/test_orchestrator.py` | 26 | 请求绑定（同表同 cutoff）；`RuleSource` 与 `LLMSource` 同一执行器；`RecordingSubmitter` 的承诺高度与 trialIndex；bundle 摘要校验与篡改检出；run 目录可被 `load_run_dir` 消费；**编排器产物过真验证器得到 `complete`** |
| `tests/test_llm_client.py` | 7 | `guided_json` 请求字段、无请求级 backend、`temperature=0`；4xx 不重试、5xx 重试；畸形载荷报 `ModelError` |
| `tests/test_i1_gpu_demo.py` | 5 | trace 只记录边界且载荷可 JSON 序列化；recorded chain 能回答每个 envelope；settlement 头与承诺时间一致；一次完整 `run_one` 落盘 14 步并通过验证器 |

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
| 脚本 | `scripts/slurm/a0.slurm`（作业）、`scripts/experiments/a0_probe.py`（客户端） |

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
python scripts/preflight.py --slurm scripts/slurm/a0.slurm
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

## 5.2 A1 验收：PIT 工具层（已完成）

**代码：** `agent/tools/`（`context.py` 纯逻辑 / `provider.py` 协议 / `journal.py` 审计 / `layer.py` 唯一入口 / `errors.py`）。
**测试：** `tests/test_tools_pit.py`，31 条，全部通过。

### 接口（冻结点）

```python
from agent.tools import ToolLayer, PITContext, ToolCallJournal, PITViolation

layer = ToolLayer(
    provider=provider,          # Provider 协议：call(method, params, block_number) -> ProviderResponse
    headers=headers,            # BlockHeaderSource 协议：header(n) -> (block_hash, block_timestamp)
    context=PITContext(chain_id=1, as_of_block=21_000_000),
    journal=ToolCallJournal("runs/r1/tool_calls.jsonl"),
    strict=True,                # False = 配置 L（故意泄漏的阳性对照）
)
env = layer.call("eth_getBlockByNumber", {"tag": 20_999_999})   # -> DataEnvelope
```

`ToolLayer.call` 是**全系统唯一的 RPC 出口**。顺序固定为：方法白名单 → 区块解析与 cutoff 校验 → 调 provider → 拿区块头 → 组装 `DataEnvelope` → 写 journal。被拒绝的请求在第 2 步终止，**provider 一次都不会被调到**（测试用会记录的假 provider 断言了这一点）。未知方法（如 `eth_blockNumber`）抛 `UnknownMethod`，且不写 journal——它连一次"查询尝试"都不算。

### `tool_calls.jsonl` 实际写入格式

由测试夹具真实生成（cutoff = 21,000,000）：

```json
{"allowed": true, "args": {"tag": 20999999}, "as_of_block": 21000000, "request_hash": "0x9d50…8bcc", "response_hash": "0x1adb…88e1", "seq": 1, "tool": "eth_getBlockByNumber"}
{"allowed": false, "args": {"tag": "latest"}, "as_of_block": 21000000, "reason": {"code": "PITViolation", "cutoff": 21000000, "reason": "tag:unpinned_tag", "requested": "latest"}, "request_hash": "0x47ec…bfbf", "response_hash": null, "seq": 2, "tool": "eth_getBlockByNumber"}
```

字段集是 Gate 0 冻结的七个：`seq, tool, args, as_of_block, allowed, request_hash, response_hash`，拒绝行额外带 `reason`。**没有时间戳**——同一输入必须能逐字节重放出同一份 journal，区块高度已经提供了有意义的顺序。`response_hash` 哈希的是节点返回的**原始字节**，不是我们重新序列化的 JSON。

**一个实现中发现的真问题：** 被拒绝的请求本身可能是不可哈希的（例如 `{"tag": 1.5}`）。最早的实现直接在 journal 里调 `sha256_payload(request)`，于是这个拒绝会抛 `FloatInPayload`，**越界请求反而没有留下审计记录**。修法是 `_request_hash()`：先试 JCS，失败则把非规范叶子替换成 `repr` 再哈希。拒绝行的 hash 只需确定性，不需要第三方重放；允许行仍然由 envelope 校验器保证 float-free。对应测试 `test_rejection_of_unhashable_input_still_gets_a_deterministic_hash`。

### `PITViolation` 实例

```python
>>> layer.call("eth_getBlockByNumber", {"tag": "latest"})
PITViolation: eth_getBlockByNumber requested 'latest' beyond cutoff 21000000 (tag:unpinned_tag)

>>> exc.as_journal_reason()
{"code": "PITViolation", "reason": "tag:unpinned_tag",
 "requested": "latest", "cutoff": 21000000}
```

`reason` 的取值是固定的机器可读码，报告里可以直接分组统计：
`tag:unpinned_tag` / `tag:after_cutoff` / `tag:missing` / `tag:negative` / `tag:unparseable` / `tag:type=<T>` / `fromBlock:*` / `toBlock:*` / `range:unbounded` / `range:inverted`。

### 验收结果（非对称判据）

| 判据 | 结果 |
|---|---|
| 越界查询 100% 拒绝并记录 | ✅ 5 个保留标签 × 全部方法；`cutoff+1` 的 int / hex / 十进制字符串三种写法；负数、float、bool、`None`、列表、字典；缺失 tag；`eth_getLogs` 无界 / 倒置 / `toBlock` 越界 / `fromBlock` 是标签 —— 全部拒绝，且 provider 零调用 |
| 正常查询返回 `DataEnvelope` | ✅ 整型 / hex / 十进制字符串 tag；`tag == cutoff` 允许；`eth_getLogs` 信封锚定在 `toBlock`；区块头按高度缓存，同高度只取一次 |

### 配置 L（阳性对照）

`strict=False` 时越界查询被**放行**，但 journal 行标 `"leaky": true`，信封的 `block_number` 就是越界的那个高度。L 存在的唯一目的，是让验证器（C 线的 L0–L3）有一个"已知脏"的输入可以测检出率——没有它，"检出率 100%"可能只是没有脏数据。

### 与计划的偏差

无。仅补充了一处计划没写死的实现细节：`eth_getLogs` 的信封高度取 `toBlock`（最后一个可能被观察到的块），而不是 `fromBlock`。

---

## 5.3 A2 验收：指标集与定点标度（已完成）

**代码：** `agent/metrics/`（`definitions.py` 定义 / `base.py` 测量 / `derived.py` 派生）。
**测试：** `tests/test_metrics.py`，33 条，全部通过。

### 接口

```python
from agent.metrics import PoolSnapshot, PriceSeries, Swap
from agent.metrics import spot_price, liquidity_depth_usd, price_momentum
from agent.metrics import dex_volume_usd, net_flow_usd, borrow_rate
from agent.metrics import liquidity_change, windowed_z, to_table_value

snapshot = PoolSnapshot(block_number=..., sqrt_price_x96=..., liquidity=...,
                        decimals0=6, decimals1=18, base_is_token0=False)
prices = PriceSeries([(block, Decimal("...")), ...])
spot_price(snapshot)                                   # Decimal
dex_volume_usd(swaps, prices, end_block=..., window_blocks=3600)
to_table_value("spot_price", Decimal("400"))           # 400_000_000
```

**分工**：Track B 只负责把链上事件解码成 `Swap` / `PoolSnapshot`；指标计算全在 A 线，纯函数、无网络。验证器重算时可以用**自己的解码器**喂同一批原始响应——解码与度量被刻意拆成两段，否则"第三方可复现"会退化成"信任我们的解码器"。

### 9 个指标与定点标度

执行器的 `MetricsTable.value()` 只暴露整数（浮点无法 bit-exact 重放），所以每个指标必须声明标度：

| 指标 | 类型 | 单位 | 标度 | 窗口 |
|---|---|---|---|---|
| `spot_price` | 基础 | USD / base | 1e-6 | 无 |
| `price_momentum` | 基础 | 比例 | 1e-9 | 3600 / 7200 |
| `dex_volume_usd` | 基础 | USD | 1e-2 | 3600 / 7200 |
| `liquidity_depth` | 基础 | USD | 1e-2 | 无 |
| `net_flow_usd` | 基础 | USD | 1e-2 | 3600 / 7200 |
| `borrow_rate` | 基础 | 年化比例 | 1e-9 | 无 |
| `liquidity_change` | 派生 | 比例 | 1e-9 | 3600 / 7200 |
| `net_flow_z` | 派生 | z | 1e-9 | 3600 / 7200 |
| `volume_z` | 派生 | z | 1e-9 | 3600 / 7200 |

标度选得让现实量级离 JCS 的 2^53 上限很远：$10 亿成交量按 1e-2 存是 1e11，不是 1e17。舍入固定为 **half-to-even**，写入方与验证器之间不能漂移。

### 两条必须在报告里写明的计算约定

1. **每笔 swap 按它自己所在块的价格计价**（取该块之前最近的采样价），不是按窗口末端价。用末端价会让 `dex_volume_usd` 取决于"窗口恰好收在哪里"——而窗口终点是分析师看到价格路径之后才选的，这是一种隐蔽的 look-ahead。
2. **窗口左开右闭** `(end − W, end]`。相邻窗口因此严格划分历史，不会重复计块；这也是 `net_flow_z` 能拿"互不重叠的历史窗口"做基准的前提。

### 手算对照（验收判据）

| 场景 | 构造 | 期望 |
|---|---|---|
| ETH/USDC @ $400 | `sqrtPriceX96 = 50000·2^96`（因 `P_raw = 2.5e9 = 50000²`） | `spot_price = 400`；`liquidity_depth = 4e7` |
| WBTC/USDC @ $62,500 | `sqrtPriceX96 = 25·2^96`（因 `P_raw = 625`） | `spot_price = 62,500`；`liquidity_depth = 5e13` |
| 动量 | 100 → 120，W = 200 | `0.2` |
| 成交量 | 3 笔 swap，按块价 100/100/120 | `390` |
| 净流入 | 同上，卖为负 | `290` |
| z-score | 窗口和 `[100, 290]` | 均值 195、std 95 → `z = 1` |

### 实现中撞到的两个真问题

1. **`Decimal` 上下文精度吃掉了 160 位 `sqrtPriceX96`。** 最初 `raw_price = Decimal(sqrt)^2 / 2^192`，看似精确，但 `Decimal ** 2` 会按 `prec=60` 舍入，于是 $400 变成 `400.000…0001` 这种带尾差的值，所有等值断言和验证器重放都会和手算对不上。改成 `Fraction` 保留整数分子分母，只在最后转一次 `Decimal`。**这类误差不会被任何"结果看起来对"的检查发现**，只有手算对照的精确等值断言能抓到。
2. **深度公式多开了一次根号。** `sqrtPriceX96 / 2^96` 已经是 √P，第一版又对其 `sqrt()`，结果差了若干个量级，测试直接抓到（8.9e9 vs 4e7）。

### 与计划的偏差

- 计划只写 `liquidity_depth` = "`liquidity()` 与当前 tick 附近储备"，没给公式。这里固定为**活跃区间虚拟储备的 USD 价值** `2·L·√P`（换成报价币计价），并在文档里声明它是局部深度、不是全簿深度。
- 计划把 `net_flow_z` / `volume_z` 列为"派生量"，未定义统计口径；这里固定为**总体标准差（ddof=0）**、对最近 `count` 个互不重叠窗口做 z，零方差视为 `DataIncomplete` 而不是 0。

---

## 5.4 A3 验收：`MetricsTable` 确定性构建器（已完成）

**代码：** `agent/metrics/table.py`（`MetricsTable` + `build_table`）。
**测试：** `tests/test_metrics_table.py`，26 条，全部通过。

### 接口

```python
from agent.metrics import build_table

table = build_table(
    asset="WETH",
    as_of_block=30_000,
    snapshots=[PoolSnapshot(...), ...],   # 每 100 块一个，必须连续、末块 == as_of_block
    swaps=[Swap(...), ...],               # 全部 ≤ as_of_block
    borrow_rates={block: ray, ...},       # 每个采样块一条
    z_count=4,                            # 默认 Z_HISTORY_WINDOWS
)
table.value("dex_volume_usd", 7200)       # int，定点
table.series("spot_price")                # tuple[int, ...]，最旧→最新，末点 = cutoff
table.table_hash()                        # JCS + SHA-256
table.columns()                           # 15 列，顺序固定
```

`MetricsTable` 满足 G4 冻结的 `agent.executor.MetricsTable` 协议（已加 `@runtime_checkable`，测试里直接 `isinstance`）。

### 确定的四件事

| 性质 | 做法 | 为什么 |
|---|---|---|
| **固定列** | `METRIC_SPECS` 顺序 × `WINDOWS`，共 15 列；每列声明 scale 与 unit | 列序变了 hash 就变，不能靠"约定" |
| **整数** | 全部经 `to_table_value` 定点化；payload 里不允许出现 float | 浮点让 L2 重放依赖 FP 舍入 |
| **单一时间轴** | 所有序列共用同一组采样块，最旧→最新，末点恰好是 cutoff | 变换的"窗口"必须在同一网格上；表若越过 cutoff，PIT 主张就没了 |
| **确定性求和** | swap 先按 `(block, side, amount)` 排序再累加 | `Decimal` 在 prec=60 下加法有序性会影响末位，排序让结果与调用方给的顺序无关 |

### 历史需求

z 分数要拿 `z_count` 个互不重叠窗口做基准，所以表在首个可用样本之前需要 `z_count × max(WINDOWS)` 块历史。默认 `z_count = 4`、`max(WINDOWS) = 7200` → **28,800 块（289 个采样点）**。给少了直接报 `DataIncomplete` 并写出缺口，不会悄悄生成一条更短、含义不同的序列。

### 一个必须现在知道的风险（构建失败 vs 零值）

派生量在某些窗口下是**未定义**的：净流入在买卖完全抵消时为 0，若 z_count 个窗口的净流入全等（例如全为 0），方差为 0，z 不存在。当前实现选择**构建失败**（`DataIncomplete`），而不是写 0：

- 写 0 会让"恰好等于均值"和"没有交易/完全对冲"落在同一个格子里，执行器无法区分；
- 计划 §C.3 的规则本来就是"缺失不插值，该信号标记 `DATA_INCOMPLETE`"。

代价是**一个安静的窗口会让整张表建不出来**，因此该 cutoff 不产出信号。对 ETH/USDC 这类深池的 12/24 小时窗口，零成交几乎不可能；但这是真实存在的脆弱点，A5 必须把它作为 `DATA_INCOMPLETE` 的一条失败路径显式处理并在统计里分开计数，不能让它悄悄变成"没有信号"。若实盘期频繁触发，退路是把 `net_flow_z` 从该配置的条件里去掉（`volume_z` 不受净额对冲影响）。

### 测试反映出的问题

第一版测试夹具用"买卖同额"，净流入在每个窗口都是 0 → 方差为 0 → 建表直接失败。这不是测试写错，而是上面那条风险的第一次真实暴露，所以把夹具改成买卖不对称，并把该行为写进了 §5.4 而不是绕过去。

### 与计划的偏差

无。计划的 A3 判据是"列名/顺序/类型固定；序列化 hash 稳定"，两条都有对应测试。

---

## 5.5 A4 验收：Planner（已完成）

**代码：** `agent/planner/{templates,choice,build,prompt}.py`。
**测试：** `tests/test_planner.py`，41 条，全部通过。

### 一处结构性改动：模型输出从 `SignalPlan` 收窄为 `PlanChoice`

计划里 A4 写的是"guided JSON 直接生成 `SignalPlan`"。A0 证明 7B 在 `signal-plan/1.1` 文法下
20/20 合法，但那张 schema 的搜索空间很大（任意指标×窗口×算子），而且模型一旦选了一个表中
不存在的组合，语义校验只能做事后拒绝。A4 把它改成两段式：

```json
// 模型只输出这个（planner-choice/1.0）
{"template_id": "flow_pressure", "direction": "BUY", "theta": "1.5", "reasoning_text": "..."}
```

`SignalPlan` 仍是唯一冻结产物，由 `build_plan(choice, asset, created_at_block, horizon_blocks)`
**确定性构造**。好处有三个：文法小到结构错误几乎不可能；同一选择 → 同一 `plan_hash`；
模型无法发明表里没有的指标、窗口或算子。

**代价，必须知道：** A0 的 20/20 是在 `signal-plan` 文法上测的，**不能当作 A4 的通过率**。
A4 单独跑了 guided probe（作业 `765555`），结果见下。

### guided 探针结果（2026-11-09，作业 765555）

| 指标 | guided | unguided |
|---|---|---|
| 结构合法（schema） | 20/20 | 20/20 |
| accepted（schema + θ 在区间 + 能生成计划） | **20/20** | 20/20 |
| 平均延迟 | 0.67 s（首次 7.7 s 为 xgrammar 编译） | 0.42 s |
| 完成原因 | 全部 `stop` | 全部 `stop` |

第一次作业 `765534` 是 0/20，原因和修复见 F6——这是本次探针最有价值的产出。修复后 guided 的 θ
恰好停在文法允许的第 9 位（`"0.020000000"`），规范化后与 unguided 的 `"0.02"` 得到**同一个
`plan_hash`**，说明两段式没有破坏确定性。

**但探针暴露了第二个问题，对 A6 是硬伤：模板选择塌缩。** 20 条 guided 与 20 条 unguided
**全部**选了 `confirmed_breakout` + `BUY` + 默认 θ=0.02，包括看跌和低波动的合成表——模型没有读
指标，只是在抄模板目录里的默认值。贪心解码下这是可预期的，但它意味着若 A6 直接按当前 prompt 跑，
所有 cutoff 会得到同一个计划，配置矩阵就没有比较意义。

A6 之前必须做一次便宜的 prompt 消融（复用本探针，3 个变体 × 20 条，约 2–3 GPU·min）：例如要求
`reasoning_text` 引用表中具体数值、从目录里去掉 "default"、或先判定哪条条件成立再选模板。判定标准
**不是通过率**（已 100%），而是模板/方向分布是否随指标变化。在解决之前，A6 只能声称"planner 接口
可用"，不能声称"策略选择符合数据"。

### 7 个模板

| id | BUY 条件 | θ 范围 | 默认 |
|---|---|---|---|
| `flow_pressure` | `zscore(net_flow_usd@3600, window=7200) > θ` | 0.5–3.0 (z) | 1.5 |
| `volume_spike` | `zscore(dex_volume_usd@3600, window=7200) > θ` | 0.5–3.0 (z) | 1.5 |
| `trend_follow` | `price_momentum@3600 > θ` | 0.002–0.05 | 0.01 |
| `mean_reversion` | `price_momentum@7200 < -θ` | 0.002–0.05 | 0.01 |
| `liquidity_shock` | `liquidity_change@3600 < -θ AND zscore(dex_volume_usd@3600,7200) > 1` | 0.05–0.5 | 0.1 |
| `carry_regime` | `borrow_rate < θ AND price_momentum@3600 > 0` | 0.01–0.15 (APR) | 0.05 |
| `confirmed_breakout` | `price_momentum@7200 > θ AND zscore(dex_volume_usd@7200,7200) > 1` | 0.005–0.10 | 0.02 |

模板只引用 `METRIC_SPECS` 里存在的指标与 `WINDOWS` 里存在的窗口，有测试逐条校验；参数越界在
`build_plan` 阶段直接拒绝，不会生成一个"看起来合法"的计划。

### 镜像语义（SELL）

SELL 不是把方向字段改成 `SELL` 就完了：比较符翻转（`>`↔`<`、`>=`↔`<=`），右端同时取负。
所以 `momentum > 0.01` 的镜像不是 `momentum <= 0.01`（那包含"几乎没动"），而是
`momentum < -0.01`。常数也一起镜像：`liquidity_shock` 的 `t1 > 1` → `t1 < -1`。
测试逐条比对比较符与右端值（含 `$neg_theta` 占位符的两次取负）。

### 确定性

- `theta` 必须是十进制字符串（F2）：JSON float 进哈希会被拒；Decimal 字面量会让文法写出
  `1.5000000000000001` 这类噪声。
- 阈值先规范化再构造（`1.50` ≡ `1.5`），所以 `plan_hash` 与拼写无关。
- `reasoning_text` 进入计划，但**不进 `plan_hash`**。
- 除随机 `plan_id` 外，同一 choice + cutoff + horizon 构造出的计划字节完全一致。

### preflight / schema 导出

`planner-choice` 已并入 `make schemas` 与 `scripts/preflight.py`：schema 新鲜度检查、xgrammar
编译（5/5）、以及加载模型 tokenizer 后的编译检查都会覆盖它。本地 preflight 结果：
schemas 5 个、xgrammar 5/5、vLLM 请求体仍只带 `guided_json`。

### 与计划的偏差

1. 模型输出改为 `PlanChoice`（见上）。计划的 A4 判据"6–8 个模板 + guided JSON"仍满足；
   `signal-plan/1.1` 未变，Track C 的 ABI 不受影响。
2. 模板数取 7（计划 6–8 的中段）。

---

## 5.6 A5 验收：确定性执行器（已完成）

### 接口

```python
from agent.executor import (
    ExecutionResult, ExecutorError, MetricsTable,
    build_signal_record, execute,
)

result = execute(plan, table, EXECUTOR_VERSION)          # 纯函数
record = build_signal_record(
    result, plan,
    dataset_id="weth-2026q4", dataset_root=manifest.root,
    entry_block=cutoff + 1, signal_timestamp="2026-11-20T00:00:00Z",
)
```

`MetricsTable` protocol 在 A3 的基础上增加了 `interval: int`（采样间隔，块）。A3 的
`MetricsTableBuilder` 本来就带这个属性，`tests/test_metrics_table.py` 26 条**未做任何修改**即通过，
说明协议是向后兼容的扩展而不是替换。

### 数值语义（验证器只能照此重算）

- **标度**：特征整数 ÷ `10**METRIC_SPECS[metric].scale`，所有比较与变换都在该指标的"人类单位"
  下进行。定点标度**不会**泄漏进阈值。
- **算术**：`Decimal`，`PRECISION = 60`，`ROUND_HALF_EVEN`——与 A2 同一个上下文（直接复用
  `agent.metrics.base.PRECISION` 与 `derived.zscore`，不是另写一份）。
- **采样**：DSL 里的 window/period 以块计，表每 `interval` 块采样一次。窗口必须是 interval 的
  **正整数倍**，否则样本数只能是"四舍五入的猜测"——直接 `ExecutorError`，不猜。
- **窗口半开**：`(end − W, end]`，共 `W // interval` 个样本，末样本在 cutoff，与 `metrics/1.0`
  一致。
- **总体标准差**（ddof=0）。`zscore` 遇到零方差返回 `None`（A2 的 `DataIncomplete` 在这里被
  接住）。
- **`rank`**：窗口内 ≤ 最新值的样本占比，落在 `(0, 1]`。"今天在最近 7 天的第几档"就是它。
- **变换**：窗口类 `mean | std | zscore | rolling_max | rolling_min | rank`；周期类
  `pct_change | diff`（lag = `periods // interval`）；`ratio` 逐点相除。任一输入为 `None`、
  分母为 0、历史不足 → 输出 `None`。
- **未定义 ≠ 零**：任何一步得到 `None`，`execute` 立即返回 `status="DATA_INCOMPLETE"`、
  `direction=HOLD`、`confidence=0.0`、`detail` 指出第几个条件与哪个节点没有值。绝不用 0 顶替，
  也不会"沉默地 HOLD"——HOLD 是显式结果，同时带不可交易的状态标记。

### 两类失败必须分开

| 异常 | 含义 | 调用方应做什么 |
|---|---|---|
| `DataIncomplete` → `status="DATA_INCOMPLETE"` | 市场数据支持不了这个数（零方差、历史不足、零分母） | 记录出一条 HOLD 信号；这是合法结果 |
| `ExecutorError` | **输入是错的**：资产/cutoff 不匹配、表里没有该列、窗口不是采样间隔整数倍、未知指标、`entry_block < cutoff`、跨计划复用 `ExecutionResult` | 管线失败（C5 映射为 `PIPELINE_REPLAY_FAILED`），**不得**转成 HOLD 吞掉 |

### 置信度

`confidence` 是展示量，不是校准概率，**不进任何哈希**。算法是对每个条件取
`min(1, |lhs − rhs| / max(|rhs|, 1))`，条件触发时取这些 margin 的均值，未触发为 0。选这个式子
的理由只有两条：值域天然在 `[0,1]`，且对阈值缩放不敏感（`> 0.02` 与 `> 0.0002` 的"刚过线"
应当同样可疑）。报告里必须写成"heuristic margin"，不得解释为胜率。

### 证据

每个不同的 `lhs` 只保留一条 `Evidence`（顺序按条件出现次序），`value` 为 `float`——同样是
report-facing、排除在哈希之外（与 `schemas/signal.py` 的选择一致）。`unit` 从 `METRIC_SPECS`
取；变换节点的单位是 `None`，因为量纲由算子决定，硬编码会撒谎。

### 确定性怎么被证明

1. **静态**：`tests/test_executor_purity.py` 对 `agent/executor/` 做 AST import 扫描，禁止
   `requests / httpx / urllib / socket / web3 / random / secrets / time / datetime / os /
   subprocess / multiprocessing / threading / asyncio`。不是靠自觉。
2. **动态**：同一 `(plan, table, version)` 连跑两次，`to_dict()` 的 JSON 字节相同；
   `build_signal_record` 产出的 `signal_id` 可从四个入参独立重推导。
3. **属性**：200 组随机计划/数据，`execute` 不抛异常、`confidence ∈ [0,1]`、无 `NaN`/`Infinity`。

### 测试

`tests/test_executor.py` 31 条 + `tests/test_executor_purity.py` 6 条（新增
`build_signal_record` 签名冻结）。全量 **275 passed**。
`ruff check agent/executor tests/test_executor.py tests/test_executor_purity.py` 通过。

### 与计划的偏差

1. **G4 返回类型拆分**（F7）。`execute` 只产出决策，`build_signal_record` 附加身份。
2. **置信度公式**计划里没有定义，A5 首次给出（上式）。这是实现决策，需在报告的方法节写明是
   heuristic。
3. 未做**滑点/手续费/成交假设**——执行器只判断条件是否触发，不模拟成交；这是 L0 的交易模拟层
   （B 线）的事，执行器越界会破坏纯性。

### 需要转告的其他线

- **C5（验证器）**：输入同一 `plan + table + version` 得到 `ExecutionResult`，逐字段比对
  (`status, direction, confidence, evidence, cutoff_block, plan_hash`)；`ExecutorError` 是管线
  失败，不是 HOLD。`signal_id` 不要自己重算，用 `build_signal_record`。
- **B10（基线）**：拿到的也是 `ExecutionResult`，不是 `SignalRecord`；出记录必须显式给
  `entry_block` 与时间戳。

---

## 5.7 A6 前置：prompt 消融（已完成）

§5.5 记录的风险（模板塌缩）在 A6 之前必须先解决。消融用同一批三张合成表（bullish / bearish /
quiet），guided only，四变体 × N=20：

| 变体 | accepted | 不同选择数 | 模板分布 | 方向 | 结论 |
|---|---|---|---|---|---|
| `baseline` | 20/20 | 1 | `confirmed_breakout` ×20 | BUY ×20 | 塌缩复现 |
| `no-default` | 20/20 | 1 | `confirmed_breakout` ×20 | BUY ×20 | 删 default 值**无效**，默认值锚定证伪 |
| `regime-first` | 14/20 (70%) | 3 | breakout 7 / carry 7 / trend 6 | BUY 13 / SELL 7 | 打破塌缩，但 quiet 全被 range 拒 |
| **`regime-v2`** | **20/20** | 3 | breakout 7 / carry 7 / trend 6 | BUY 13 / SELL 7 | **胜出** |

**regime→选择的映射（regime-v2 与 regime-first 完全一致，只是 quiet 不再被拒）：**

| regime | 模板 | 方向 | θ |
|---|---|---|---|
| bullish | `confirmed_breakout` | BUY | 0.02 |
| bearish | `carry_regime` | SELL | 0.05 |
| quiet | `trend_follow` | BUY | 0.005–0.015（合法，执行时 HOLD） |

### 消融得到的三条结论

1. **`no-default` 证伪**：目录里删掉 `default X` 塌缩不变 → 不是默认值锚定。
2. **`regime-first` 是方向**：system prompt 要求"先诊断 regime 再选模板"，方向随 regime 翻转
   （bearish→SELL）、模板从 1 变 3。
3. **quiet 是唯一失败点，根因是 DSL 无 HOLD**：quiet 市场模型想表达"极弱触发"，挑 `trend_follow`
   但 θ=0.001 < 0.002 下限，被 range 检查拒掉（6/20）。执行器本身会 HOLD，所以正确做法不是扩
   schema，而是让模型选**合法且保守**的 θ。

### regime-v2 的两个改动（相对 regime-first）

- system 加一句：**"The threshold must stay inside the template's listed allowed range, even
  when the signal is weak."**
- user 加一句：**"A quiet or sideways market does not force a tiny threshold … a conservative
  valid theta that keeps the trigger dormant is fine."**

### 附带发现

模型在 guided 下**从不写 `reasoning_text`**（该字段可省略），所以多样化是 system prompt 驱动的，
不是 chain-of-thought 驱动。`regime-v2` 的 regime 分离与 `regime-first` 相同，证明这两句话只修
quiet 的 θ，没有引入新的选择偏差。

### 作业与成本

| 作业 | 内容 | 耗时 |
|---|---|---|
| `776277` | 小范围 N=6（3 变体）验证链路 | 1:29 |
| `776284` | 全量 N=20（3 变体） | 1:20 |
| `776299` | 小范围 N=6（4 变体，含 regime-v2） | 1:30 |
| `776324` | 全量 N=20（4 变体，确认 regime-v2） | 1:26 |

合计约 6 GPU·min。预算 19200 未动。

### 生产 prompt 迁移（A6 配置矩阵的前置）

`regime-v2` 的两句话已写进生产 `agent/planner/prompt.py`，并顺手加了版本常量
`PROMPT_VERSION = "planner-prompt/1.1"`（`catalogue_hash` 只管模板，之前 prompt 无版本，
见 §1.3 的版本契约原则）。**消融脚本冻结了 1.0**：`scripts/experiments/a6_ablation.py` 里 `baseline`/
`no-default` 两个对照改用本地 `_LEGACY_SYSTEM` + `_legacy_messages()` 快照，不再 import 生产
`build_messages`——生产从 1.0 → 1.1 后，消融的历史对照仍保持 1.0 不变。测试
`test_production_prompt_matches_regime_v2` 锁死「生产 == regime-v2」，`test_baseline_is_frozen_legacy_prompt`
锁死「baseline 仍是 1.0」。285 测试通过、preflight clean。

---

## 5.8 A6 · 配置矩阵 A/B/C/L

### 交付物

`agent/profiles/`：

| 文件 | 内容 |
|---|---|
| `spec.py` | 三个旋钮（`PitMode` / `OutputContract` / `AnchorMode`）+ 四个冻结 profile + import 时检查 `reuse` 不变量 |
| `runner.py` | `produce()`（只读 pit/output）→ `Production`；`anchor()`（不调模型）→ `AnchorReceipt`；`run()` = produce + 可选 anchor |
| `anchoring.py` | `AnchorReceipt`、`Anchor` Protocol、`RecordingAnchor`（JSONL 回执，不碰网络）；名字用 `anchoring` 以免与导出的 `anchor()` 函数/子模块同名冲突 |
| `__init__.py` | 统一导出 |

### 四个配置（plan.md §B.3）

| 配置 | PIT | 输出契约 | 锚定 | `reuses` | 用途 |
|---|---|---|---|---|---|
| **A** | off | free text | none | — | 现状基线 |
| **B** | strict | typed `SignalPlan` | none | — | 隔离 PIT |
| **C** | strict | typed `SignalPlan` | commit | **B** | 完整系统 |
| **L** | **leaky** | typed `SignalPlan` | commit | — | 泄漏正对照 |

### 「C 复用 B」是结构性事实，不是注释

`produce()` 只读 `profile.pit` 与 `profile.output`，**绝不读 `profile.anchor`**；`Profile.production_knobs`
把这个约束写成类型层面的属性。B 和 C 的 `(pit, output)` 相同（import 时 `_check_reuse` 强制），
所以 `produce(B)` 与 `produce(C)` 是同一段计算、同一份字节；`test_b_and_c_produce_identical_artifacts`
用 `artifact_hashes()` 相等把它钉死。

C 的锚定是字面意义上的 `anchor(produce(B, ...), profile_id="C", ...)`：
`anchor()` 只吃已完成的 `Production`，不调用模型，所以锚定不可能扰动信号。

### 接口

```python
from agent.profiles import PROFILES, RunnerDeps, produce, anchor, run, RecordingAnchor

deps = RunnerDeps(
    model=...,               # ModelCaller.complete(messages, guided) -> str
    dataset_id=..., dataset_root=..., chain_id=1,
    cutoff_block_hash=..., entry_block=..., signal_timestamp=...,
    tool_layer=...,          # 仅 L 需要（strict=False）
    anchor=...,              # 仅 C/L 需要
)
prod = produce(PROFILES["B"], table, deps)        # Production(plan, result, record, ...)
resc = run(PROFILES["C"], table, deps)            # ProfileResult(production, receipt)
```

`Production.artifact_hashes()` = `{table_hash, plan_hash, signal_id}`，实验侧（E1/E2）直接用它做对照键。
`Production.leaks` 是 L 的越界记录（`method, params, block_number, cutoff, envelope_hash`）。

### L 的泄漏探针

L 的 `produce` 在产出计划后，经 `strict=False` 的 `ToolLayer` 发一条
`eth_getBlockByNumber(tag=cutoff+interval)`：越界照常放行、envelope 的 `block_number > cutoff`、
journal 记 `leaky: true`，并收进 `Production.leaks`。同一层改成 `strict=True` 时该探针会被
`PITViolation` 拒绝——`test_a_strict_layer_rejects_the_leak_probe` 证明 A6 的「PIT 开/关」旋钮确实可观测。

**诚实的边界**：A6 注入的是已构建好的 `MetricsTable`，所以 L 证明的是**机制**（越界查询能过闸并被记录），
不是「泄漏数据进入指标后抬高 IS 表现」的**因果效应**。后者需要真实抓取路径把泄漏 envelope 灌进表，
属 E2/H4，由 I1 接入。`Production.leaks` 就是验证器日后与 `tool_calls.jsonl` 对账的机器可读证据。

### 测试（22 个，全 CPU）

| 测试 | 证明 |
|---|---|
| `test_b_and_c_produce_identical_artifacts` | C 复用 B（同表同模型，`artifact_hashes` 相等） |
| `test_c_anchors_b_artifacts` / `test_run_c_writes_a_receipt` | C 的回执引用 B 的 `(dataset_root, plan_hash, signal_id)` |
| `test_run_b_does_not_anchor` / `test_run_a_never_anchors` | 非 COMMIT 配置不产回执 |
| `test_a_produces_free_text_and_no_plan` | A 无 plan/record；`DIRECTION/CONFIDENCE` 解析出可比方向与置信度 |
| `test_l_records_the_leak` / `test_a_strict_layer_rejects_the_leak_probe` | L 放行并记录；strict 层拒绝同一条查询 |
| `test_the_leak_does_not_perturb_the_decision` | 泄漏探针不改变 B/L 的 plan/record |
| `test_every_profile_reports_the_same_table` | 四条线同表，「同数据」受控 |
| `test_planner_schema_matches_the_exported_file` | 运行时的 guided schema 与 `schemas/json/planner-choice.schema.json` 一致 |

### 已定决策与限制

| 事项 | 决定 | 理由 |
|---|---|---|
| 锚定实现 | A6 用 `RecordingAnchor`（JSONL 回执）；真链上 `commitSignal` 留给 I1/C | 上链需要合约部署 + Sepolia 钱包；回执结构一致，`V_commit` 现在就能结构化测量 |
| A 的可比性 | 自由文本必须以 `DIRECTION=<...> CONFIDENCE=<...>` 收尾 | 否则 A 的方向命中率无法与 B/C 对比，E2 无法算 |
| L 的锚定 | COMMIT | 泄漏信号也要能被验证器检出（H4） |
| A' | 不做 | 3 周周期；A-vs-B 的输出契约与 PIT 混淆在报告中承认（plan.md §B.3） |

---

## 5.9 I1 · 端到端编排（rule → LLM 同一管线）

### 交付物

| 文件 | 内容 |
|---|---|
| `agent/orchestrator.py` | `SignalRequest` / `produce_signal` / `run_signal` / `write_bundle` / `write_run_directory`；`PlanSource` 协议 + `RuleSource` / `LLMSource`；`RecordingSubmitter`；`attach_table` |
| `agent/llm/client.py` | `VLLMCaller`（`ModelCaller` 的生产实现）+ `build_body`（F4 请求形状的唯一出处） |
| `scripts/pipeline/i1_run.py` | 从 B9 回放窗口逐 (cutoff, asset) 跑完整管线：重建 envelope → 解码 → 建表 → 产信号 → 记录承诺 → 写 run 目录；可选 `--verify`（C7 式实时 RPC） |
| `scripts/pipeline/i1_demo.py` | 一条命令的离线演示：合成数据集 → A/B/C 三种配置 → 写 run 目录 → C 交真验证器 → 打印 verdict |
| `scripts/pipeline/i1_gpu_demo.py` | 真实数据 + 真模型的**打点演示**：15 步中间产物全部落盘（`steps/*.json` + `trace.jsonl`）并逐条回显 |
| `scripts/slurm/i1_gpu.slurm` | 单卡作业：preflight → vLLM（`retool`）→ 真实管线（`m5017`） |
| `scripts/pipeline/i1_replay_from_dataset.py` | 从 B7 发布的父数据集切出一个 B9 回放点（文件版 `data.replay.select`，产出必须正好 2,894 个 envelope） |
| `scripts/pipeline/i1_fetch_real.py` | 备用：无发布数据时，从公共归档 RPC 现场抓一个窗口（带 `fetched.jsonl` 断点续传） |

### 管线

```
DatasetManifest + MetricsTable
   │  PlanSource: RuleSource(冻结规则) | LLMSource(A6 profile B/C/L)
   ▼
SignalPlan → execute() → ExecutionResult → build_signal_record() → SignalRecord
   │                                              │
   │ verifier.ledger.build_chain_commit()          │
   ▼                                              ▼
ChainCommit(11 参数 + calldata)          run-record/1.0
```

`produce_signal` 不碰 I/O；`run_signal` 只多两个注入点（`LedgerSubmitter`、验证回调）；落盘全部集中在 `write_run_directory`。

### 四条结构约束（每条都消除一类 bug）

1. **一张表、一个 cutoff**：`SignalRequest.__post_init__` 拒绝 `table.as_of_block != manifest.cutoff_block`、资产不在 `manifest.assets`、`entry <= cutoff`。用数据集未承诺的表算信号，是 PIT 论证唯一不能承受的失败。
2. **指标表属于数据集**：`write_bundle` 要求 `manifest.files[]` 含 `artifacts/metrics_table.json`，且逐文件校验摘要；不会「顺手补进去」（那会改变已承诺的 `dataset_root`）。需要补时用 `attach_table()` 显式做，且在被承诺**之前**。这就是 C 线 §10.3 的要求。
3. **规划源是接缝不是分支**：plan.md §E.4 从手写规则切到 LLM，两者都是 `PlanSource`，下游完全不知道谁产出的计划——承诺与验证是**同一段代码**。
4. **锚定是注入的**：`run_signal` 接受 `LedgerSubmitter` 与验证回调，默认不碰网络。`RecordingSubmitter` 给回放信号一个合法承诺高度（`max(entry, cutoff+finality)`）与单调 trialIndex。

### run 目录（`write_run_directory`）

```
<out>/<config>/<run_id>.json             run-record/1.0 —— eval.replay 的输入
<out>/commits/<config>/<run_id>.json     11 个链上参数 + calldata + source/prompt_version
<out>/bundles/<config>/<run_id>/         manifest.json + envelopes/ + artifacts/{plan,signal,metrics_table}.json
```

bundle 放在 `<config>/` **之外**是刻意的：`eval.records.load_run_dir` 会递归解析配置目录下所有 `*.json`，bundle 放进去会被当成 run record 解析失败。

### 怎么跑（演示）

```bash
python scripts/pipeline/i1_demo.py --out runs/i1-demo      # 或 make i1-demo
python -m eval.replay --runs runs/i1-demo --out runs/i1-demo/eval --synthetic
```

第一条不需要 GPU / 私钥 / 网络，会在 `runs/i1-demo/` 写出 A/B/C 三份 run record、C 的 commit 与 bundle，并用 C 线真验证器打印 `verdict=complete`。第二条把这三份记录喂给 I2 的评估，验证 I1→I2 的格式契约。两者产出都是**合成数据**，脚本会自己打印警告。

### 真实 GPU 演示（打点）

`produce_signal` / `run_signal` 接受可选的 `trace(step, payload)` 回调；回调不改变任何决策，只把边界上的 JSON-ready 载荷交出去。演示脚本用它把整条链路写成 15 个文件：

| # | 步骤 | 载荷 |
|---|---|---|
| 01 | `dataset` | dataset_id / root / cutoff / entry / horizon / 文件数 |
| 02 | `envelopes` | 原始 RPC 答案（方法、块高、参数、响应大小与预览） |
| 03 | `decoded` | snapshots / swaps / borrow_rates / 流动性变化 |
| 04 | `table` | 15 列最新值与单位、`table_hash`、完整 payload |
| 05 | `prompt` | **喂给模型的原始 messages + guided schema** |
| 06 | `model_response` | 原始补全内容 + 延迟 |
| 07 | `plan` | `PlanChoice` + 物化后的 `SignalPlan` + `plan_hash` |
| 08 | `result` | `ExecutionResult`（status/direction/confidence/evidence） |
| 09 | `record` | `SignalRecord`（`signal_id` 与它绑定的哈希） |
| 10 | `commit` | 11 个 `commitSignal` 参数 + calldata |
| 11 | `submission` | 记录下来的承诺高度、trialIndex、tx hash |
| 12 | `bundle` | 写给第三方的文件与字节数 |
| 13 | `verification` | L0–L3 逐项检查、verdict、notes |
| 14 | `run_record_final` | 承诺与验证后的最终记录 |
| 15 | `artifacts` | 所有产物路径与大小 |

```bash
# 在 SuperPOD 上（单卡）
sbatch scripts/slurm/i1_gpu.slurm
# 覆盖数据路径：I1_DATABASE=... I1_REPLAY=... I1_CAS=... sbatch scripts/slurm/i1_gpu.slurm
```

产物在 `/scratch/.../runs/i1-gpu-demo/<run_id>/`：`trace.jsonl`、`steps/*.json`，以及标准 run 目录（records / commits / bundles）。

**验证的诚实边界：** 回放不发交易，所以 settlement 链是 `recorded-settlement`（单块合成头）；数据链默认用同一批 envelope 构建的 `RecordedChain`，报告会写 `same_capture=true`。传 `--data-rpc/--independent-rpc` 可换成两个真实 RPC 端点。

### 真实数据 + 真实模型（2026-11-15，SuperPOD 作业 782414）

从 B7 公开 release 下载并校验 IS 数据集（54,864 文件，`dataset_root` 0x154d… 与文档一致），
切出 cutoff #0（18,259,265）的回放点——**2,894 个 envelope，与 B9 完全一致**——然后在单张 H800 上跑真实模型：

| 项 | 值 |
|---|---|
| dataset | `weth-wbtc-is-v1-c18259265`（362 快照 / 19,121 swaps / 1,341 流动性事件） |
| cutoff / entry / horizon | 18,259,265 / 18,259,365 / 7,200 |
| table | 74 samples，`table_hash` 0xf7fc… |
| prompt | `planner-prompt/1.1`，guided JSON |
| model | `qwen2.5-7b-instruct`，**7.854 s** |
| choice | `trend_follow` / BUY / θ=0.01；"Bullish as 12h price momentum is positive." |
| plan_hash / signal_id | 0x50addcaa… / 0x87021dc0… |
| result | OK / BUY / confidence 0.0153（f1=0.025317） |
| commit | 11 参数 + 484 B calldata；承诺块 18,259,365，trialIndex 1 |
| verification | **complete**（L0 12 / L1 5,792 / L2 7 / L3 9 项检查） |

rule 源在同一数据集上也得到 `complete`（先在本地 CPU 验证）。17 步打点见
`runs/i1-gpu-demo/<run_id>/steps/`；`trace.jsonl` 是同一份流。

这一步暴露并修复了上面的「文件摘要两种约定」。

### 全量回放（rule 源，IS + OOS，104 信号/配置）

```bash
python scripts/pipeline/i1_replay_all.py --dataset runs/b1/is-dataset-v1 --window is \
  --config B --source rule --out runs/replay-final
python scripts/pipeline/i1_replay_all.py --dataset runs/b1/oos-dataset-v1 --window oos \
  --config B --source rule --out runs/replay-final
python scripts/pipeline/i1_replay_all.py --reuse-b runs/replay-final --window is --out runs/replay-final
python scripts/pipeline/i1_replay_all.py --reuse-b runs/replay-final --window oos --out runs/replay-final
python -m eval.replay --runs runs/replay-final --out runs/replay-final/eval
```

| 项 | B | C |
|---|---|---|
| 信号 | 104（52 IS + 52 OOS） | 104 |
| 承诺 | 0（不锚定） | 104；**全部复用 B 的产物**（`same_as_b` 104/104） |
| `V_complete` | 0 | **1.000** |
| IS / OOS 命中 | 73.3% / 66.7% | 73.3% / 66.7% |
| 延迟 | — | 100 块（中位） |
| trialIndex | 1 … 104 | 与 B 相同 |

`eval.replay` 的表格与 B 线验收记录的规则组合（IS 73.3% / OOS 66.7%）一致。
C 的每一个 `signal_id` 都与 B 相同，证明「C 复用 B」在批量尺度上成立。

本轮顺带修掉的问题（对应 `docs/remaining_todo.md` §6）：前瞻收益从父数据集计算、
承诺回执带区块时间戳、`trials.json` 持久计数（B 的决策也占一个 trial）、
B 不再被错误锚定、跑批前 warmup、文件清单单独落盘、预算上限可配置。

### 验收证据

`tests/test_orchestrator.py::test_bundle_passes_the_verifier_end_to_end`：拿项目自带的合成自洽数据集（`verifier.demo`），经**本编排器**重跑，交给 **C 线真验证器**，得到 `verdict == "complete"`。这就是 I1 验收「验证器对全部信号输出 true」的离线证据。
另有 `test_run_record_matches_the_eval_format` 用 `eval.records.SignalOutcome.from_dict` 双向钉死记录格式，`test_run_directory_layout_is_what_i2_reads` 用 `load_run_dir` 证明 I2 能直接消费。

### 测试（I1 26 个 + 模型客户端 7 个，全 CPU）

| 覆盖 | 要点 |
|---|---|
| 请求绑定 | 异 cutoff 表 / entry≤cutoff / 未知 config 全部拒绝 |
| 生产 | 记录绑定计划与数据集；计划绑定错误块被拒；forward_return 为十进制字符串 |
| 双源 | `RuleSource` 走同一执行器；`LLMSource` 用桩模型规划，`prompt_version` 记录为 `planner-prompt/1.1`；free-text profile 被 LLMSource 拒绝；deps 错位被拒 |
| 锚定 | 默认 `max(entry, cutoff+finality)`；太靠近 cutoff 被拒；trialIndex 单调 |
| 文件 | 缺 `attach_table` 被拒；多/缺文件被拒；字节篡改被拒 |
| 端到端 | 编排器产物过真验证器；事后篡改表被验证器抓到 |
| 模型客户端 | guided_json 请求字段、无请求级 backend、4xx 不重试、5xx 重试 |

### 已定边界与跨线事项

| 事项 | 说明 |
|---|---|
| `dataset_root` 与 B9 不同 | `points.json` 的 root 只覆盖 envelope；I1 发布的 bundle 把指标表也纳入 `files[]`，root 随之改变。**I2 应消费 I1 的 bundle，不要拿 `points.json` 的 root 对账**；这也等于把 §10.3 的缺口在 I1 侧补上（建议 B 线正式发布时同步） |
| L 配置 | `LLMSource` 可跑 L profile 的规划，但**泄漏注入实验**仍由 `eval.injection` 负责（它构造的是真正带越界 envelope 的 bundle）；I1 不重做 |
| 真实上链 | `RecordingSubmitter` 只记录承诺；发 `commitSignal` 是 I3（`verifier.ledger.LedgerSubmitter` + 钱包）。`--verify` 是 C7 式实时检查，不是本地证明 |
| **文件摘要两种约定（跨线 bug）** | Track B 的 `data.cas` 把 `envelope_hash()`（不含 `provider`/`fetched_at`）写进 `files[].sha256`；Track C 的 `verifier.demo` 用文件字节哈希。B7 发布的数据集全是前者。I1 联调时二者冲突：`write_bundle`/L1 只查字节哈希 → 真实数据集必然 `HASH_MISMATCH`。已在 `agent/orchestrator._file_matches` 与 `verifier/levels._file_digest_matches` 同时接受两种，并加回归测试。**需 C 线（张沛）review 这个改动** |
| 每 (cutoff, asset) 一份 manifest | 每个资产的指标表不同，所以 bundle 里只含该资产的表；envelope 集合仍是父数据集的全集（暂未按池子裁剪，L1 抽样时再优化） |

---

## 5.10 A 配置 + LLM 全窗口 + 评审建议的扩展（2026-11-26）

### 全窗口回放：A / B / C（真实数据，104 信号/配置）

作业 `815812`（LLM B/C）与 `819080`（A）：

| config | signals | committed | `V_complete` | IS hit | OOS hit | gap [95% CI] |
|---|---:|---:|---:|---:|---:|---|
| A（自由文本） | 104 | 0 | 0.000 | 62.5% | 50.0% | +12.5 pts [−18.1, +43.1] |
| B（LLM 计划） | 104 | 0 | 0.000 | 57.6% | 46.2% | +11.4 pts [−17.3, +39.1] |
| C（B + 上链） | 104 | 104 | **1.000** | 57.6% | 46.2% | +11.4 pts |
| rule 基线 | 104 | — | — | 73.3% | 66.7% | +6.7 pts |

**三条诚实的结论：**

1. **LLM 确实在适应**：IS 用了 4 个模板（carry 19 / mean-reversion 13 / trend 12 / volume 8），OOS 也是 4 个（trend 16 / carry 15 / mean-reversion 11 / volume 10）；θ 分布很散（0.002–1.72），不是默认值锚定。
2. **上链是免费的**：C 在 104/104 个 `signal_id` 上复用 B，`V_complete=100%`，质量零差异。
3. **H3 不成立、LLM 不如规则基线**：A 的 IS−OOS 差距 12.5 个百分点、B 是 11.4，CI 大幅重叠 → PIT 没有缩小差距；LLM 的 IS 命中率 57.6% 低于规则基线的 73.3%。两者都如实报告，不做显著性声明。

### 评审建议 → 已交付

| 建议 | 实现 | 测试 |
|---|---|---|
| write strategy code, not place trades | `agent/planner/codegen.py::plan_to_code` 把计划渲染成可读 Python | 4 条 |
| APIs so DeFi bots can use | `agent/cli.py`：`plan-to-code` / `execute`（调用同一个纯执行器） | 2 条 |
| adaptive template / agent-loop tuning | `scripts/pipeline/agent_tune.py`：LLM 在 IS 上迭代 6 轮，冻结最优 | 2 条 |
| A 配置数据缺口 | `scripts/pipeline/i1_replay_a.py`：free-text 全窗口 | — |

`agent_tune` 第一次跑时 6 轮全被拒：prompt 里漏了模板目录（θ 允许范围），模型给出 0.75 / −0.65 这类越界值。把 `render_catalogue()` 放进 system prompt、并在历史里回显拒绝原因后重跑。

**第二次（作业 `819102`）6 轮全部有效**，每轮试一个模板，在 26 个 IS cutoff 上评估：

| 轮次 | 模板 | θ | 交易数 | 命中率 |
|---|---|---:|---:|---:|
| 1 | `flow_pressure` | 1.5 | 3 | **66.7%** |
| 2 | `volume_spike` | 1.8 | 7 | 42.9% |
| 3 | `trend_follow` | 0.01 | 6 | 33.3% |
| 4 | `mean_reversion` | 0.005 | 11 | 27.3% |
| 5 | `liquidity_shock` | 0.1 | 6 | 33.3% |
| 6 | `confirmed_breakout` | 0.005 | 4 | 50.0% |

冻结第 1 轮。**注意：每个候选只触发 3–11 次，命中率噪声极大，这只是一个「agent 能自己调参」的机制演示，不是性能结论。**

## 6. 阻塞项（需要人决定）

### B1 · 主模型改为 Qwen2.5-7B-Instruct（Llama 授权不可得）

计划的 D8 原定 `meta-llama/Llama-3.1-8B-Instruct` 为主模型，理由是模型卡明确写 cutoff = 2023-12，IS/OOS 论证最硬。但它是 HF gated repo，且**授权无法取得**（HTTP 401；不是 token 配置问题）。**已定：改用 `Qwen2.5-7B-Instruct`，D8 与 §E.1.1 已同步修改。**

这一改动对设计的影响，逐条说清楚：

| 项 | 影响 |
|---|---|
| IS/OOS 窗口 | **不变**。2023 Q4 仍在训练期内，2025 Q4 仍在其后。计划表本来就为 Qwen 写好了这一行（cutoff「2024 年」→ IS 保持 2023 Q4） |
| cutoff 的精度 | **变弱**。Llama 给到月（2023-12），Qwen 官方只给到年（「2024」）。报告只能声明"2023 Q4 在训练期内、2025 Q4 在其后"，不能给出更细边界；因此 IS/OOS 差不能被解读为"精确的泄漏边界" |
| A0 实测 | **更强**。Qwen 在 guided JSON 下 20/20，unguided 0/20——主模型本来就是唯一跑通过 schema 的模型 |
| 跨模型稳健性检查 | **已定不做**（2026-11-09）。3B 抽查要额外作业与 50–100 GPU·min，而方案本来就不做显著性主张；报告 limitation 明写"单模型，未做跨模型复现" |
| 报告写法 | 必须在 limitation 里写明：模型权重不在审计面内，且主模型 cutoff 只有年粒度。这本来就是 §"What this will and will not show" 的内容 |

一句话：**没有阻塞，损失的是 cutoff 的精度和一次跨模型对照，不是实验本身。**

### B2 · Gate 0 还需要三人 review

G2 的验收标准写在计划里是"三人 review；每组 3 正例 / 3 反例"。正反例我已经写成测试（共 87 条），但**张歆洁和张沛需要确认**：

- 张歆洁：`DataEnvelope` 的字段（尤其 `params` / `response` 是否够存 `eth_getLogs` 分页结果）与 `dataset_root` 公式。**→ 实质已被她的 Track B 实现回答**（见 §8.1）：`origin/xinjie/track-b` 的 B1–B4 用 `DataEnvelope.params/response` 装日志分页、用冻结的 `dataset_root` 公式出 root，300 块真实试跑 + 290 测试通过。缺的只是她正式说一句"确认"。
- 张沛：**F1 的 `signal_id` ABI 编码变更**——这条不确认，C1 写出来的合约会和链下对不上。**仍无进展。**

---

## 7. 下一步（按 A 线任务表）

| 编号 | 任务 | 计划日期 | 依赖 |
|---|---|---|---|
| A0 | 收 A0 结果，记 cutoff 与 `model_id` | 11-11 ~ 11-12 | ✅ 已完成 |
| A1 | PIT 工具层（唯一 RPC 入口 + cutoff guard + `tool_calls.jsonl`） | 11-13 ~ 11-15 | ✅ 已完成（§5.2） |
| A2 | 6 个基础指标 + 派生量 | 11-14 ~ 11-16 | ✅ 已完成（§5.3） |
| A3 | `MetricsTable` 确定性构建器 | 11-17 | ✅ 已完成（§5.4） |
| A4 | Planner（6–8 个模板 + guided JSON） | 11-18 ~ 11-20 | ✅ 已完成（§5.5）；guided 20/20 |
| A5 | 执行器实现 | 11-20 ~ 11-22 | ✅ 已完成（§5.6）；G4 返回类型拆分为 `ExecutionResult` + `build_signal_record` |
| A6 | 配置矩阵 A/B/C/L | 11-23 ~ 11-24 | ✅ 已完成（§5.8）；先做 prompt 消融（§5.7） |
| I1 | 端到端编排：rule-plan → LLM-plan 切流，把 A6 profile 接到真实抓取/验证 | 11-24 ~ 11-25 | ✅ 已完成（§5.9）；A6, B 线数据 |
| R5 | 局限、伦理、结论（英文） | 11-26 ~ 11-27 | **下一个**；骨架已起草，数字等 I2/I3 |

**A4 的一个额外测试项（由 F2 引出）：** 7B 模型在 guided JSON 下输出**字符串阈值**的稳定性要单独统计，不计入总通过率。
首次作业 `765534` 的 0/20 就是这一项的真实失败（F6）；修复后 θ 稳定在 `0.020000000`，规范化后与 unguided 一致。

---

## 8. 待办清单（2026-11-12 整合）

按"我的 A 线 / 跨线联动 / 阻塞项 / Track B 回填"四块归拢，随进展更新。

### 8.1 队友分支审查记录

`origin/xinjie/track-b`（张歆洁）已审，**未合并**。基于 `6432078`，4 个提交，对 `main` 是干净快进：

| 提交 | 内容 |
|---|---|
| `2e9f86f` | B1 抓取器 + B2 CAS + B3 清单 + B4 PIT |
| `a97f23f` | B6 解码器 + B8 数据字典 + Track B 交接文档 |
| `fa6bff0` | I3 每日 live 运行脚本 |
| `ebe78af` | RPC 对 HTTP 408 重试 |

- 临时 worktree 全量测试 **290 passed**（同一 `.venv`），比交接文档写的 286/1skip 多出 B6 的 4 条——B6 已提交但交接文档没更新。
- **零文件重叠**：只新增 `data/`、`scripts/`、`docs/`、`tests/`，未碰 `agent/` 或 `schemas/`。
- **类型兼容已核对**：`data.quality.decode_inputs` 输出 `Swap(block_number, side, amount_base)` 与
  `PoolSnapshot(block_number, sqrt_price_x96, liquidity, decimals0, decimals1, base_is_token0)`，
  与 `agent/metrics/base.py` 逐字段一致；`data.manifest` 用 `schemas.canon.dataset_root` 出 root，
  正是 `build_signal_record` 校验并喂给 `signal_id` 的值。

### 8.2 我的 A 线（叶川）

| 事项 | 状态 | 说明 |
|---|---|---|
| A6 prompt 消融 | ✅ 已完成 | §5.7：`regime-v2` 胜出（20/20 accepted + regime 分离）。`no-default` 证伪、`baseline` 塌缩复现 |
| 生产 prompt 迁移 | ✅ 已完成 | §5.7：`regime-v2` 写进生产 `prompt.py` + `PROMPT_VERSION="planner-prompt/1.1"`；消融脚本冻结 1.0 快照保持对照稳定 |
| A6 配置矩阵 A/B/C/L | ✅ 已完成 | §5.8：`agent/profiles/`（spec/runner/anchor）+ 22 个 CPU 测试。C 复用 B 为结构性事实；L 越界被记录 |
| I1 端到端编排 | ✅ 已完成 | §5.9：`agent/orchestrator.py` + `scripts/pipeline/i1_run.py` + `agent/llm/`；26 个 CPU 测试，含编排器产物过真验证器 |
| R5 局限/结论 | **下一个** | 英文骨架 `report/R5_limitations.md`；结论数字等 I2/I3 |

### 8.3 跨线联动待办

| 事项 | 责任线 | 状态 | 说明 |
|---|---|---|---|
| `borrow_rate` 标度核对 | A ↔ B6 | ⬜ 待联调 | B6 `decode_inputs` 返回 `borrow_rates: dict[int,int]`（原始 ray 单位），A2 定义按 1e27 处理。联调时确认是同一套标度，别重复除一次 |
| C5 返回类型适配 | C | ⬜ 待转告 | §5.6：验证器拿 `ExecutionResult` 逐字段比对，`ExecutorError` 是管线失败不是 HOLD，`signal_id` 用 `build_signal_record` 不自己重算 |
| B10 返回类型适配 | B | ⬜ 待转告 | 基线拿到 `ExecutionResult` 不是 `SignalRecord`；出记录须显式给 `entry_block` 与时间戳 |
| B6/B8 全量质量验收 | B | ⬜ 待正式数据 | 试跑解码 173 笔 Swap / 3 条流动性 / 每资产 3 快照通过；正式 IS/OOS 全量解码待回填完成 |

### 8.4 阻塞项（等人）

| 事项 | 责任线 | 状态 |
|---|---|---|
| F1 `signal_id` ABI 编码确认 | 张沛 | ❌ 无进展；不确认则 C1 合约与链下对不上 |
| `DataEnvelope` 字段 + `dataset_root` 公式确认 | 张歆洁 | 🟡 实质已被 track-b 实现回答，缺正式确认 |

### 8.5 Track B 回填状态（2026-11-11 交接快照）

| 窗口 | 区间 | 预期记录 | 进度 |
|---|---|---:|---|
| IS（2023 Q4） | 18,223,165–18,908,894 | 54,864 | 1,102 条（交接快照，仍在跑） |
| OOS（2025 Q4） | 23,450,444–24,136,052 | 54,856 | 未启动 |

- 公共 dRPC、每页 100 块、4 req/s。两窗口预计约 35 小时；日志在 `runs/b1/backfill.log`（机器本地，含凭据不入库）。
- 正式清单（IS/OOS 完整 root）要等回填结束 + `scripts/build_manifest` 导出。
