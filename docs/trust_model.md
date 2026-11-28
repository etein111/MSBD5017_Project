# Trust model — what each level proves, and what it does not

> **Every verdict in this system attests byte integrity and replayability. It is *not*
> evidence of strategy quality, profitability, or freedom from p-hacking.** A signal can
> be completely verifiable and still lose money; a strategy can be profitable and still
> fail L1. The two questions are separate by design, and every report prints this line
> before its verdict.

> Gate 0 deliverable G6 (plan.md §E.3). One page, no hedging: every row states a
> claim the system can support and the trust assumption it still needs. The report's
> "what this will and will not show" section must be consistent with this file.

## The four levels

| Level | What is checked | What it **proves** | What it still **relies on** |
|---|---|---|---|
| **L0 temporal** | The cutoff block exists on the data chain and its hash matches the commitment; the commitment is at least `finality_depth` later; `cutoff < entry < horizon_end`; the commitment landed before `horizon_end`; the horizon is inside the policy bounds. When the commitment is on a **different chain** from the cutoff (Sepolia vs mainnet), the two ordering checks compare block *timestamps* instead of heights, using the 12 s slot time to convert the policy depth into a duration. | The declared input time **precedes** the commitment, and the commitment precedes the moment the outcome became observable. This is the only claim the chain itself attests. | Sepolia/mainnet block timestamps are accurate UTC and not skewed by more than the policy allows; the block that carried the event is not reorganised (bounded by `finality_depth`); the *deployed contract* enforces the same bounds — which it can only do on one chain (see the cross-chain assumption below). |
| **L1 data integrity** | Every file listed in the manifest hashes to its declared digest; every envelope re-fetches, on an **independent** provider, to the same response bytes; the envelope's block hash and timestamp match the canonical header; no envelope reads past the manifest's cutoff; the recomputed `dataset_root` equals the one committed on-chain. | The committed dataset **is** the chain's history at the declared height, and nothing in it was read after the cutoff. | The manifest is retrievable (content-addressed but not itself committed — see below); at least one honest RPC answers; the second provider is genuinely independent of the first. |
| **L2 pipeline replay** | `planHash` matches the committed value; `codeHash` names an executor this verifier actually has; the plan's cutoff, horizon and asset bind to the commitment; `execute(plan, table, version)` reproduces the decision from the committed table. | The signal is the **deterministic output** of the stated plan on the stated table. | The executor source for that `codeHash` is the code that ran (a malicious operator could commit a hash of code they did not run — the hash only makes *comparison* possible); the metrics table is the dataset-derived one (see the note below). |
| **L3 signal consistency** | `signalId` matches and re-derives from the commitment's own fields; `signalHash` matches the record; every decision-bearing field agrees with the commitment and with the replay (direction, status, confidence, evidence). | The published record **was not swapped** after the fact, and the contract's packed encoding agrees with the off-chain reference implementation. | L0–L2 hold. Nothing about whether the signal is any good. |

## The four things this system explicitly does **not** prove

1. **That the data was used.** A commitment proves a hash existed before a block. It
   cannot prove the agent's decision depended on that data.
2. **That the reasoning is sound.** L2 replays a *plan*; it does not audit the LLM
   that chose the plan. The model is outside the audited surface.
3. **That the model weights contain no memory of the future.** Parametric look-ahead
   lives inside the weights and is invisible to every pipeline check here. The 2025
   Q4 OOS window and the L positive control are *indirect* observations, not proof.
4. **That the signal has predictive value.** All returns are paper-trading, gross of
   fees and slippage, and reported against stated baselines only.

## Five trust assumptions worth naming out loud

**L1 can be sampled, and sampling is a weaker claim.** A real replay window here holds
~55,000 envelopes, one RPC call each on two providers. Re-fetching all of them for every
signal is hours of work, so `VerifyConfig.max_envelopes` (CLI: `--max-envelopes`) caps
the number re-fetched. The sample is drawn by sorting on `sha256(dataset_root, path)` and
taking the head, which makes it reproducible and **not operator-controlled** — but a
passing sampled check is a probabilistic statement, not a proof. Every report carries
`integrity.envelopes_checked / envelopes_total` and sets `sampled: true`; the E1 table
must state the sample size next to `V_partial`. All *file digests* are checked regardless,
because those are cheap local reads.

**A wrong metric definition verifies perfectly.** L2 replays `execute(plan, table)`; if
`borrow_rate` were scaled wrongly, or `net_flow_usd` used the wrong sign convention,
replay would still succeed and L3 would still pass — the numbers are *consistent*, just
consistently wrong. Provenance is not measurement validity. This is why the metric
definitions are versioned (`metrics/1.0`) and why Track B's `borrow_rate` scale has to be
agreed by hand: no level of this verifier can catch a definitional error.

**The manifest's own bytes are not on-chain.** Only `dataset_root` is. The verifier
therefore does not trust the manifest's *content*: it recomputes the root from the
file list (any edit breaks it), and it cross-checks the fields that matter against the
chain (the cutoff block hash) and against the commitment (the dataset root).
The one thing a tampered manifest could still do is point at *different* envelopes
that happen to hash to the same digests — which is a preimage attack on SHA-256.

**The metrics table is inside the manifest, not re-derived from the envelopes by
this verifier.** `artifacts/metrics_table.json` is listed in `files[]`, so its bytes
are committed with the dataset and checked by L1; L2 then replays on that table.
The stronger construction — rebuild the table from the raw envelopes with Track B's
decoder and compare the digest — is supported in principle (the decoder and the
metric functions are deliberately separable) but is **not implemented here**, and
the report must say so rather than imply it. `VerifyConfig`/`verifier.verify` names
the table source in every report (`table_source`).

**Two providers can be one node wearing two hats.** Offline, the verifier replays
one recording twice; the report says `same_capture=true` in that case. The
independence claim is only as good as the two endpoints actually used, and C7 is
what makes it real.

**Blocks are not comparable across chains, and the contract's live check is inert.**
The data lives on mainnet (height ~26.4M in 2026) and the ledger on Sepolia
(~12.1M). `SignalLedger.commitSignal` compares `block.number` with `entryBlock` and
`horizonEndBlock`, which are mainnet heights: on Sepolia those comparisons are
always true, so on-chain `COMMITTED_AFTER_ENTRY` proves nothing for a cross-chain
commitment. The verifier therefore checks the timeline with block **timestamps**
(L0, above), and the live submitter (`verifier/submitter.py`) refuses to send once
the mainnet head has reached the entry block, recording both heads in its receipt.
The `commit <= entry` claim is thus an *off-chain, auditable* check plus a
timestamp bound — not a contract-enforced one. This is a limit of the frozen ABI,
not an implementation shortcut, and the report must state it.

**L1 is a per-class summary, not a per-file dump.** A 55k-envelope dataset used to
produce two report lines per envelope. The verifier now reports one aggregate pass
(`l1.envelopes_verified`) and, per failure class, a count plus at most three
examples. Nothing is dropped from the *decision*: every failure still names its
class and the first failing envelope, and `integrity.*` still carries the counts.

## What an attacker who controls the operator can still do

| Attack | Caught? | Why |
|---|---|---|
| Commit a dataset, then serve different data | Yes (L1) | Digests are recomputed from the bytes the verifier fetches. |
| Use after-cutoff data and claim an earlier cutoff | Yes (L1) | Every envelope names a block; a read past the cutoff is `PIT_VIOLATION`. |
| Commit after seeing the outcome, then backdate | Yes (L0) | `commit < horizon_end` is checked against the chain's timestamps; the live submitter additionally refuses to send after the mainnet head reaches `entry`, though for a cross-chain commitment that bound is off-chain (see the cross-chain assumption). |
| Swap the signal record | Yes (L3) | `signalHash` and the re-derived `signalId` both break. |
| Run different code than the committed `codeHash` | **Partly** | The verifier can only compare against the code it has; the hash makes the claim *checkable*, not *enforced*. |
| Commit a plan the model did not produce | **No** | There is no signature from the model, and its output is not reproducible. This is the L2 boundary and is stated as such. |
| Report a fabricated outcome | **No** (and it does not matter) | `settle` is self-reported; the evaluation recomputes outcomes from public price history instead. |
| Hide losing trials | **Partly** | Every commit and every `commitTrial` increments the on-chain counter, so `N` is auditable *for trials that went on-chain*. Trials never committed are invisible. |
