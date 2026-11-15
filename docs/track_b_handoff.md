# MSBD5017 Track B 交接

交接人 **张歆洁** · 初版 2026-11-11，最后更新 2026-11-15 合并到 main 之后（香港时间）

下次接手先看第 1、2 节确认状态，再看第 5 节的注意事项。正式数据上的所有数字和复现命令在
[Track B 验收记录](track_b_acceptance.md)。

## 1. 当前状态一览

- **main**：Track B 已于 2026-11-15 合并进 `main`（合并提交 `4b8bd4b`）。合并后的 main 测试 342 通过、1 跳过（含叶川的 A6），`scripts/preflight.py` clean。
- **分支**：`xinjie/track-b` 继续保留，内容和 main 上的 Track B 部分一致，**多了本文件**。本文件是个人备忘，故意没有合进 main。
- **以后的改动**：在 `xinjie/track-b` 上改，改完再合一次进 main；合并时照这次的做法，把 `docs/track_b_handoff.md` 排除在外。只改本文件就留在分支上，不用合。
- **公开数据**：[`arianaxinjie/msbd5017-data`](https://github.com/arianaxinjie/msbd5017-data/releases/tag/data-v1) 的 Release `data-v1`。
- **本机数据**：`runs/` 约 2.7 GB，被 Git 忽略。回填的 SQLite 只存在这台机器上，换机器前要先备份（见 5.1）。

## 2. 任务完成情况

### 2.1 已完成

| 任务 | 代码 | 结果 |
|---|---|---|
| **B1 链上抓取** | [抓取器](../data/fetcher.py)、[回填](../scripts/backfill.py)、[续跑守护](../scripts/resume_backfill.py)、[实测记录](b1_backfill.md) | IS 54,864 条、OOS 54,856 条全部写入，和预期一致。合计约 40.5 小时、约 410 万 CU。 |
| **B2 内容寻址存储** | [CAS](../data/cas.py) | 去重、读回重算哈希、篡改检测都有测试。 |
| **B3 数据集清单** | [清单](../data/manifest.py)、[导出](../scripts/build_manifest.py) | IS root `0x154d1344…a982857e`，OOS root `0xbb5659d0…3dba757bb`。 |
| **B4 时间点校验** | [PIT 校验器](../data/pit.py) | 主网路径用真实区块头验证过。 |
| **B5 双 RPC 抽查** | [比较](../data/crosscheck.py)、[入口](../scripts/crosscheck.py) | 每窗口 25 条、共 50 条，与 Alchemy 逐字节一致。 |
| **B6 解码与质量检查** | [解码器](../data/quality.py)、[全量报告](../scripts/quality_report.py) | 两窗口、两资产的断言全部通过。 |
| **B7 数据发布** | [打包与校验](../data/publish.py)、[入口](../scripts/publish.py) | 已发布到公开 Release，在本机未登录状态下从公开链接下载校验通过。 |
| **B8 数据字典** | [数据字典](data_dictionary.md) | 已补充正式数据的质量结论。 |
| **B9 回放数据集** | [切分](../data/replay.py)、[入口](../scripts/build_replay.py) | IS、OOS 各 26 个 cutoff，每配置合计 104 个信号，每个 cutoff 一份独立 manifest。 |
| **B10 基线** | [基线](../agent/baselines/__init__.py)、[回放运行](../scripts/run_baselines.py) | 计划 §D.3 的六个基线全部完成，都走同一个 `execute()`。规则组合基线在 IS 上 48 选 1 后冻结，OOS 只运行冻结参数。 |

### 2.2 未完成

| 任务 | 现状 | 下一步 | 依赖 |
|---|---|---|---|
| **I3 短前瞻实验** | [`scripts/live_daily.py`](../scripts/live_daily.py) 和测试已就绪 | 部署后接链上承诺，每日运行两周，目标 ≥ 24 个信号 | Track C 的 Sepolia `SignalLedger` |
| **R2 相关工作** | 英文初稿在 [`report_r2_r3_draft.md`](report_r2_r3_draft.md)，文献论断都标了 `[TODO: verify]` | 逐篇读原文，核对后删掉标记；preprint 不能写成已发表 | 无 |
| **R3 信任模型与系统设计** | 英文初稿同上，Track B 部分按实际实现写完，合约和验证器段落标了 `[TRACK C]` | 和张沛对齐 `trust_model.md` 和 R1，再合成"方法"一章 | 张沛 |

### 2.3 要告诉组里的

- Track B 已经进 main，不用再请叶川合并。
- `DataEnvelope` 字段、`dataset_root` 公式、`borrow_rate` 单位都已确认，叶川待办里这几条可以划掉。
- 问张沛：正式 `query_version` 是否沿用 `queries/b1-raw/1`；Sepolia 合约什么时候部署；I2 回放节奏是否沿用现在的设定。

## 3. 复现命令

在 `MSBD5017_Project/` 根目录运行。OOS 把 `is` 换成 `oos`。

```sh
# B1 回填（中断后自动续跑；同一时间只能有一个写入进程）
.venv/bin/python -m scripts.resume_backfill
# B3 导出清单
.venv/bin/python -m scripts.build_manifest runs/b1/is.sqlite runs/b1/is-dataset-v1 \
  --dataset-id weth-wbtc-is-v1 --storage file:./runs/b1/is-dataset-v1 --query-version queries/b1-raw/1
# B6 质量检查
.venv/bin/python -m scripts.quality_report runs/b1/is.sqlite runs/b1/oos.sqlite
# B5 双 RPC 抽查（第二端点 URL 只从环境变量读取）
ETH_RPC_URL_2=... .venv/bin/python -m scripts.crosscheck runs/b1/is.sqlite runs/b1/oos.sqlite \
  --provider alchemy --log-page 10
# B7 打包与第三方校验
.venv/bin/python -m scripts.publish package runs/b1/is-dataset-v1 runs/b7/public/weth-wbtc-is-v1.tar.gz \
  --storage https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz
.venv/bin/python -m scripts.publish verify \
  https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz \
  --root 0x154d1344015a45be25d96686cffa78520c0620fb52730c147eb75b28a982857e
# B9 回放切分，B10 基线（规则组合只在 IS 上选一次，已冻结在 agent/baselines/rule_combo_v1.json）
.venv/bin/python -m scripts.build_replay is runs/b1/is.sqlite runs/b1/is-dataset-v1 runs/b9/is
.venv/bin/python -m scripts.run_baselines runs/b1/is.sqlite runs/b9/is
# .venv/bin/python -m scripts.select_rule_combo runs/b1/is.sqlite runs/b9/is  # 已跑过，勿重跑
```

## 4. 做的时候遇到的问题

| 问题 | 原因 | 怎么解决的 |
|---|---|---|
| 计划写 500 块分页，实际跑不了 | dRPC 的 500 块查询返回 HTTP 400；Alchemy 免费档只支持 10 块 | 改用 100 块分页，`b1_backfill.md` 有记录。**报告里要写明这处和计划不一致** |
| 回填中断了约 20 次 | 公共 dRPC 不稳定：TLS 记录层错误、截断响应、HTTP 308/408 | 这些错误改成重试；重试用完就以 `EX_TEMPFAIL` 退出，由 `scripts/resume_backfill.py` 等一会儿再续跑 |
| 找不到能免费读归档的第二个 RPC | publicnode、Ankr 要 API key，llamarpc 返回 525，merkle 被限流 | B5 用 `runs/b1/rpc-url` 里的 Alchemy（10 块分页）做第二端点 |
| 质量检查第一次报了 4 处异常 | 零额 Burn、WETH 单样本跌 12.85%、OOS WETH 流动性深度飙升 | 逐个查过都是真实数据：零额 Burn 是 LP 只领手续费；暴跌是 2025-10-10 的清算行情；深度飙升是剧烈波动时 LP 集中挂单。去掉了零额检查，结论写进了数据字典 |
| 包含 cutoff 的那一页日志越过 cutoff | 日志按回填起点每 100 块分页，cutoff 落在页中间 | 整页排除，不裁剪原始响应。所以回放数据集的 Swap 只到 `cutoff - 1`，状态快照到 `cutoff` |
| 项目仓库是私有的，Release 外人下载不了 | GitHub 私有仓库的附件需要权限 | 用自己账号新建公开仓库 `arianaxinjie/msbd5017-data`，只放数据 |
| 从 GitHub 下载 OOS 时中途断开 | 同样的 SSL 网络错误 | 重试一次就通过了。校验工具改成下载失败返回 2、校验失败返回 1，免得把断网误判成数据被改 |
| 自动模式的权限检查偶尔拒绝命令 | 提示 "classifier error"，属于临时错误 | 把长命令拆开分步重跑 |

## 5. 下次必须注意

### 5.1 数据与凭据

- **`runs/` 只在这台机器上**，包括两个回填 SQLite（约 1.1 GB）、导出的数据集、回放结果和日志。公开 Release 只有打包好的数据集，**没有 SQLite**。换机器或清理磁盘前，先备份 `runs/b1/is.sqlite` 和 `runs/b1/oos.sqlite`，否则 B9/B10 需要重新回填约 40 小时。
- **`runs/b1/rpc-url` 里有 Alchemy 的 API key**，不要打印、提交或贴到聊天里。第二端点只通过 `ETH_RPC_URL_2` 环境变量传入，脚本不会把它写进输出。
- 不要把 `runs/` 加进 Git。

### 5.2 改了什么就要重做什么

- **改 `query_version`、窗口或页大小**：要用新的 SQLite 路径重新回填，不能复用旧库，`backfill.py` 会拒绝配置不同的旧库。之后重新导出清单、重新打包，**发一个新的 Release（如 `data-v2`），不要覆盖 `data-v1`**，因为别人可能已经引用了旧的 root。
- **`storage` 不进 root**：只改存放链接时重新打包即可，root 不变，但归档的 SHA-256 会变，Release 说明和 README 里的归档哈希要一起改。
- **改 `data/replay.py` 或 `scripts/build_replay.py`**：`processing_code_hash` 会变，旧的回放 manifest 内容就对不上了，`write_once` 会报 "exists with different content"。要输出到新目录（如 `runs/b9-v2/is`），不要删旧目录硬覆盖。
- **改回放节奏常量**（`STRIDE_BLOCKS`、`ENTRY_DELAY`、`HORIZON_BLOCKS`、`HISTORY_BLOCKS`）：同上，而且要先和 I2 的负责人确认，这些常量决定每配置的信号数。

### 5.3 防泄漏

- **`outcomes.json` 里的前瞻价格不能进任何决策数据**。`run_baselines.py` 是先生成记录、最后才接收益；I2 也要照这个顺序。
- 回放模式的承诺一定晚于信号，所以"承诺先于结果"的强结论只能来自 I3 实盘，报告里要分开写。
- **不要重新选规则组合基线的参数**。`rule_combo_v1.json` 是 IS 上一次性选出来的，看过 OOS 后再改搜索空间或重选就是数据窥探。真要改，换 `SEARCH_VERSION` 并在报告里写明 trial 总数。
- 基线收益是没扣手续费的纸面毛收益，每窗口只有约 52 个样本，置信区间很宽，不能当显著结论用。

### 5.4 运行

- 同一个 SQLite 同一时间只能有一个回填进程写入。`resume_backfill.py` 用 `runs/b1/resume.lock` 加锁，直接跑 `scripts.backfill` 前要确认没有守护进程在跑。
- 续跑后的请求数和 CU 要把 `backfill.log` 里**各段**汇总加起来，单段汇总只是那一次进程的数字。
- zsh 不会自动按空格拆分 `$VAR`，给命令传多个文件时要直接写出来，或者用数组。
- **合并进 main 时排除本文件**：`git merge --no-ff --no-commit xinjie/track-b`，然后 `git rm --cached docs/track_b_handoff.md && rm docs/track_b_handoff.md`，跑完测试再提交。合并完记得 `git switch xinjie/track-b` 切回来，否则在 main 上看不到本文件。
  如果分支上改过本文件，合并时会报本文件"修改/删除冲突"，这是正常的，照样 `git rm` 掉即可。
- **不要把 main 合进 `xinjie/track-b`**（`git merge main` 或 `git pull origin main`）：main 的合并提交里删除了本文件，合回来时 git 会把它当成"main 删了这个文件"：分支上没改过就被直接删掉，改过就报冲突，选错了也会删掉。要用 main 上队友的新代码，在 main 上看，或者用 `git rebase` 前先备份本文件。
- 改代码后跑全量测试和 `scripts/preflight.py`，并用 `ruff check` 检查改过的文件。仓库里旧文件本来就有 lint 报错，跟我们这次改动无关，不用管。

## 6. 给其他线的接口

- **I2 历史回放**：`runs/b9/{is,oos}/points.json` 列出每个 cutoff 的 `dataset_id`、`dataset_root`、`cutoff_block_hash`、
  `entry_block` 和 `horizon_end_block`。`data.replay.select(db, config, cutoff)` 返回该 cutoff 可见的全部 envelope，
  接着 `decode_inputs` → `build_table` → profile runner 即可。前瞻价格在 `outcomes.json`。
- **A ↔ B6 `borrow_rate`**：解码器给原始 ray 整数，A2 除以 1e27 一次即可；全量结果 APR 在 0.14%–16.8%，单位一致。
- **基线和执行器**：基线走 `execute()` 得到 `ExecutionResult`，再由 `build_signal_record` 显式传入 `entry_block` 和区块时间戳生成记录。
