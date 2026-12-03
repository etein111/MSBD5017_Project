# Agent loop: the model tunes its own parameters (IS, WETH, 26 cutoffs)

Source: cluster job 819102 (`scripts/pipeline/agent_tune.py`). Every round is one
candidate proposed by the model after seeing the earlier rounds; then it is
evaluated over the whole IS window and the best is frozen.

| round | template | direction | theta | signals | hit rate |
|---|---|---|---:|---:|---:|
| 1 | flow_pressure | BUY | 1.5 | 3 | 66.7% |
| 2 | volume_spike | BUY | 1.8 | 7 | 42.9% |
| 3 | trend_follow | BUY | 0.01 | 6 | 33.3% |
| 4 | mean_reversion | BUY | 0.005 | 11 | 27.3% |
| 5 | liquidity_shock | BUY | 0.1 | 6 | 33.3% |
| 6 | confirmed_breakout | BUY | 0.005 | 4 | 50.0% |

Frozen winner: round 1 (`flow_pressure`, theta 1.5).

**Read it as a mechanism demo, not a result.** Each candidate fires only 3–11
times out of 26 cutoffs, so the hit rate is dominated by noise.
