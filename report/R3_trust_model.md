# 3. Trust model and system design

*Draft section R3 (Zhang Xinjie). Target: ~0.5–1 page; `plan.md` merges it with R1 into
the Methods chapter. It describes what the code does as of 2026-11-18 and must stay
consistent with `docs/trust_model.md`, which is the authoritative per-level table.
Dataset figures come from `docs/track_b_acceptance.md`; experiment results belong in R4.*

---

## 3.1 Parties and assumptions

| Party | Trusted for | Not trusted for |
|---|---|---|
| Operator (us) | Running the pipeline and publishing artifacts | Honesty about what the agent saw, or when |
| Ethereum mainnet (data chain) | Canonical history after finality (64 blocks); accurate block timestamps | — |
| Sepolia (settlement chain) | Ordering and timestamps of commitments | Comparing its block numbers with mainnet's (§3.4) |
| Archive RPC providers | Liveness: at least one answers | Correctness: every answer is re-fetched from a second provider |
| Public storage (GitHub) | Availability of datasets and bundles | Integrity: every file is content-addressed |
| Verifier (third party) | Running the published checker | — |

The operator is the adversary the system is built against. It may try to present a
signal that used data from after its stated cutoff, swap the data after the fact, or
replace the signal once the outcome is known. We do not defend against a compromised
Ethereum consensus, against an operator who withholds a signal entirely (selection is
made visible by trial counting, not prevented), or against knowledge memorised in model
weights, which no control over inputs can rule out.

## 3.2 Point-in-time data provenance

**Envelopes.** Every RPC answer is stored as a `DataEnvelope`: chain id, block number,
block hash, block timestamp, method, the request parameters verbatim and the raw
response. Only six pinned-height methods are admissible (`eth_call`, `eth_getLogs`,
`eth_getBlockByNumber`, `eth_getCode`, `eth_getStorageAt`,
`eth_getTransactionReceipt`), and `latest`/`pending` tags are excluded by
construction, so an answer that depends on wall-clock time cannot enter a dataset.
Responses must stay exact: a floating-point number anywhere in a payload is rejected.
The envelope hash is SHA-256 over the RFC 8785 canonical JSON of these fields. The
provider name and fetch time are recorded but excluded from the hash, so two parties
who read the same chain state obtain the same digest.

**Datasets.** A `DatasetManifest` lists the files with their digests and declares the
block range, the cutoff block and its hash, the query and metric-definition versions,
and a hash of the processing code. The dataset root is a domain-separated SHA-256
(`dataset-root/1.0`) over the sorted file list, so it does not depend on fetch order.
A manifest whose end block exceeds its cutoff is rejected.

**What we collect.** For the Uniswap V3 WETH/USDC 0.05% and WBTC/USDC 0.3% pools: Swap,
Mint and Burn logs in contiguous 100-block pages, and every 100 blocks the pool's
`slot0()` and `liquidity()` together with Aave V3 `getReserveData()` for the base asset.
The in-sample window is 2023 Q4 and the out-of-sample window 2025 Q4, each with 28,800
blocks of warm-up; the backfill holds 54,864 and 54,856 envelopes respectively. A live
run fetches the 36,100 blocks before its cutoff (2,896 envelopes).

**Point-in-time checks.** Before use, a dataset is checked against canonical headers:
the cutoff block must exist, match its declared hash, and lie at least 64 blocks behind
the finalized block. For replay, each signal gets its own manifest holding only the
envelopes visible at its cutoff. The log page that straddles the cutoff is dropped
whole rather than trimmed, because trimming would alter a stored RPC response; swaps are
therefore visible up to `cutoff − 1` and pool state up to `cutoff`. Forward prices used
for evaluation are stored separately and never enter a decision dataset.

**Provider independence.** Backfill data were fetched from one provider (dRPC); a seeded
sample of 50 envelopes was re-read from a second (Alchemy) with a different page size.
Differences are classified as format-only, value or unavailable, so an infrastructure
difference is not reported as tampering. All 50 matched byte for byte. The verifier's
L1 check (§3.4) repeats this for every envelope it re-fetches.

**Publication.** The two backfill datasets are published as deterministic archives on
a GitHub release; each live run's per-signal bundles are pushed to a public repository
and addressed by commit hash, so the URI a commitment carries cannot later be pointed
at different bytes. A verifier needs only that URI: it downloads, re-hashes every file,
checks that nothing is missing or extra, and recomputes the root. A download failure is
reported separately from an integrity failure.

## 3.3 From data to signal

Decoded events and states feed a frozen integer `MetricsTable` (`metrics/1.0`), which
is itself listed in the manifest (`artifacts/metrics_table.json`), so the table the
signal was computed from is committed with the data. The language model never computes
a number: it selects one of a fixed catalogue of templates, a direction and a threshold
inside the template's bounds, which deterministically produce a typed `SignalPlan`. A
versioned pure-function executor evaluates the plan against the table. The signal record
binds the plan hash, the dataset root, the asset, the direction and the entry block into
a `signal_id`, using keccak-256 over statically sized ABI fields so that the Solidity
contract and the off-chain code agree byte for byte. Rule baselines and the live run's
fixed rule plans go through the same executor, so every configuration is compared on
identical inputs.

## 3.4 Commitment and verification

The `SignalLedger` contract on Sepolia stores, per signal, the dataset root, the plan,
signal and code hashes, the data chain id, the cutoff block and its hash, the entry and
horizon-end blocks, the block the commitment landed in, and a per-agent trial index. Two
instances are deployed: a *live* ledger that additionally requires the commitment to
precede the entry block, and a *replay* ledger for historical signals, whose commitments
are necessarily made after the fact.

The verifier works through four levels, each with a stated proof and a stated residual
assumption (`docs/trust_model.md`):

- **L0 temporal:** the cutoff block exists and matches its hash; the commitment is at
  least the finality depth after the cutoff; `cutoff < entry < horizon_end`; the
  commitment precedes `horizon_end`.
- **L1 data integrity:** every file matches its digest, every envelope re-fetches to
  the same bytes on an independent provider, no envelope reads past the cutoff, and
  the recomputed root equals the committed one.
- **L2 pipeline replay:** the plan hash and code hash match, and re-executing the plan
  on the committed table reproduces the decision.
- **L3 signal consistency:** the signal id re-derives from the commitment's own fields
  and every decision-bearing field agrees with the record and the replay.

**Cross-chain timing.** The data chain (mainnet) and the settlement chain (Sepolia) have
unrelated block heights, so the contract's block-number comparisons are always true for
a cross-chain commitment and prove nothing. The verifier instead orders the cutoff and
the commitment by block *timestamp*, converting the finality depth to a duration at 12 s
per slot. The live submitter enforces `commit < entry` off chain, refusing to send once
the mainnet head is within 10 blocks of the entry block and recording that head in its
receipt. The first live commitments (2026-11-18) passed this path: each landed about
5,700 s after its cutoff against a required 768 s, and both verified `complete` with all
2,896 envelopes re-fetched from two providers.

## 3.5 What the design does not prove

- **That the data was used, or the reasoning sound.** A commitment proves that a hash
  existed before a block; L2 replays the plan, not the model that chose it.
- **That the weights hold no memory of the outcome.** The in-sample window lies inside
  the model's training period. The in-sample minus out-of-sample gap and the injected
  leak (R4) give only indirect evidence.
- **Replay commitments come after the fact.** In historical replay the commitment is
  made long after the horizon, so only the live run supports the claim that a signal was
  committed before its outcome. Replay and live results are reported separately.
- **That the metric definitions are right.** A consistently wrong definition replays
  perfectly. `liquidity_depth_usd`, for example, counts only liquidity near the current
  price tick: one in-sample window shows a −54% drop that coincides with a 3% price move
  out of the concentrated range, not with liquidity providers leaving.
- **That the table is re-derived from raw envelopes.** The verifier replays the
  committed table; rebuilding it from the envelopes with Track B's decoder is supported
  in principle but not implemented.

**Deviation from the plan.** The plan specified 500-block log pages; free-tier providers
rejected them, so 100-block pages were used.
