# 6. Limitations, ethics and conclusion

*Draft section R5 (Ye Chuan). Target: ~1 page.*

**Status of the numbers.** Every `«TBD»` below is filled from `eval/results/replay/`
(I2) and `eval/results/leakage/` (I4). The qualitative claims do not depend on those
numbers; the three measurements do.

---

## 6.1 What the project establishes

Three claims, each tied to the artifact that supports it.

1. **A constructive claim.** Given a block-pinned dataset, a typed `SignalPlan` and a
   versioned pure executor, a third party can reproduce a signal bit-exactly without
   trusting the operator. Evidence: L2 replays every committed signal under an
   independent provider (`V_complete = «TBD»` for config C).
2. **A measured boundary.** An on-chain commitment proves that a hash existed before a
   block. It does **not** prove that the data was used, that the reasoning was sound,
   or that the model's weights do not encode the future. Evidence: the four-level
   ladder's "proves / does not prove" table, and E4, where the verifier detects
   `«TBD»%` of injected leaks with a `«TBD»%` false-positive rate on the clean control.
3. **A cost decomposition.** Anchoring costs `«TBD»` gas per signal and `«TBD»` blocks
   of latency, and changes signal quality by `«TBD»`. The last number is expected to be
   zero because config C reuses B's artifacts; a non-zero value would be a bug in the
   pipeline, not a property of anchoring.

## 6.2 What it does not establish

* **No profitability claim.** All returns are paper, gross of fees, slippage and market
  impact. A directional hit rate is not an edge.
* **No claim about the model's reasoning.** L2 replays the plan, not the chain of
  thought; `reasoning_text` is excluded from every hash and is never audited.
* **No exclusion of memorised future knowledge.** The model's weights are outside the
  audited surface; the OOS window and the L control are indirect observations only.
* **"Verified" does not mean "true".** Availability of the manifest remains a trust
  point; availability failures and integrity failures are reported as separate codes.
* **A vs B is confounded.** The difference mixes the output contract with PIT
  enforcement; A' was cut from the three-week scope. B vs C and B vs L are the clean
  comparisons.

## 6.3 Ethics and responsible use

* **Not financial advice.** The system is a research artifact; nothing it emits is a
  recommendation to trade.
* **No real funds.** Commitments are recorded on Sepolia (a testnet); no mainnet
  transaction, no custody, and no key material beyond the operator's local signer.
  `«TBD: confirm whether any live run reached mainnet; if so, say so here»`.
* **Public data only.** Provenance comes from raw JSON-RPC at pinned heights. Aggregators
  are used for cross-checking, never as the source of a committed datum.
* **Failure is reported, not hidden.** Every failure code is counted and published.
  Provider divergence is separated from tampering, so an infrastructure fault is never
  reported as fraud.
* **Independent reproduction.** The reproduction harness (C7) is run by a member who did
  not produce the signals, so "it verifies" is not self-attested.

## 6.4 Limitations of the study

* **Scope.** Three weeks, one model (`Qwen2.5-7B-Instruct`), two assets (WETH, WBTC) on
  one venue, two historical Q4 windows plus a two-week live window.
* **Replay vs live.** Replay commitments are simulated and may land after the entry
  block; only live commitments support the strong `commit ≤ entry` ordering. The two are
  reported separately and never pooled.
* **Small, correlated sample.** Signals on the same day share market conditions;
  intervals use a day-clustered bootstrap, effective `N` is reported, and no
  significance claim is made.
* **Committed, not reconstructed, metrics.** L2 replays the committed table; re-deriving
  it from the raw envelopes is future work and a strictly stronger check.
* **Verified is not the same as well defined.** A metric with a misleading definition
  replays perfectly. `liquidity_depth_usd` counts only the liquidity in the band around
  the current price tick, so `liquidity_change` measures *local* depth, not liquidity
  providers entering or leaving. In one in-sample WETH window it falls 54% while
  liquidity providers' net position barely moves: the price rose 3% (about 300 ticks)
  and left the concentrated range (§3, `docs/data_dictionary.md`).
* **Bounded hypothesis space.** The seven-template catalogue makes `plan_hash` an
  enumerable space, which is what makes the trial count defensible — but it also bounds
  the strategies the agent can express.

## 6.5 Future work

* An A' arm to separate the output contract from PIT enforcement.
* Re-derive the metrics table from raw envelopes at verification time.
* More assets, venues and windows; model-family robustness (explicitly out of scope
  here).
* Protocol-level trial accounting across agents, so deflation is enforced rather than
  self-reported.

## 6.6 Conclusion

The contribution is not "an AI that trades". It is a construction that is *checkable*:
the decision is a typed plan, its inputs are pinned to a block, its execution is a
versioned pure function, and the whole thing is committed before the outcome and
replayed by an independent party. The experiments then say exactly how far that evidence
reaches — and, just as importantly, where it stops.
