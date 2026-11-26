# 3. Trust model and system design

*Draft section R3 (Zhang Xinjie). Target: ~0.5–1 page; `plan.md` merges it with R1 into
the Methods chapter. It describes what the code does as of 2026-11-18 and must stay
consistent with `docs/trust_model.md`, which is the authoritative per-level table.
Dataset figures come from `docs/track_b_acceptance.md`; experiment results belong in R4.
Updated 2026-11-23 for the interim feedback: §3.0 scope, §3.2a data-access limits, live
figures in §3.4, strategy privacy in §3.5. Live figures updated to 2026-11-26 (34
commitments); the final count follows when the live run ends on 2026-11-28.*

---

## 3.0 What is claimed

The system makes a claim about **inputs and timing**, not about **reasoning**. A
commitment shows that a signal, the data it was computed from and the rule that turned
one into the other were fixed before the outcome could be seen, and the verifier checks
that claim from public sources. It does not show that the rule was a good one, that the
language model chose it for sound reasons, or that it will make money. These are two
different properties, a *timely input commitment* and a *proof of sound reasoning*, and
the design delivers only the first (§3.5). The experiment is sized to match: two assets,
one fixed metric catalogue, and one question, namely how much of this evidence a third
party can actually verify, and at what cost.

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

**Why on-chain data only.** Centralised exchange and aggregator APIs (Binance, OKX,
Birdeye) are easier to query and cover more markets, but their answers are not tied to a
block hash, and a second, independent source cannot reproduce the same bytes. L1 depends on
both properties, so these sources would turn a checkable input into a trusted one. They
remain an option for exploration outside the committed pipeline.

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

## 3.2a Data-access limits and how the pipeline handles them

The pipeline relies on public RPC endpoints, so their limits shape the design. Block-range
limits were probed before the backfill (2026-11-11); the others surfaced during the
backfill and the live run.

| Limit | What we saw | Handling |
|---|---|---|
| Block range per `eth_getLogs` | dRPC answered 10- and 100-block pages but returned HTTP 400 for 500; Alchemy's free tier allows 10 blocks | 100-block pages on dRPC, on a fixed absolute grid; the plan's 500-block pages were dropped |
| Request rate and reliability | On public dRPC: dropped connections, TLS record-layer errors, truncated responses and HTTP 308/408 during the 40 h backfill | Retries cover these and HTTP 429/5xx. Client-side pacing at 4–5 requests/s; up to 4 attempts per request with exponential backoff (1, 2, 4 s), honouring `Retry-After` up to 60 s; after a process exits, the backfill restarts from the first missing query with 60–300 s delays |
| Concurrent load | Verifying two signals in parallel hit 39 `503`s across two providers (2026-11-21) | Verification runs one signal at a time; that day each then passed on its first run |
| Historical access | Mainnet archive state was readable at both window starts; public Sepolia nodes have pruned logs near the ledger's deploy block | Index only the blocks the day's commitments landed in; a full duplicate rescan needs an archive Sepolia node |
| Bundle host | Some manifest downloads from `raw.githubusercontent.com` failed (TLS errors on 2026-11-20 and 11-22, a failed download on 11-25); on 2026-11-24 it answered HTTP 503 for 5–66 of the 2,896 envelope files in each of three ~55-min full re-fetches, and on 11-26 two runs of one signal lost 1,546 and 2,516 files while the data providers also refused or dropped requests. Both are reported as `MISSING_MANIFEST` | Rerun the signal; the remote files matched the local copies byte for byte each time. On 11-24 the four signals were verified from a local checkout of the data repository at the committed hash instead (§3.4) |

**Caching.** Every answer is stored in SQLite under its exact query. Because live queries
sit on the same 100-block grid every day, consecutive runs share most queries: the first
day fetched all 2,896 envelopes from scratch, and later days needed at most about 800
requests each. A restart
resumes from the cache without changing any envelope, and the cache is per provider, so the
live run stays on one provider. The backfill took 22.0 h (IS, 13 process segments) and
18.5 h (OOS, 8 segments) at a 99.9% request success rate (`docs/b1_backfill.md`).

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
receipt. As of 2026-11-26 the live run has made 34 commitments over nine days, and all 34
verify `complete`, with all 2,896 envelopes of each re-fetched from two providers (Alchemy
and dRPC). All but four were verified from their public URLs. For the four of 11-24 the
bundle host kept failing (§3.2a), so they were verified from a clean checkout of the data
repository at the commit hash their URIs name; that checkout's git tree hash for the
bundles equals the one GitHub serves at that hash, so the bytes checked are the bytes
published, but those four do not show that the public URL itself was reachable. Each
commitment landed 2,557–5,725 s after its cutoff (median 3,895 s) against a required
768 s, and the mainnet head was at least 336 blocks before entry when it was sent
(`eval/results/live/`). Twelve of the 34 needed more than one verifier run (18 extra runs
in all) because a provider or the bundle host failed to answer; no run found a mismatch.
One send also failed after its transaction was mined (2026-11-26): the settlement RPC
returned the receipt but no header for its block, so the record was rebuilt from the
chain, with the transaction input checked byte for byte against the calldata the
submitter builds, and the submitter now retries that read.

## 3.5 What the design does not prove

- **That the data was used, or the reasoning sound.** A commitment proves that a hash
  existed before a block; L2 replays the plan, not the model that chose it. The model's
  free-text reasoning is excluded from every hash. A signal can be committed on time,
  verify `complete`, and still be wrong (§3.0).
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
- **That the strategy stays private.** To replay a decision, the verifier must read the
  plan, so a committed strategy's template, direction and threshold become public with
  its bundle. A zero-knowledge proof that the committed plan, applied to the committed
  table, yields the committed decision would keep the parameters hidden. It proves less
  than zkML (§2 [6]): it covers a small integer program, not a model. We have not
  implemented it.

**Deviation from the plan.** The plan specified 500-block log pages; the provider
rejected them, so 100-block pages were used (§3.2a).
