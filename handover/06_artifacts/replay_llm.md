# LLM full-window replay (Qwen2.5-7B), 104 signals per config

Source: cluster job 815812 (configs B, C) and 819080 (config A).
Windows: IS = 2023 Q4 (blocks 18.2M–18.9M), OOS = 2025 Q4 (23.45M–24.14M).
Returns are paper, gross of fees and slippage; no significance claim.

| config | signals | committed | V_commit | V_partial | V_complete | IS hit | OOS hit | gap [95% CI] | gas/signal | latency (blocks, median) |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 104 | 0 | 0.000 | 0.000 | 0.000 | 0.625 | 0.500 | +0.125 [-0.181, +0.431] | None | None |
| B | 104 | 0 | 0.000 | 0.000 | 0.000 | 0.576 | 0.462 | +0.114 [-0.173, +0.391] | None | None |
| C | 104 | 104 | 1.000 | 1.000 | 1.000 | 0.576 | 0.462 | +0.114 [-0.173, +0.391] | 0 | 100 |

Notes:
- A is free text (no typed plan, no commitment). B is the LLM's typed plan, unanchored.
- C reuses B's artifacts byte-for-byte: 104/104 identical `signal_id`, so B == C by construction.
- Template diversity (LLM): IS carry 19 / mean-reversion 13 / trend 12 / volume 8;
  OOS trend 16 / carry 15 / mean-reversion 11 / volume 10.
- Theta spread: 0.002–1.72 (not anchored to template defaults).
