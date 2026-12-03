# Four improvement directions · design notes

> The four directions the reviewers summarised. For each: what it is, which module owns it, what exists, what to add, effort, and how it shows up in the deck.
> Modules: `agent` (Ye Chuan) · `data` (Xinjie Zhang) · `verifier` + `eval` (Zhang Pei).

---

## Direction 1 · Integrity correctness — the audit proves *bytes*, not *strategy quality*

**What.** The on-chain commitment plus the four-level verifier prove that these bytes existed before the cutoff, were not tampered with, and replay bit-for-bit. It does **not** prove the strategy is good, does not prove returns, and does **not** by itself prevent p-hacking (trying until significant on in-sample).

**Owner.** `verifier` (integrity already implemented) + `eval` (quality/overfitting is its job) + `agent` (source of the strategy).

**Current.**
- `verifier/levels.py` L0–L3: integrity ✅
- `verifier/types.py` verdict semantics (complete/partial/failed): integrity kept separate from quality ✅
- `eval/verifiability.py` V_commit/V_partial/V_complete: the integrity funnel ✅

**To add (small).**
1. `verifier/report.py` (or `docs/trust_model.md`): a fixed line at the top of every report —
   > *"This verdict attests byte integrity and replayability. It is **not** evidence of strategy quality, profitability, or freedom from p-hacking."*
2. `agent/cli.py`: an `--audit-scope` help text saying `execute` only proves the plan→signal determinism, not that the plan is smart.

**Effort.** 0.5 block (mostly wording). **No new data.**

**In the deck.** Already the agent slide 5 ("We prove *when* the input existed — not that the reasoning is sound"). Direction 4 is the positive answer on quality/overfitting; present the two together — integrity done, quality/overfitting handled by direction 4's statistics.

---

## Direction 2 · Common target / differentiation — same Merkle-hash family

**What.** On-chain commitment is not new (Chainlink proof-of-reserve, content-addressed storage, proofs of existence all "hash on-chain"). Say what we **share** (hash commitment, immutable timestamp) and where we **differ** (deterministic executor + typed plan + leak positive-control + cost decomposition).

**Owner.** Mostly prose, landing in `data` (the specific `dataset_root` construction) plus the report's related work. Almost no code, but **write one concrete technical difference**.

**Current.**
- `schemas/canon.py::dataset_root`: a **sorted file hash** (`sha256(join("\n", f"{path}:{sha}" sorted))`), not a Merkle tree.
- `signal_id`: `keccak256(abi.encodePacked(planHash, datasetRoot, keccak(asset), direction, entryBlock))`.

**To add (doc, not code).** A "why not a Merkle tree" note in `docs/trust_model.md`:
- A Merkle tree's value is **O(log n) selective disclosure** (reveal one branch to prove a leaf is in the tree).
- We publish the whole bundle and verify it in full, so selective disclosure is not needed; a sorted hash is simpler, bit-exact, and cross-language unambiguous.
- That is the first differentiator: we are **not** "another Merkle commitment", but "commitment + replayable execution + a leak positive-control".

**Effort.** 0.5 block (doc only).

**In the deck.** Add a comparison table (opening "problem" slide, or the closing):

| | traditional hash-on-chain | ours |
|---|---|---|
| proves | some bytes existed | existed **and were computed by the declared program from pinned data** |
| data timing | self-reported | **block-pinned + re-fetched on a second provider** |
| check | compare hashes | **replay the executor bit-for-bit** |
| positive control | none | **deliberate leak the verifier must catch** |

---

## Direction 3 · Privacy-preserving verification (ZK) — verify without revealing strategy parameters

**What.** Today the verifier needs `plan.json` in the clear to replay. ZK would prove `execute(plan, metrics) == signal` **without revealing the plan's sensitive parameters** (theta, template, even the asset).

**Owner.** `verifier` (Zhang Pei) + the contract (`SignalLedger.sol`). **This is the largest of the four and the most likely not to fit one term — state the boundary honestly.**

**Current.** No ZK code at all.

**To add (design first, then a minimal prototype).**

1. Pin down *what to hide, what to prove*:
   - Hide: `theta`, `template_id`, `direction` (the strategy parameters).
   - Reveal: `dataset_root`, `plan_hash`, `signal_hash`, block references.
   - Prove: there exists a plan whose hash equals the committed `plan_hash`, and `execute(plan, metrics) == committed signal`.
2. Tooling: a **zkVM (RISC Zero / SP1) over hand-written Circom** — the executor is Python Decimal arithmetic + JCS hashing, and a zkVM proves "this Python program ran", avoiding a full circuit translation of the executor.
3. Integration: keep `commitSignal`'s parameters unchanged; add a `verifyProof` (or verify the proof off-chain and return a receipt), and drop `plan` in the clear from the bundle, replacing it with the proof.

**Effort.** 3–4 blocks, depends on Zhang Pei's contract and a new zkVM toolchain. **Recommendation: this term do only the design + a proof-of-concept not wired to the chain** (prove `execute` on a minimal input inside a zkVM); full chain integration goes to future work.

**In the deck.** One line as future work, honestly: "ZK is the natural next step, but proving a Decimal-arithmetic + JCS executor exceeds one term." **Do not imply it is done.**

---

## Direction 4 · Signal rigor — effect size / CI / regime conditioning / overfitting

**What.** Statistical rigor on the signal results: not just a hit rate, but **effect size, confidence interval, regime stratification, overfitting control**.

**Owner.** `eval` (Zhang Pei) primarily, `agent` (Ye Chuan) producing the data eval stratifies on.

**Current (`eval/stats.py` + `eval/leakage.py`).**

| item | status |
|---|---|
| Confidence interval | ✅ `bootstrap_mean_ci`, `bootstrap_difference_ci` (the IS-OOS gap CI is already on the results slide) |
| Overfitting control | ✅ `deflated_sharpe_ratio` (DSR), `expected_max_sharpe` |
| **Effect size** | ❌ only a hit-rate delta, no standardised effect size, no `mean forward return ± CI` |
| **Regime conditioning** | ❌ no stratification by regime |

**To add (medium, produces real new data).**

1. **Effect size** (`eval/stats.py`):
   - `effect_size(treatment, control) -> dict`: hit-rate delta + `mean forward return` delta + Cohen's h + each with a bootstrap CI.
   - The results slide upgrades from "57.6% vs 73.3%" to "Δ = −15.7 pts, 95% CI [−xx, +yy], Cohen's h = z.z".
2. **Regime conditioning** (`eval/leakage.py` or a new `eval/regime.py`):
   - Tag each cutoff by the **market's own state** (`volume_z`, `|price_momentum|` thresholds), **not** by the template the model picked (that would be circular).
   - `regime_summary(records, bins) -> dict`: report signals, hit rate, mean return per quiet/normal/volatile layer.
   - `agent` side: nothing needed — the run-record already carries `cutoff_block`, and eval recomputes the regime from the metrics.
3. **Overfitting is already covered** — just surface the DSR number in the report (it is computed but not on the results slide).

**Effort.** 1.5 blocks (effect size 0.5 + regime 0.5 + report wiring 0.5). **Produces real data, straight onto the results slide.**

**In the deck.** Results slide upgrade:
- hit-rate bars → add **effect size + CI** (promote `gap [95% CI]` from footnote to headline);
- add a **regime layer** ("volatile regime: LLM hit rate xx%, quiet: yy%");
- add the DSR line ("with 104 trials, the deflated-Sharpe correction still does not make it significant") — a direct answer to the p-hacking concern.

---

## Summary: owner + priority + who

| direction | module | current | to add | effort | deck |
|---|---|---|---|---|---|
| 1 Integrity vs quality | verifier + eval | ✅ integrity | report disclaimer + wording | 0.5 | agent slide 5 |
| 2 Merkle-family positioning | data + report | ✅ sorted hash | comparison table + doc | 0.5 | opening/closing table |
| 3 ZK | verifier | ❌ none | design + minimal POC | 3–4 (cuttable) | future work |
| 4 Signal rigor | eval + agent | partial (CI/DSR) | effect size + regime | 1.5 | results slide |

**Suggested order:** 4 → 2 → 1 → 3 (3 only if time allows).

**Three that land quickly and go into the deck:** direction 4 (effect size + regime, Zhang Pei), direction 2 (comparison table, you), direction 1 (disclaimer wording, Zhang Pei).
**One to cut honestly:** direction 3 (ZK) — design doc gives the approach; full implementation is future work.
