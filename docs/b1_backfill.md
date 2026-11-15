# B1 链上数据抓取与吞吐实测

## 范围

抓取 Ethereum mainnet 上两个 Uniswap V3 池的 Swap、Mint、Burn 日志，以及每 100 块的
`slot0`、`liquidity` 和对应资产的 Aave V3 储备状态。窗口沿用实验配置草案，含 28,800 块预热，
区块范围为闭区间。

| 窗口 | 回填起点 | 终点 |
|---|---:|---:|
| IS（2023 Q4） | 18,223,165 | 18,908,894 |
| OOS（2025 Q4） | 23,450,444 | 24,136,052 |

日志分页从回填起点对齐，每池每页一个 `DataEnvelope`，空页也写入。遇到限流时按原参数重试。
SQLite 按查询序号提交，使用相同命令可从首个缺失查询继续。页大小或窗口变更需要新的输出文件。

## 2026-11-11 实测

公共 dRPC 在两个窗口的起点均可读历史合约状态。两池的 10 块和 100 块日志查询均成功。
两个窗口的 500 块探测均收到 HTTP 400。

IS 的 300 块试跑用时 28.66 秒，写入 24 条 envelope。实际请求为 6 次日志、18 次合约状态、
6 次块头和 1 次链 ID，约 1.08 请求/秒。按 Alchemy 公布的费率换算为 948 CU。
该数字是对 dRPC 请求量的费率换算。Alchemy 账户的实际用量需要用其面板核对。
[Alchemy CU 费率表](https://www.alchemy.com/docs/reference/compute-unit-costs)

按同一查询集，两窗口使用 100 块分页预计约 13.7 万次请求、433 万 CU，按此次 dRPC 速度约 35 小时。
Alchemy 官方文档列出的 Ethereum 免费档日志页上限是 10 块。若用 10 块分页，
两窗口预计约 50.7 万次请求、2,161 万 CU，估算均未计重试。
[Alchemy 日志分页限制](https://www.alchemy.com/docs/chains/ethereum/ethereum-api-endpoints/eth-get-logs)

## 运行

先在运行环境中设置 `ETH_RPC_URL`。下面以支持 100 块分页的归档端点为例，
`--provider` 使用公开名称。Alchemy 免费档探测成功后用 `--page-size 10`。
在项目根目录运行：

```sh
.venv/bin/python -m scripts.backfill probe --provider drpc
.venv/bin/python -m scripts.backfill is --provider drpc --page-size 100 --output runs/b1/is.sqlite
.venv/bin/python -m scripts.backfill oos --provider drpc --page-size 100 --output runs/b1/oos.sqlite
```

用 `--blocks 300` 和单独的输出路径可试跑。完整 IS 窗口可作为 90 天级别的吞吐验收；
随后运行 OOS 即覆盖计划中的两个季度。CLI 汇总本次进程的请求尝试次数、成功次数、耗时和估算 CU，
续跑时完整窗口的用量需要合计各次运行的汇总。

## 2026-11-15 正式回填完成

两个窗口都已完整写入，记录数与预期一致。公共 dRPC 中途多次断开（TLS 记录层错误、截断响应、HTTP 308/408），
由 `scripts/resume_backfill.py` 按退出码 `EX_TEMPFAIL` 自动续跑。下表合计了 `runs/b1/backfill.log` 里各段进程的汇总。

| 窗口 | 记录 | 进程段数 | 合计耗时 | 请求尝试（logs / call / header） | 成功率 | 估算 CU |
|---|---:|---:|---:|---|---:|---:|
| IS | 54,864 | 13 | 22.0 h | 13,724 / 41,177 / 13,741 | 99.9% | 2,168,862 |
| OOS | 54,856 | 8 | 18.5 h | 13,731 / 33,044 / 12,369 | 99.9% | 1,930,384 |

OOS 的合约调用尝试少于 IS，是因为续跑时已保存的查询直接跳过，块头缓存命中也更多。两窗口合计约 410 万 CU，
低于 100 块分页时预估的 433 万 CU。
