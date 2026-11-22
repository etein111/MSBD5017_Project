# Track B 正式数据验收记录（2026-11-15）

正式 IS/OOS 回填完成后，B3、B5、B6、B7、B9、B10 均已在完整数据上跑通。本机产物都在被 Git 忽略的
`runs/` 下，复现命令见各节。

## B3 正式清单

```sh
.venv/bin/python -m scripts.build_manifest runs/b1/is.sqlite runs/b1/is-dataset-v1 \
  --dataset-id weth-wbtc-is-v1 --storage file:./runs/b1/is-dataset-v1 --query-version queries/b1-raw/1
```

| 数据集 | 文件 | 区块 | `dataset_root` |
|---|---:|---|---|
| `weth-wbtc-is-v1` | 54,864 | 18,223,165–18,908,894 | `0x154d1344015a45be25d96686cffa78520c0620fb52730c147eb75b28a982857e` |
| `weth-wbtc-oos-v1` | 54,856 | 23,450,444–24,136,052 | `0xbb5659d01647e4e1e64347a6c34aab7643ffb3459df26bf4b9ba8873dba757bb` |

查询版本沿用试跑的 `queries/b1-raw/1`，待 Track C 确认后如需更换，用新版本目录重新导出。`storage` 暂为本地路径，
不进入 root，发布时由 B7 改写。

## B5 双 RPC 抽查

`scripts/crosscheck.py` 从每个窗口按固定种子 5017 抽 25 条（日志页与合约调用各半），用第二个端点
（Alchemy，10 块分页）重读，比较块头、共识字段和原始响应。差异分为 `match`、`format`（大小写、非共识字段）、
`value` 和 `unavailable`，不把端点差异直接判为篡改。

| 窗口 | 样本 | match | format | value | unavailable |
|---|---:|---:|---:|---:|---:|
| IS | 25 | 25 | 0 | 0 | 0 |
| OOS | 25 | 25 | 0 | 0 | 0 |

50 条样本逐字节一致。结果在 `runs/b5/crosscheck.json`。第二端点 URL 从 `ETH_RPC_URL_2` 读取，不写入输出。

## B6 全量解码与质量检查

`scripts/quality_report.py` 对完整回填解码两个资产，并断言：快照每 100 块一个且无缺口、借贷利率与快照对齐、
价格在合理区间、相邻样本价格变动不超过 20%、活跃流动性非零、借款 APR 在 (0, 100%)、Swap 均在窗口内且数量为正。
四组全部通过，结果在 `runs/b6/quality-report.json`。

| 窗口 / 资产 | 快照 | Swap（买 / 卖） | Mint / Burn / 零额 Burn | 价格区间 | 最大单样本变动 | 借款 APR |
|---|---:|---|---|---|---:|---|
| IS WETH | 6,858 | 220,781 / 246,702 | 8,784 / 8,409 / 1,281 | 1,523.96–2,440.22 | 3.76% | 2.30%–16.81% |
| IS WBTC | 6,858 | 4,900 / 4,023 | 447 / 461 / 126 | 26,159–44,464 | 5.06% | 0.59%–1.57% |
| OOS WETH | 6,857 | 255,361 / 276,616 | 10,143 / 8,063 / 3,638 | 2,661.52–4,747.17 | 12.85% | 1.83%–2.57% |
| OOS WBTC | 6,857 | 18,014 / 16,083 | 3,565 / 2,063 / 2,785 | 81,538–125,906 | 7.73% | 0.14%–0.46% |

两处需要说明：

- **零额 Burn。** Uniswap V3 不接受零流动性的 Mint，所以零额事件全是 `Burn(0)`，即 LP 只结算手续费、不动仓位。
  它们不影响 `liquidity_change`（该指标来自 `liquidity()` 状态），解码器原样保留。
- **OOS 的 12.85% 单样本跌幅**在区块 23,550,144（2025-10-10 21:55 UTC），对应当天的全市场清算行情，WBTC 同一时刻跌 7.73%。
  这是真实行情，不是解码错误。同一天附近 OOS WETH 的活跃流动性深度最高到约 499 亿美元（中位数约 1.5 亿），
  是剧烈波动时 LP 集中挂单造成的，`liquidity_depth` 只衡量当前 tick 附近的深度，报告里需要写明。

**深度跳变与价格位移一起看（11-22 补）。** `quality_report.py` 现在额外输出相邻样本间最大的深度变动
（`max_depth_move`，按 `|后/前 − 1|`），以及同一步的价格与 tick 位移。这只是诊断项，不算失败：JIT 流动性
本来就会让深度大幅变动。四组的最大深度变动都是**上涨**，而且价格几乎没动，都是同块 JIT 挂单：

| 窗口 / 资产 | 最大深度变动 | 区块 | 同步价格变动 | tick 位移 |
|---|---:|---:|---:|---:|
| IS WETH | +755% | 18,736,465 | −0.15% | +15 |
| IS WBTC | +160% | 18,778,365 | +0.39% | +38 |
| OOS WETH | +23,874% | 23,564,044 | +0.26% | −26 |
| OOS WBTC | +397% | 23,635,744 | −0.41% | −42 |

另一类是 §6 第 12 条那次 −54%（IS WETH，18,258,365 → 18,258,665）：深度 27.9 亿 → 12.8 亿美元，价格
1,674.79 → 1,725.85（+3%），tick 202,085 → 201,785（300 个 tick）。这次是价格移出了集中区间。两类都不是
LP 撤离，也不是解码错误。`runs/b6/quality-report.json` 已按新字段重新生成，原有字段数值不变。

`borrow_rate` 标度：解码器输出原始 ray 整数，A2 的 `borrow_rate()` 除以 1e27，全量结果 APR 落在 0.14%–16.8%，
说明没有重复除。

## B7 发布与第三方校验

`data/publish.py` 生成确定性的 `.tar.gz`（成员排序、时间戳归零），同一数据集重复打包字节一致。
`python -m scripts.publish verify <URI> --root <root>` 只凭 URI 下载、解包、逐个重算 envelope 哈希、核对成员列表与 manifest 一致，
再重算 `dataset_root`。下载中断时返回码为 2，与校验失败（返回码 1）区分。

项目仓库是私有的，因此数据单独发布在公开仓库
[`arianaxinjie/msbd5017-data`](https://github.com/arianaxinjie/msbd5017-data) 的 Release
[`data-v1`](https://github.com/arianaxinjie/msbd5017-data/releases/tag/data-v1)。manifest 的 `storage` 写的就是下面的公开链接，
`storage` 不进 root，所以 root 与 B3 一致。

| 数据集 | 公开 URI | 大小 | 归档 SHA-256 |
|---|---|---:|---|
| IS | `https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-is-v1.tar.gz` | 78 MB | `0x072597b30c26d61b82d39b5164bb2ceee3b2499c1168d0510697f93d7e12bb72` |
| OOS | `https://github.com/arianaxinjie/msbd5017-data/releases/download/data-v1/weth-wbtc-oos-v1.tar.gz` | 87 MB | `0x06dc9ff27118a5862cfd9566b275291edc79f74ad02a5a89cebd4e6679372f13` |

2026-11-15 在本机未登录状态下从两个公开 URI 下载并校验，均通过，root 与 B3 一致。

## B9 回放数据集

`data/replay.py` 与 `scripts/build_replay.py` 按计划 §D.4 每资产每周 2 次，即每 25,200 块一个 cutoff。
每个 cutoff 前留 36,100 块历史（与 I3 相同，满足 z-score 预热），之后留 100 块入场延迟和 7,200 块 horizon。
每个 cutoff 有自己的 `DatasetManifest`，只包含该时点可见的 envelope：包含 cutoff 的那一页日志会越过 cutoff，因此整页排除，
不裁剪原始响应。

| 窗口 | cutoff 数 | 每配置信号 | 每个 manifest 文件数 | 输出 |
|---|---:|---:|---:|---|
| IS | 26 | 52 | 2,894 | `runs/b9/is/` |
| OOS | 26 | 52 | 2,894 | `runs/b9/oos/` |

两窗口合计每配置 104 个信号，与计划一致。`outcomes.json` 单独存放入场与 horizon 末的价格，不进入任何决策数据集。

## B10 基线

`agent/baselines/` 实现计划 §D.3 的五个固定基线：always-long、random（按资产和 cutoff 区块固定种子）、
MA 交叉（3600 块与 7200 块 `spot_price` 均线）、net-flow 动量（`net_flow_z` 超过 ±1）、流动性变化方向。
每个基线都是 `SignalPlan`，走同一个 `execute()`，只能读 cutoff 前的 `MetricsTable`；两侧基线用一对单侧计划，
记录绑定实际做出决定的那份计划。`scripts/run_baselines.py` 每个 cutoff 先重算并核对 `dataset_root`，再出记录，
最后才接上前瞻收益。

| 基线 | IS 命中率 | IS 平均带方向收益 | OOS 命中率 | OOS 平均带方向收益 |
|---|---:|---:|---:|---:|
| always-long | 50.0% | +0.46% | 40.4% | −1.06% |
| random | 51.9% | −0.13% | 57.7% | +0.87% |
| MA 交叉 | 51.9% | +0.33% | 59.6% | +0.57% |
| net-flow 动量（约 45% HOLD） | 65.5% | +1.02% | 57.1% | −0.31% |
| 流动性变化 | 57.7% | +0.31% | 53.8% | −0.34% |
| 规则组合（IS 选参，约 70% HOLD） | 73.3% | +1.84% | 66.7% | +1.01% |

这些是毛收益、未计费用的纸面结果，每格 N = 52（net-flow 和规则组合去掉 HOLD 后更少），置信区间很宽，只作为对照。

### 规则组合基线的选参记录

`agent/baselines/rule_combo.py` 在看结果前固定了搜索空间：主信号 4 种（`price_momentum` 3600/7200、`net_flow_z` 3600、
`liquidity_change` 3600），每种 3 个阈值；确认条件 12h `volume_z` 大于 0 或 1；方向为顺势或反向。共 **48 个 trial**。
`scripts/select_rule_combo.py` 只在 IS 上运行，目标是平均带方向收益最大，要求至少 15 笔非 HOLD 交易（48 个里 26 个合格），
平局按命中率、再按候选 id。

- 选中：`price_momentum@7200 > 0.005 且 volume_z@3600 > 1，顺势`（IS 15 笔，命中 73.3%，平均 +1.84%）。
- 参数冻结在 `agent/baselines/rule_combo_v1.json`，脚本拒绝覆盖已有的冻结文件，也拒绝在 OOS 上选参。
- 完整 48 个 trial 在 `runs/b9/is/rule_combo_trials.json`。合格 trial 的 IS 中位数为 −0.40%，顺势与反向两两镜像。
- OOS 上用同一组参数：18 笔，命中 66.7%，平均 +1.01%。

IS 结果是 48 选 1 的最优值，有选择偏差；做比较时应只看 OOS，或用 trial 数 48 做 DSR 校正。

## 仍需外部确认或外部依赖

1. 正式 `query_version` 是否沿用 `queries/b1-raw/1`（Track C）。
2. I3 实盘依赖 Sepolia `SignalLedger`（Track C）。
