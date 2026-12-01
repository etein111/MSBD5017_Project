# Report drafts: R2 Related Work and R3 Trust Model and System Design

> **Superseded 2026-11-18.** The final sections are [R2 Related Work](../report/R2_related_work.md) and [R3 Trust Model](../report/R3_trust_model.md). The draft below records the questions and assumptions that were still open on 2026-11-15.

**Owner:** Xinjie Zhang

**First draft:** 2026-11-15

Original drafting notes

- R2 follows the citation rules in `plan.md` Appendix A. Every claim about a paper is marked
  `[TODO: verify]` until someone has read the paper and checked it. Do not remove a marker
  without reading the source. Preprints stay "preprint"; DFAH is cited as v4 only.
- R3 describes what the code actually does today. It must stay consistent with Track C's
  `trust_model.md` (not written yet) and will be merged with R1 into the Methods chapter.
  Paragraphs that depend on Track C (contract, verifier) are marked `[TRACK C]`.
- Numbers in R3 come from `docs/track_b_acceptance.md`. Experiment results belong in R4.

---

## R2. Related Work

### Look-ahead bias and leakage in LLM-based financial forecasting

A large language model trained on text up to some date may "know" market outcomes after the
date its prompt pretends to be in, so a backtest that only controls the prompt can still leak
the future. Look-Ahead-Bench (arXiv:2601.13770, preprint) proposes a benchmark for measuring
this effect on equity data `[TODO: verify scope and metric]`. Its setting is US equities; we
borrow the method of contrasting in-sample and out-of-sample windows around a model's training
cutoff, not its numbers, because market structure and data sources differ for on-chain assets.
Gençay (arXiv:2608.27734, preprint) argues that most apparent LLM trading skill disappears
under honest evaluation, using typed plans and deflated performance statistics
`[TODO: verify]`. We adopt two of its methodological choices, a typed plan language and
trial-count deflation, and make no comparison with its reported results. CryptoBench
(arXiv:2512.00417, v5) reports weak LLM forecasting performance on crypto tasks
`[TODO: verify]`; we cite it only as context for why we make no profitability claim.

### Auditing and reproducibility of AI-generated analysis

FinCAD (arXiv:2605.24564, EMNLP 2026 Main) `[TODO: one sentence on its contribution, cite v2]`.
DFAH (arXiv:2601.15322, ICLR 2026 workshop) `[TODO: one sentence; cite v4 only, because the
v2 correlation figures were withdrawn by the authors]`. These works audit or stress-test
model outputs after the fact. Our focus is different: we make the *inputs* of a decision
point-in-time verifiable, so that a third party can check what the agent could have seen
before any outcome existed.

### Trial counting and backtest overfitting

Deflated performance metrics need the number of strategies tried, which a researcher usually
reports about themselves. *Who Counts the Trials?* (SSRN 7187038, preprint) proposes
committing to trial counts, with a zero-knowledge construction `[TODO: verify]`; we treat it
as a stronger related design rather than a baseline. Our system records a trial index with
each on-chain commitment `[TRACK C]`, and our rule-based baseline publishes its full search
log (48 pre-registered candidates), so the N used for deflation is auditable rather than
self-reported.

### On-chain commitments, attestations and agent reputation

Committing a hash on chain to prove that something existed before a time is an old idea,
and hackathon projects such as Aevum, Argus and NEXUS apply it to trading signals
`[TODO: one-line description each]`. We treat them as prior art, not academic baselines, and
we do not claim to be the first to commit signals on chain. ERC-8274 (draft) classifies
verification paradigms into zero-knowledge, optimistic, TEE and attestation approaches
`[TODO: verify the taxonomy wording]`; our design sits in the attestation family with
deterministic re-execution. An empirical study of ERC-8004 agent registries
(arXiv:2606.26028, preprint) finds that reputation signals can be manipulated
`[TODO: verify]`, which is why our verifier relies on re-computation rather than reputation.

### Positioning

Prior work either measures leakage inside a closed evaluation or commits outputs on chain
without making the inputs checkable. The gap we address is the combination: block-pinned
input provenance that an outside party can re-fetch from any archive node, a deterministic
execution layer between the LLM and the signal, and a measurement of how much of that chain
of evidence actually verifies in practice and at what cost. Our claim is limited to being the
first to *measure* the verifiability and cost of on-chain commitment for the point-in-time
inputs of an LLM agent `[TODO: confirm wording with R1]`.

---

## R3. Trust Model and System Design

### Parties and assumptions

| Party | Trusted for | Not trusted for |
|---|---|---|
| Operator (us) | Running the pipeline and publishing artifacts | Honesty about what the agent saw or when |
| Ethereum mainnet | Canonical history after finality (64 blocks) | — |
| Archive RPC provider | Liveness | Correctness: checked against a second provider |
| Sepolia `[TRACK C]` | Ordering and timestamps of commitments | — |
| Public storage (GitHub Release) | Availability of the dataset archive | Integrity: every file is content-addressed |
| Verifier (third party) | Running the published checker | — |

The operator is the adversary the system is built against: it may try to show a signal that
used data from after its stated cutoff, swap the data after the fact, or replace the signal
once the outcome is known. We do not defend against a compromised Ethereum consensus, against
an operator who withholds a signal entirely (selection is addressed by trial counting, not
prevented), or against memorised knowledge inside model weights, which no input control can
rule out.

### Point-in-time data provenance

**Envelopes.** Every RPC answer is stored as a `DataEnvelope`: chain id, block number, block
hash, block timestamp, method, the request parameters verbatim and the raw response. Only
pinned-height reads are admissible (`eth_call`, `eth_getLogs` and four others); `latest` and
`pending` tags are excluded by construction, so an answer that depends on wall-clock time
cannot enter a dataset. The envelope hash is SHA-256 over the RFC 8785 canonical JSON of
these fields. Provider name and fetch time are recorded but excluded from the hash, so two
parties who fetch the same chain state obtain the same digest.

**Datasets.** A `DatasetManifest` lists envelope files with their digests and declares the
block range, the cutoff block and its hash, the query and metric-definition versions and a
hash of the processing code. The dataset root is a domain-separated SHA-256 over the sorted
file list, so it is independent of fetch order. The manifest validator rejects any dataset
whose end block exceeds its cutoff.

**What we collect.** For each of two Uniswap V3 pools (WETH/USDC and WBTC/USDC), Swap, Mint
and Burn logs in contiguous 100-block pages, and every 100 blocks the pool's `slot0()` and
`liquidity()` together with Aave V3 `getReserveData()` for the base asset. The in-sample
window is 2023 Q4 and the out-of-sample window 2025 Q4, each with 28,800 blocks of warm-up;
the backfill holds 54,864 and 54,856 envelopes respectively.

**Point-in-time checks.** Before use, a dataset is checked against canonical headers: the
cutoff block must exist, match its declared hash and be at least 64 blocks deep relative to
the reference block. For replay, each signal gets its own manifest containing only the
envelopes visible at its cutoff. The log page that straddles the cutoff is dropped whole
rather than trimmed, because trimming would alter a stored RPC response; swaps are therefore
visible up to `cutoff − 1` and pool state up to `cutoff`. Forward prices used for evaluation
are stored separately and never enter a decision dataset.

**Provider independence.** Data were fetched from one provider (dRPC) and a seeded sample of
50 envelopes was re-read from a second (Alchemy) with a different page size. Differences are
classified as format-only, value or unavailable, so an infrastructure difference is not
reported as tampering. All 50 matched byte-for-byte.

**Publication.** Each dataset is packed into a deterministic archive and published at a
public URI. A verifier needs only that URI: it downloads the archive, re-hashes every
envelope, checks that the archive contains exactly the listed files and recomputes the root.
A download failure is reported separately from an integrity failure.

### From data to signal

`[Coordinate with Track A for wording.]` Decoded events and states feed a frozen integer
`MetricsTable` (`metrics/1.0`). The language model never computes a number: it selects a
template, a direction and a threshold, which deterministically produce a typed `SignalPlan`.
A versioned pure-function executor evaluates the plan against the table. The signal record
binds the plan hash, the dataset root, the asset, the direction and the entry block into a
`signal_id`, using keccak-256 over statically sized ABI fields so that the Solidity contract
and the off-chain code agree byte-for-byte. Baselines use the same executor path, so the
agent and every baseline are compared on identical inputs.

### Commitment and verification

`[TRACK C]` The `SignalLedger` contract on Sepolia records `signal_id`, plan hash, dataset root,
entry block and horizon end. The verifier checks four levels: L0 timing (cutoff finalized,
`cutoff ≤ entry < horizon_end`, commitment before horizon end), L1 data integrity
(re-fetch and re-hash against the manifest), L2 pipeline replay (re-execute the plan) and L3
signal consistency. Each level states what it proves and what it still assumes.

### What the design does not prove

- **Replay commitments come after the fact.** In historical replay the commitment is made long
  after the signal's horizon, so only the live run can support the claim that a signal was
  committed before its outcome. Replay and live results are reported separately.
- **Memorisation is not excluded.** The in-sample window lies inside the model's training
  period. Input controls cannot remove what the weights already contain; the in-sample versus
  out-of-sample gap and the leakage-injection control give only indirect evidence.
- **Local depth is not full book depth.** `liquidity_depth` values the active tick band and can
  spike when liquidity concentrates during volatile periods.
- **Deviation from the plan.** The plan specified 500-block log pages; the providers available
  on free tiers rejected them, so 100-block pages were used.
