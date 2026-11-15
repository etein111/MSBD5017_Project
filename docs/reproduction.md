# Reproduction (C7) — the one-page instruction sheet

You are the third party. You did not produce these signals, you do not have the
operator's database, wallet or model, and you should assume the operator might be
lying. Your job is to decide, per signal, how far the evidence goes.

Give yourself about 30 minutes the first time.

---

## 0. What you need

* Python 3.11 (`python --version`)
* this repository, and nothing else from the operator
* **either** two public RPC endpoints for Ethereum mainnet (one of them archive) and
  one for Sepolia, **or** a `chain-recording.json` file someone captured earlier
* the published bundle directory (`manifest.json` + `envelopes/` + `artifacts/`)
* the contract address and the block it was deployed at

For an honest C7 run the two data endpoints must be **different providers**. Using
the same URL twice makes `independent=true` in the report a lie.

## 1. Install

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

No GPU, no API key, no wallet. If any of those appear necessary, stop — something is
wrong with the instructions, not with you.

## 2. Run

Offline (a recording — what the demo ships with):

```bash
python -m verifier.cli reproduce \
    --bundle runs/demo/bundle \
    --recording runs/demo/chain-recording.json \
    --address 0x5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e5e \
    --deploy-block 23105000 --to-block 23105000 \
    --out runs/reproduction.json
```

Live (the real thing):

```bash
python -m verifier.cli reproduce \
    --bundle bundles \
    --rpc-data-a "$MAINNET_RPC_A" \
    --rpc-data-b "$MAINNET_RPC_B" \
    --rpc-settlement "$SEPOLIA_RPC" \
    --data-chain-id 1 --settlement-chain-id 11155111 \
    --address "$LEDGER_ADDRESS" \
    --deploy-block "$DEPLOY_BLOCK" --to-block "$HEAD_BLOCK" \
    --max-envelopes 500 \
    --out runs/reproduction-live.json
```

**About `--max-envelopes`.** A real window holds ~55,000 envelopes; re-fetching every one
on two providers, for every signal, is hours of RPC. `--max-envelopes N` re-fetches a
deterministic sample of N (drawn from the committed `dataset_root`, so you cannot be
steered away from the dirty ones) and reports it as `sampled: true`. `0` (the default)
means *all*, which is the only setting that gives a proof rather than a probabilistic
statement. If you sample, say so in your sign-off — the number goes in the report.

`--bundle` is either a single bundle (a `manifest.json` at its top) or a directory
whose subdirectories are named by `signal_id`.

Exit code `0` means every signal verified completely; `1` means at least one did
not; `2` means the command could not run (bad path, unreachable RPC).

## 3. Read the output

Two things to look at, in this order.

**The funnel.** `committed → L0 → L1 → L2 → L3`. A drop is information, not failure.
Where it drops tells you which claim broke.

**The failure codes.** Each one names a *cause*, and three of them mean "I could not
check" rather than "the operator cheated":

| code | meaning | whose problem |
|---|---|---|
| `MISSING_MANIFEST` | the bundle is not retrievable | availability |
| `DATA_UNAVAILABLE` | your RPC cannot serve that height | your infrastructure |
| `PROVIDER_DIVERGENCE` | your two RPCs disagree | infrastructure; **not** evidence of tampering |
| everything else | an integrity claim failed | the operator's |

If you see `PROVIDER_DIVERGENCE`, switch providers and re-run before drawing any
conclusion. The verifier asks the first provider before naming a cause, but only the
operator of the two endpoints can tell you which one is wrong.

## 4. Cannot verify ≠ refuted

A signal you could not check is not a signal that failed. Count them separately.
`V_partial` and `V_complete` are computed over *committed* signals; uncheckable ones
are excluded from those rates and reported next to them.

## 5. Sign off

Fill in [`reproduction_report.md`](reproduction_report.md): machine, Python version,
the two RPC providers you actually used, `V_commit` / `V_partial` / `V_complete`, the
failure histogram, and one sentence on what you could not check. Put your name on it.
The value of this exercise is that the number comes from someone who had no part in
producing the signals.

---

## Troubleshooting

| symptom | likely cause |
|---|---|
| `recording has no capture for chain 1` | the recording was made for a different chain id; pass `--data-chain-id` |
| every signal `DATA_UNAVAILABLE` at L0 | the endpoint is not an archive node |
| `CODE_VERSION_UNKNOWN` on all signals | the checkout's `agent/executor/` differs from the one that produced them; check out the commit named in the report's `code_hash_source` |
| `HASH_MISMATCH` on one envelope only | either a tampered envelope or an RPC that re-encodes responses differently; re-run with a different second provider |
| all checks pass but `verdict=partial` | L2 or L3 failed; read the leaf check names in `levels` |
