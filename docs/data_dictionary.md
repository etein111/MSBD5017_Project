# Track B data dictionary

See the [Track B handoff](track_b_handoff.md) for the collection and replay workflow.

## Data sources

All B1 envelopes use Ethereum mainnet. State calls and log ranges use explicit block
heights. A log envelope is anchored at the inclusive page end. A snapshot combines
state calls at the same height and block hash.

| Asset | Uniswap V3 pool | token0 | token1 |
|---|---|---|---|
| WETH | `0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640` | USDC (6 decimals) | WETH (18 decimals) |
| WBTC | `0x99ac8ca7087fa4a2a1fb6357269965a2014abc35` | WBTC (8 decimals) | USDC (6 decimals) |

Aave V3 reserve state is read at the Pool proxy
`0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2` via `getReserveData(baseAsset)`.
The decoder expects the 15-word response layout observed in the archive. Its fifth
word is the annualized variable borrow rate in ray units (1e27).
[Aave V3 reserve layout](https://github.com/aave-dao/aave-v3-origin/blob/main/src/contracts/protocol/libraries/types/DataTypes.sol)

## Decoded inputs

| Input | Source | Unit and rule |
|---|---|---|
| `Swap.amount_base` | Pool Swap event | Absolute signed base-token delta divided by 10^base decimals. A negative pool delta means a taker buy. |
| `PoolSnapshot.sqrt_price_x96` | Pool `slot0()` | Raw Q64.96 square-root price, using token1/token0 pool order. |
| `PoolSnapshot.liquidity` | Pool `liquidity()` | Raw active liquidity at the sample block. |
| `borrow_rates[block]` | Aave `getReserveData(baseAsset)` | Raw integer in ray units. Track A converts it to an APR fraction. |
| `LiquidityChange` | Pool Mint and Burn events | Signed raw position liquidity delta with lower and upper ticks. Retained separately from swaps and sampled active liquidity. |

Swap volume and net flow use pool event deltas. Mint/Burn, token transfers, and execution
traces are outside those metrics. Active liquidity comes from the pinned pool state.
Track A's canonical metric units and output scales live in `agent/metrics/definitions.py`.
[Uniswap V3 events](https://github.com/Uniswap/v3-core/blob/main/contracts/interfaces/pool/IUniswapV3PoolEvents.sol)

## Validation

`data.quality.decode_inputs` checks event layouts, block range, duplicate logs, and
incomplete or conflicting snapshots. Run it over envelopes from a complete B1 export.
`data.quality.verify_contract_metadata` independently checks pool token order, ERC-20
decimals, and the Aave proxy implementation at a pinned block. If an ABI changes,
the decoder rejects an unexpected response width.

## Full-data quality findings (2026-11-15)

`scripts/datasets/quality_report.py` passes on both complete windows. Numbers are in
[the Track B acceptance record](track_b_acceptance.md).

- **Zero-liquidity Burn events.** Uniswap V3 rejects a zero-liquidity Mint, so every
  zero-delta `LiquidityChange` is a `Burn(0)`: an LP settling fees without moving the
  position. They are kept as decoded and do not affect `liquidity_change`, which reads
  pool state.
- **Large sample moves are real.** The largest 100-block move is −12.85% for WETH at
  block 23,550,144 (2025-10-10 21:55 UTC), the market-wide liquidation event; WBTC moved
  −7.73% at the same sample.
- **Local depth spikes.** `liquidity_depth` measures virtual reserves in the active band.
  Around volatile periods it can briefly reach many times its median (OOS WETH: about
  $50B against a $154M median) when LPs concentrate liquidity at the current tick.
- **Borrow rate units.** Raw ray values divided once by 1e27 give 0.14%–16.8% APR across
  both windows, confirming the decoder and `metrics/1.0` agree on scale.
