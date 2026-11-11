# MSBD5017 Track B 交接

交接人 **张歆洁** · 2026-11-11（香港时间）

## 1. 分支与工作区

- 工作分支为 `xinjie/track-b`，远端为 `origin/xinjie/track-b`。
- B1–B4 已推送到提交 `2e9f86f`，基于 `main` 的 `6432078`。截至交接检查，个人分支尚未合并到 `main`。
- B6 和 B8 草稿目前是这台机器上的未提交文件，分别为 `data/quality.py`、`tests/test_data_quality.py`、`docs/data_dictionary.md`。换到另一台机器前，需要先提交并推送这些文件及本交接文档，或单独传递它们。
- 项目从 `MSBD5017_Project/` 根目录运行。本机 `.venv/bin/python -m pytest` 最近一次完整验证为 **286 通过、1 跳过**，包含本地 B6 测试。

## 2. 已完成的实现和验证

| 任务 | 代码或产物 | 当前状态 |
|---|---|---|
| **B1 链上抓取** | [抓取器](../data/fetcher.py)、[回填入口](../scripts/backfill.py)、[实测记录](b1_backfill.md) | 支持固定分页、重试、限速和 SQLite 续跑。300 块真实试跑写入 24 条 envelope，续跑跳过已保存的查询。90 天级吞吐验收及两个季度回填仍在进行。 |
| **B2 内容寻址存储** | [CAS](../data/cas.py) | 用 `envelope_hash` 去重，读回时重算哈希。试跑数据已验证写入、读回和篡改检测。 |
| **B3 数据集清单** | [清单构建](../data/manifest.py)、[SQLite 导出入口](../scripts/build_manifest.py) | 真实试跑数据生成了 24 条文件记录的清单。打乱输入顺序后 root 一致，导出器会拒绝未完成的回填库。正式清单等待回填。 |
| **B4 时间点校验** | [PIT 校验器](../data/pit.py) | 用真实主网区块头验证了试跑清单，确认 64 块深度通过、63 块及错误区块哈希被拒绝。Sepolia 承诺路径已通过模拟测试，真实联调等待合约部署。 |
| **B6 解码与质量检查** | [解码器](../data/quality.py)、[测试](../tests/test_data_quality.py) | 本地实现可输出 Track A 的 `Swap`、`PoolSnapshot` 和 Aave 利率。试跑解码得到 173 笔 Swap、3 条流动性变动，每个资产各 3 组快照。已在两个窗口起点通过 RPC 检查代币顺序、精度和 Aave 代理实现。正式数据的全量质量验收待做。 |
| **B8 数据字典** | [数据字典草稿](data_dictionary.md) | 已列出合约来源、字段、单位和解码口径。正式附录随数据和版本定稿。 |

300 块试跑清单位于本机 `runs/b1/smoke-dataset-v1/manifest.json`，包含 24 条 envelope，root 为
`0x1e287b018a7f917321a9b1e17bd51291a4881a66b26cf0c6298e399adc1b83d1`。

## 3. 正在运行的正式回填

交接检查时，Codex 执行会话 `10832` 中的 **IS 回填**已写入 **1,102 / 54,864 条**，OOS 尚未启动。IS 成功退出后，同一命令会启动 OOS。这个计数是交接快照。

| 窗口 | 含 28,800 块预热的闭区间 | 本机 SQLite | 预期记录数 |
|---|---|---|---:|
| IS（2023 Q4） | 18,223,165–18,908,894 | `runs/b1/is.sqlite` | 54,864 |
| OOS（2025 Q4） | 23,450,444–24,136,052 | `runs/b1/oos.sqlite` | 54,856 |

- 当前用公共 dRPC、每页 100 块、4 请求/秒限速。实测 dRPC 的 100 块查询成功，500 块返回 HTTP 400。Alchemy 通过两个窗口的历史读取与 10 块分页，100 和 500 块分页失败。
- 35 小时是按 300 块串行试跑推算的两窗口总耗时。最终吞吐、错误率和 CU 估算以完整运行日志为准。
- 日志在 `runs/b1/backfill.log`。当前执行会话与本机环境绑定，保持机器唤醒和联网。接手前先看日志及数据库写入是否仍在推进。
- `runs/` 被 Git 忽略，包含数据库、日志、试跑产物及本机 RPC 配置文件 `runs/b1/rpc-url`。RPC 地址含凭据，通过本机配置或安全渠道交接。

### 检查进度

```sh
tail -20 runs/b1/backfill.log
.venv/bin/python - <<'PY'
import sqlite3
from pathlib import Path

for name in ("is", "oos"):
    path = Path(f"runs/b1/{name}.sqlite")
    if path.is_file():
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
            count = db.execute("SELECT COUNT(*) FROM envelopes").fetchone()[0]
        print(name, count)
PY
```

### 中断后续跑

确认旧回填进程已退出，再对同一 SQLite 启动写入。沿用同一 provider 标签、页大小、窗口和输出路径，脚本会跳过已保存的查询。也可以在组里确认新的范围后，用新路径另跑一份。

```sh
export ETH_RPC_URL=https://eth.drpc.org
.venv/bin/python -m scripts.backfill is --provider drpc --page-size 100 --rps 4 \
  --output runs/b1/is.sqlite >>runs/b1/backfill.log 2>&1 &&
.venv/bin/python -m scripts.backfill oos --provider drpc --page-size 100 --rps 4 \
  --output runs/b1/oos.sqlite >>runs/b1/backfill.log 2>&1
```

回填成功后，按 [B1 记录](b1_backfill.md) 核对请求数、成功数和耗时。进程重启时合计各段日志里的请求数与估算 CU。

## 4. 接手后的任务

| 任务 | 回填期间可以做 | 正式验收或外部依赖 |
|---|---|---|
| **B5 双 RPC 抽查** | 用两个端点都支持的 10 块范围做同参数对照，记录格式差异和真实值差异。 | 组内确认查询口径后做计划里的 50 条抽样。 |
| **B6/B8 质量与字典** | Review 本地改动，把解码结果交给 A 线联调。 | 全量解码、质量检查并定稿字段和指标口径。 |
| **B7 数据发布** | 用试跑数据验证下载和重算 root 的流程。 | 生成并发布正式 IS/OOS 数据，由第三方凭公开 URI 取回和校验。 |
| **B9 回放数据集** | 固定样本块、查询集和版本，编写窗口构建入口。 | 用正式窗口生成独立 IS/OOS 清单和 root，交给 I2 历史回放。 |
| **B10 基线** | 接现有执行器接口，做 always-long、random、均线交叉三种策略，验证 cutoff 约束。 | 在正式 IS/OOS 数据上运行。 |
| **I3 短前瞻实验** | 确认每日 cutoff 和运行入口，联调 B4 的承诺校验。 | 依赖 Sepolia 合约与实际承诺记录。原计划 11 月 16 日启动。 |
| **R2/R3 英文报告** | 可先起草相关工作、信任模型和系统设计。 | 按最终查询、验证口径和实验结果更新。 |

## 5. 需要组长或 Track C 确认

1. **数据范围**。计划的正式验收是两个季度，历史回放每配置至少 100 条信号，IS/OOS 分开。若先做 7 天联调或缩小正式范围，需要同步更新实验验收口径。
2. **哈希与跨 RPC 规范**。当前 B3 用 `envelope_hash` 写入 `files[].sha256`，采用仓库冻结的 `dataset_root` 公式。试跑版本为 `queries/b1-raw/1`，保留原始 RPC 响应。正式查询版本、字段投影和分页边界要与 Track C 统一。
3. **B4 接口**。当前用数据链的 64 块确认深度，以及主网和 Sepolia 的区块时间戳判断跨链承诺顺序。入口约束沿用 schema 的 `cutoff ≤ entry < horizon_end`。真实 Sepolia 事件适配需和 Track C 联调。
4. **正式导出**。回填结束后，运行 `.venv/bin/python -m scripts.build_manifest --help` 查看入口。分别传入 IS/OOS 完整 SQLite、版本目录、`--dataset-id`、`--storage` 和已确认的 `--query-version`。
