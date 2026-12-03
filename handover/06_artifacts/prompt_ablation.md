# Prompt ablation: does the model's choice respond to the data? (A6 precondition)

Synthetic tables with three regimes (bullish / bearish / quiet), 20 guided calls
per variant. Source: `scripts/experiments/a6_ablation.py`, job 776324. See impl_log §5.7.

| variant | accepted | distinct templates | template mix | directions | verdict |
|---|---:|---:|---|---|---|
| baseline (A4 prompt) | 20/20 | 1 | confirmed_breakout ×20 | BUY ×20 | collapse reproduced |
| no-default | 20/20 | 1 | confirmed_breakout ×20 | BUY ×20 | default-value anchoring falsified |
| regime-first | 14/20 | 3 | breakout 7 / carry 7 / trend 6 | BUY 13 / SELL 7 | breaks collapse; quiet rejected |
| **regime-v2** | **20/20** | **3** | breakout 7 / carry 7 / trend 6 | BUY 13 / SELL 7 | **production prompt** |

What it established: the model was not reading the data under the original
prompt (one template, one direction, every time). Asking it to name the regime
first fixed the collapse; a second sentence keeping theta inside the template's
range fixed the quiet-market rejections. `regime-v2` was then promoted to
`agent/planner/prompt.py` as `planner-prompt/1.1`.
