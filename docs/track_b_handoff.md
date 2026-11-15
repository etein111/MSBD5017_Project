# MSBD5017 Track B 交接

交接人 **张歆洁** · 初版 2026-11-11，更新 2026-11-15（香港时间）

## 1. 分支与工作区

- 工作分支为 `xinjie/track-b`，远端为 `origin/xinjie/track-b`，尚未合并到 `main`。
- 项目从 `MSBD5017_Project/` 根目录运行。2026-11-15 完整验证：`.venv/bin/python -m pytest` **307 通过、1 跳过**，`scripts/preflight.py` clean。
- `runs/` 被 Git 忽略，包含回填数据库、日志、导出的数据集和本机 RPC 配置文件 `runs/b1/rpc-url`。RPC 地址含凭据，通过本机配置或安全渠道交接。

## 2. 任务状态

正式数据上的数字与复现命令见 [Track B 验收记录](track_b_acceptance.md)。

| 任务 | 代码 | 状态 |
|---|---|---|
| **B1 链上抓取** | [抓取器](../data/fetcher.py)、[回填](../scripts/backfill.py)、[续跑守护](../scripts/resume_backfill.py)、[实测记录](b1_backfill.md) | ✅ IS 54,864 / OOS 54,856 条全部写入，两窗口合计约 40.5 小时、约 410 万 CU。 |
| **B2 内容寻址存储** | [CAS](../data/cas.py) | ✅ |
| **B3 数据集清单** | [清单](../data/manifest.py)、[导出](../scripts/build_manifest.py) | ✅ 正式 IS/OOS 清单已导出，root 见验收记录。`query_version` 暂用 `queries/b1-raw/1`。 |
| **B4 时间点校验** | [PIT 校验器](../data/pit.py) | ✅ 主网路径已验证；Sepolia 承诺路径等合约部署后联调。 |
| **B5 双 RPC 抽查** | [比较](../data/crosscheck.py)、[入口](../scripts/crosscheck.py) | ✅ 50 条样本（每窗口 25）与 Alchemy 逐字节一致。 |
| **B6 解码与质量检查** | [解码器](../data/quality.py)、[全量报告](../scripts/quality_report.py) | ✅ 两窗口两资产全部断言通过。 |
| **B7 数据发布** | [打包与校验](../data/publish.py)、[入口](../scripts/publish.py) | ✅ 已发布到公开仓库 [`arianaxinjie/msbd5017-data`](https://github.com/arianaxinjie/msbd5017-data/releases/tag/data-v1)，从公开 URI 下载校验通过。待组员独立复核一次。 |
| **B8 数据字典** | [数据字典](data_dictionary.md) | ✅ 已补充正式数据的质量结论。 |
| **B9 回放数据集** | [切分](../data/replay.py)、[入口](../scripts/build_replay.py) | ✅ IS/OOS 各 26 个 cutoff，每配置合计 104 信号，每个 cutoff 一份独立 manifest。 |
| **B10 基线** | [基线](../agent/baselines/__init__.py)、[回放运行](../scripts/run_baselines.py) | ✅ 五个固定基线在 IS/OOS 上跑通；IS 选参的规则组合基线留给 I2。 |
| **I3 短前瞻实验** | [每日运行](../scripts/live_daily.py) | ⬜ 入口与测试已就绪，链上承诺依赖 Sepolia `SignalLedger`。 |
| **R2/R3 英文报告** | — | ⬜ |

## 3. 复现顺序

```sh
# 回填（中断后自动续跑）
.venv/bin/python -m scripts.resume_backfill
# 清单、质量、抽查
.venv/bin/python -m scripts.build_manifest runs/b1/is.sqlite runs/b1/is-dataset-v1 \
  --dataset-id weth-wbtc-is-v1 --storage file:./runs/b1/is-dataset-v1 --query-version queries/b1-raw/1
.venv/bin/python -m scripts.quality_report runs/b1/is.sqlite runs/b1/oos.sqlite
ETH_RPC_URL_2=... .venv/bin/python -m scripts.crosscheck runs/b1/is.sqlite runs/b1/oos.sqlite \
  --provider alchemy --log-page 10
# 发布与第三方校验
.venv/bin/python -m scripts.publish package runs/b1/is-dataset-v1 runs/b7/weth-wbtc-is-v1.tar.gz --storage https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz
.venv/bin/python -m scripts.publish verify https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz \
  --root 0x154d1344015a45be25d96686cffa78520c0620fb52730c147eb75b28a982857e
# 回放切分与基线
.venv/bin/python -m scripts.build_replay is runs/b1/is.sqlite runs/b1/is-dataset-v1 runs/b9/is
.venv/bin/python -m scripts.run_baselines runs/b1/is.sqlite runs/b9/is
```

OOS 把以上的 `is` 换成 `oos`。

## 4. 给其他线的接口

- **I2 历史回放（Track C / 叶川）**：`runs/b9/{is,oos}/points.json` 给出每个 cutoff 的 `dataset_id`、`dataset_root`、
  `cutoff_block_hash`、`entry_block` 和 `horizon_end_block`。`data.replay.select(db, config, cutoff)` 返回该 cutoff 的全部 envelope，
  可直接 `decode_inputs` → `build_table` → profile runner。前瞻价格在 `outcomes.json`，不要放进决策数据。
- **A ↔ B6 `borrow_rate`**：解码器给原始 ray 整数，A2 除以 1e27 一次即可；全量结果 APR 在 0.14%–16.8%，标度一致。
- **B10 返回类型**：基线走 `execute()` 得到 `ExecutionResult`，记录由 `build_signal_record` 显式传入 `entry_block` 与区块时间戳生成。

## 5. 需要组长或 Track C 确认

1. **哈希与跨 RPC 规范**：正式清单使用 `envelope_hash` 写入 `files[].sha256`、冻结的 `dataset_root` 公式和 `queries/b1-raw/1`。
   `DataEnvelope` 字段与 `dataset_root` 公式由本分支实现确认，可以从叶川的阻塞项里划掉。
2. **回放调度**：每 25,200 块一个 cutoff、入场延迟 100 块、horizon 7,200 块。若 I2 需要别的节奏，改 `data/replay.py` 的常量并重新生成。
3. **B4 / I3**：真实 Sepolia 事件适配需和 Track C 联调。
