# 2. Related work

*Draft section R2 (Zhang Xinjie). Target: ~1 page of the 8–10 page report. Every
characterisation below was checked against the source's abstract page on 2026-11-18
(see "Source check" at the end); preprints are labelled as such.*

---

**Look-ahead bias in LLM-based financial forecasting.** A model whose training data
extends past the date its prompt pretends to be in can "remember" the outcome it is
asked to forecast. Look-Ahead-Bench [1] (preprint) measures this in practical financial
workflows rather than by probing stored facts through question answering: it tracks how
a model's performance decays across market regimes and reports significant look-ahead
bias, measured as alpha decay, for standard models such as Llama 3.1 and DeepSeek 3.2.
FinCAD [3] names the in-weights version *parametric* look-ahead bias and mitigates it at
inference time with context-aware decoding, without retraining. Both treat the model's
memory as the problem. We borrow Look-Ahead-Bench's contrast between periods before and
after a model's training cutoff (our 2023 Q4 in-sample and 2025 Q4 out-of-sample
windows) but not its numbers, which come from equities rather than on-chain assets. We
do not attempt FinCAD's correction: our point is that whatever a model remembers, a
third party should at least be able to check what it was *given*.

**Honest evaluation of LLM-discovered strategies.** Gençay [2] (preprint) makes two
points that shape our design. First, statistical controls alone do not catch leakage:
a deliberately leaky oracle passes deflated-Sharpe and backtest-overfitting tests, so
leakage has to be prevented structurally, by allowing the agent only tools whose
features cannot see the future. Second, the number of strategies tried has to be
counted and used to deflate reported performance. Under both controls, no
LLM-discovered strategy in that study survives out of sample. We adopt the structural
answer to the first point (a typed plan language over a fixed metric table, so the
model never touches raw data or computes a number) and an auditable version of the
second (§3). We make no comparison with its results. CryptoBench [5] supports the same
caution for our domain: across ten models it finds that agents retrieve crypto data
well but predict poorly. We therefore make no profitability claim.

**Replay and determinism of tool-using agents.** DFAH [4] (ICLR 2026 workshop; we cite
v4) is a protocol for replaying financial agents and comparing runs at the level of
final decisions, tool sets and ordered tool calls. Its descriptive experiments show the
levels diverge: one configuration repeated its decision in 84% of cases but its tool
sequence in only 26%. This is why we do not try to replay the model. We replay a
deterministic executor on a committed plan, so the comparison that matters, the
decision, is exact by construction, and the model's non-determinism is confined to
which plan it chose.

**Verification of AI outputs on chain.** The draft ERC-8274 [6] groups on-chain
verification of AI inference into four paradigms: zkML (a proof that a given model
produced an output), opML (optimistic execution with a fraud-proof window), TEE
(execution inside an attested enclave) and attestation (a result certified by
authorised signers). All four verify the *inference*. We verify something narrower and
cheaper: that the *inputs* of a decision existed at a stated block, and that a
deterministic program turns them into the committed signal. A zkML or TEE layer could
in principle sit above ours, but neither fits a 7B model at course scale, and neither
addresses which data the model was shown. ERC-8004 adds identity, reputation and
validation registries for agents; an empirical study of its deployments [7] (preprint)
finds that most registrations are placeholders, that reputation "cannot function as a
trust signal", and that 59–91% of reviewers show coordinated Sybil behaviour,
depending on the chain. We therefore rely on recomputation, not reputation.

**Committing to trials and signals.** Committing a hash on chain to show that something
existed before a time is an old idea, and hackathon projects (Aevum, Argus, NEXUS) have
applied it to trading signals. We treat them as prior art rather than academic
baselines, and we do not claim to be the first to commit signals on chain. Muavia [8]
(SSRN preprint) attacks the same weakness of deflated performance metrics that we do:
the trial count `N` is supplied by the researcher whose result it constrains. It commits
the trial set to a Merkle tree before evaluation, so `N` is the tree's leaf count, and
proves in zero knowledge (a STARK) that the reported strategy is the best committed one
and that the deflation was computed correctly. We treat it as a stronger construction
for the trial-counting part of our system, not as a baseline; its author also discloses
that he founded the company whose engine the paper evaluates. Our ledger is weaker: it
records a trial index with every commitment, and our rule baseline publishes its full
search log (48 pre-registered candidates), so the `N` used for deflation can be checked
rather than self-reported, but nothing proves which committed trial was reported.
The same kind of proof could also hide a strategy's parameters, which our verifier
currently has to read in full (§3.5).

**Positioning.** Prior work measures leakage inside a closed evaluation [1, 2, 3],
replays agents for the operator's own assurance [4], or verifies an inference on chain
without making its inputs checkable [6, 7]. The gap we address is the combination: input
provenance pinned to block heights that any outside party can re-fetch from an archive
node, a deterministic layer between the language model and the signal, and a
measurement of how much of that evidence actually verifies in practice and at what cost.
Our claim is limited to being the first to *measure* the verifiability and cost of
on-chain commitment for the point-in-time inputs of an LLM research agent.

---

### References cited in this section

Numbers [1]–[4] match R1.

[1] Benhenda, M. *Look-Ahead-Bench: a Standardized Benchmark of Look-ahead Bias in
Point-in-Time LLMs for Finance.* arXiv:2601.13770 (preprint, 2026-01).
[2] Gençay, E. *What survives honest evaluation? Leakage-safe, search-aware assessment
of LLM-driven trading strategy discovery.* arXiv:2608.27734 (preprint, 2026-08).
[3] Li, W. W., Wang, M., Ma, T. *Summoning the Oracle to Slay It: Mitigating Look-Ahead
Bias in Financial Backtesting with Large Language Models.* arXiv:2605.24564 v2
(EMNLP 2026 Main).
[4] Khatchadourian, R. *Replayable Financial Agents: A Determinism-Faithfulness
Assurance Harness for Tool-Using LLM Agents.* arXiv:2601.15322 v4 (2026-10; original
version accepted at the 2nd ICLR Workshop on Advances in Financial AI, 2026).
[5] Guo, J., Huang, S., Yao, Z., et al. *CryptoBench: A Dynamic Benchmark for
Expert-Level Evaluation of LLM Agents in Cryptocurrency.* arXiv:2512.00417 v5
(preprint, 2026-05).
[6] Shi, J., et al. *ERC-8274: AI Inference Proof Verification Interfaces.* Ethereum
ERC, status Draft, created 2026-05-26 (ethereum/ERCs pull request #1771).
[7] Xiong, X., Li, Z., Wei, W., Wang, Q., Knottenbelt, W., Wang, Z. *Can Trustless
Agents Be Trusted? An Empirical Study of the ERC-8004 Decentralized AI Agent
Ecosystem.* arXiv:2606.26028 v3 (preprint, 2026-10).
[8] Muavia, M. *Who Counts the Trials? A Committed Trial Ledger for Enforcing the
Deflated Sharpe Ratio in Zero-Knowledge.* SSRN 7187038 (preprint, posted 2026-07-27).

### Source check (2026-11-18)

| ref | checked against | result |
|---|---|---|
| [1] | arXiv abstract page | matches; single version, no venue, so "preprint" |
| [2] | arXiv abstract page | matches; v1 only, no venue |
| [3] | arXiv abstract page | matches; v2 comments field reads "EMNLP 2026, Main Conference" |
| [4] | arXiv abstract page | matches; v4 is the latest (2026-10-21). The page shows no withdrawal note, so the plan's warning about v2's withdrawn correlation figures could not be confirmed there; we cite v4 regardless |
| [5] | arXiv abstract page | matches; v5 is the latest (2026-05-15) |
| [6] | draft text in ethereum/ERCs PR #1771 | matches; the four paradigms are named "zkML, opML, TEE, Attestation" |
| [7] | arXiv abstract page | matches; v3 is the latest (2026-10-18). The draft's claim that "reputation can be manipulated" is supported by the abstract |
| [8] | SSRN abstract page, read by hand (automated access is blocked) | matches; sole author Mohammad Muavia (Mizan Verification, Inc.), posted 2026-07-27, two versions on SSRN. Merkle-committed trial set, `N` = leaf count, STARK proof of the maximum and the in-circuit deflation. The abstract's own declaration of interest is reflected in the text |
| Aevum, Argus, NEXUS | **not checked** | no links recorded in the plan; described only as "hackathon projects", without claims about what they do |
