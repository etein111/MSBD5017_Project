# Sepolia deployment record (C3)

> **Status: not deployed yet.** This file is the record *sheet*, pre-filled with the
> exact commands. It stays empty until someone runs them with a funded key, and the
> report must not cite an address that is not written here. Everything downstream
> (`--address`, `--deploy-block`) depends on the two rows below, so fill them in the
> same hour you deploy.

## What gets deployed, and why two of them

`SignalLedger` has one deployment-time policy switch,
`requireCommitBeforeEntry` (see `contracts/README.md`):

| instance | `LIVE_MODE` | claim it supports | used by |
|---|---|---|---|
| **replay ledger** | `false` | `commit_block < horizon_end_block` — the honest claim for a run committed after the fact | I2 (replay experiments) |
| **live ledger** | `true` | additionally `commit_block <= entry_block` — the strong claim | I3 (two-week live window) |

Mixing them would either fail every replay signal or weaken the live claim to the
replay one, so two deployments are expected.

## Commands

```bash
export SEPOLIA_RPC_URL="https://eth-sepolia.g.alchemy.com/v2/..."
export PRIVATE_KEY="0x..."          # never commit; use a throwaway faucet key
export ETHERSCAN_API_KEY="..."

cd contracts
forge install foundry-rs/forge-std --no-commit     # once

# replay ledger
LIVE_MODE=false forge script script/Deploy.s.sol \
    --rpc-url "$SEPOLIA_RPC_URL" --broadcast --verify -vv

# live ledger
LIVE_MODE=true forge script script/Deploy.s.sol \
    --rpc-url "$SEPOLIA_RPC_URL" --broadcast --verify -vv
```

The script prints `SignalLedger <address>`, `minHorizon`, `maxHorizon`,
`requireCommitBeforeEntry`, `deployer` and `block`. Copy them into the tables.

## Record

### Replay ledger (`requireCommitBeforeEntry = false`)

| field | value |
|---|---|
| address | _fill in_ |
| deploy block | _fill in_ |
| deploy tx | _fill in_ |
| deployer | _fill in_ |
| `minHorizon` / `maxHorizon` | 100 / 216000 |
| Etherscan source verified | _yes / no_ |
| constructor args | `100, 216000, false` |

### Live ledger (`requireCommitBeforeEntry = true`)

| field | value |
|---|---|
| address | _fill in_ |
| deploy block | _fill in_ |
| deploy tx | _fill in_ |
| deployer | _fill in_ |
| `minHorizon` / `maxHorizon` | 100 / 216000 |
| Etherscan source verified | _yes / no_ |
| constructor args | `100, 216000, true` |

### First commitment (smoke test)

| field | value |
|---|---|
| signal id | _fill in_ |
| `commitSignal` tx | _fill in_ |
| block | _fill in_ |
| trial index returned | _fill in_ |

Verify it end to end:

```bash
python -m verifier.cli index --rpc-settlement "$SEPOLIA_RPC_URL" \
    --address <ledger> --deploy-block <deploy block> --to-block <commit block> \
    --out runs/sepolia/events.jsonl

python -m verifier.cli verify --bundle <bundle> \
    --rpc-settlement "$SEPOLIA_RPC_URL" --rpc-data-a "$MAINNET_RPC_A" \
    --rpc-data-b "$MAINNET_RPC_B" --events runs/sepolia/events.jsonl
```

## Three things that will silently ruin this

1. **Losing the deploy block.** Without it the indexer starts at 0 and pages through
   the entire chain; with a wrong one it scans a range that contains no events and
   reports "0 commitments", which looks like "the operator committed nothing".
2. **Mixing up the two addresses.** A replay signal verified against the live ledger
   fails `COMMITTED_AFTER_ENTRY` (or is simply not found). The address is part of the
   report's provenance, not a detail.
3. **A trimmed or pruned Sepolia node.** `eth_getBlockByNumber` on a pruned height
   returns `null`; the verifier reports `DATA_UNAVAILABLE`, which is correct but
   looks like an integrity problem until you know the difference.
