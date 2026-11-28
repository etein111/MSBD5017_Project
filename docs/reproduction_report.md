# Third-party reproduction report (I5)

> **Status: executed 2026-11-17 by Zhang Pei (Track C).** The signals were produced by
> Track A's I1 orchestrator, not by the signer, so the independence the plan asks for
> holds at the level of *who produces signals*. The run used a fresh clone and a fresh
> interpreter environment, but it did run on the same physical machine — that residual
> limitation is stated in §4 rather than papered over.

## 1. What was run

| field | value |
|---|---|
| harness | `python -m verifier.cli reproduce` (`verifier/1.0`) |
| code | fresh clone of the repository at commit `82dd314`, into an empty directory |
| environment | Windows 11, Python 3.11.5, a new `venv` (dependencies reused from the interpreter's site-packages — see §4) |
| bundles | 12 committed replay bundles (`config C`), addressed by `bundle-index.json`, 6 IS and 6 OOS, spread with stride 8 across each window |
| commitments | `runs/c7/events.jsonl` (what an indexer would have returned for the replay ledger) |
| settlement chain | `runs/c7/settlement-recording.json` — **replay-mode** headers (the replay sends no Sepolia transaction) |
| data provider A (headers) | `https://rpc.flashbots.net` |
| data provider B (payload re-fetch) | `https://eth.drpc.org` |
| L1 sampling | `--max-envelopes 16`: 16 of 2,894 envelopes re-fetched per signal, deterministic sample keyed by `dataset_root`; **all** 2,895 file digests checked |
| wall-clock | 9.1 minutes for 12 signals |

Exact command (paths as used in the clean room; run from the clone's root):

```bash
python -m verifier.cli reproduce \
    --bundle ../input \
    --events ../input/events.jsonl \
    --settlement-recording ../input/settlement-recording.json \
    --rpc-data-a "https://rpc.flashbots.net" \
    --rpc-data-b "https://eth.drpc.org" \
    --max-envelopes 16 \
    --out ../out/reproduction.json
```

## 2. Result

| metric | value |
|---|---|
| signals committed (indexed) | 12 |
| `V_commit` | 1.000 |
| `V_partial` | 1.000 |
| `V_complete` | **1.000** |
| funnel | 12 committed → 12 L0 → 12 L1 → 12 L2 → 12 L3 |
| failure histogram | empty |
| uncheckable (infrastructure) | 0 |

All twelve signals reached L3. L0 passed with the replay commitment 100 blocks (1,200 s)
after the cutoff and well before the horizon, using the cross-chain timestamp comparison
(Sepolia height vs mainnet height are not comparable). L1 re-fetched the sampled envelopes
from a live provider and matched every file digest; L2 replayed the plan with the
committed executor; L3 re-derived `signalId` and matched every decision field.

*Evidence:* `eval/results/reproduction/summary.json` (aggregate) and
`eval/results/reproduction/run.log` (full console output).

## 3. The operator-side full check (not independent)

The same harness, run by the operator over the whole replay set with
`max_envelopes = 0`, verified **104/104** C signals with **all 2,894 envelopes** per
signal (`sampled = false`), `V_complete = 1.000`
(`eval/results/replay/summary.json`). This is the stronger *data* check, but it is not
third-party evidence: it uses the recorded chain built from the same bundle
(`same_capture = true`). The two runs together are the intended division of labour:
full coverage where independence is weaker, independent providers where coverage is
sampled.

## 4. What this does and does not show

**It shows.** A third party with the published bundles, the event list and two public
mainnet endpoints can reproduce the ledger's claims for 12 of 12 sampled signals: every
sampled envelope on the live provider matched the committed bytes, every file digest
matched, the executor reproduced every decision, and no signal failed a level.

**It does not show.**

* **That a real Sepolia commitment verifies.** The settlement half of this run is
  replay-mode: the commitments are not transactions on the deployed ledger, so *this run*
  cannot support `commit ≤ entry`. Real commitments do exist now: I3 put 34 on the live
  ledger (2026-11-18 – 11-26), all verified `complete`, with 336–475 blocks of lead before
  entry (`eval/results/live/`, `report/R3_trust_model.md` §3.4). Those were verified by the
  operator's teammate, not in this clean-room run; their bundles are public, so a third
  party can re-run `index` + `verify` to reproduce them.
* **Full data coverage per signal.** 16 of 2,894 envelopes were re-fetched per signal
  (0.55%). L1 is probabilistic here and the report says `sampled: true`; the operator-side
  run in §3 covers all envelopes.
* **Full provider independence for every method.** The two public endpoints have different
  capabilities: `rpc.flashbots.net` serves block headers but whitelists out `eth_call` and
  `eth_getLogs`; `eth.drpc.org` serves all three. So headers are cross-checked on a second
  operator, while payloads are re-fetched on dRPC — the same provider family that captured
  the data. A second archive provider that also serves `eth_getLogs` was not available on
  a free endpoint (blastapi returns HTTP 400 for `eth_getLogs` at archive heights; merkle.io
  rate-limits). This is an infrastructure limit, and it is the honest reason the
  "two independent providers" claim is weaker here than the design intends.
* **A different physical machine.** The clone and the interpreter are fresh, but the host
  is the one that also holds the operator's checkout. A genuinely separate machine (or CI
  runner) would close the last gap; the plan's instruction is met in spirit, not literally.

## 5. Sign-off

| item | value |
|---|---|
| operator of the run (name) | Zhang Pei (张沛) |
| date | 2026-11-17 |
| OS / Python | Windows 11 / Python 3.11.5 |
| how the code was obtained | fresh `git clone` of the repository at `82dd314` |
| data provider A (name / URL) | Flashbots / `https://rpc.flashbots.net` (headers) |
| data provider B (name / URL) | dRPC / `https://eth.drpc.org` (payload re-fetch) |
| settlement RPC | replay-mode recording (`runs/c7/settlement-recording.json`) |
| ledger address / deploy block | replay-mode, not Sepolia (deployed ledgers: live `0x8Ce4…6F17` @ 12153590, replay `0x0302…aC93` @ 12153592) |
| signals committed / checkable | 12 / 12 |
| L1 envelopes checked / total (`--max-envelopes`) | 16 / 2,894 per signal (sampled) |
| `V_commit` | 1.000 |
| `V_partial` | 1.000 |
| `V_complete` | 1.000 |
| failure histogram | empty |
| wall-clock time to run | 9.1 minutes |
| what could not be checked, and why | a real Sepolia commitment *in this run* (the settlement half is replay-mode; the 34 live commitments were verified separately in I3); full 2,894-envelope coverage at independent providers (sampling + provider method limits); a second machine |

**Signature:** Zhang Pei (张沛)  **Date:** 2026-11-17
