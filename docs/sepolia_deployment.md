# Sepolia deployment record (C3)

> **Status: deployed 2026-11-17 (UTC 09:45–09:46).** Both ledgers are on Sepolia
> (chain id 11155111) and their parameters were read back from chain (see
> *On-chain check* below). Source is **not yet verified on Etherscan** and the
> first-commitment smoke test is **not done yet**. The report must not cite an
> address that is not written here. Everything downstream (`--address`,
> `--deploy-block`) depends on the two tables below.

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
| address | [`0x0302a0224F9347EBc88124453a80EB7898B3aC93`](https://sepolia.etherscan.io/address/0x0302a0224F9347EBc88124453a80EB7898B3aC93) |
| deploy block | `12153592` |
| deploy tx | [`0x985e2c619dee841a445f27dd6af5db9593048c2981a7c8c1272eaae50bc2bddf`](https://sepolia.etherscan.io/tx/0x985e2c619dee841a445f27dd6af5db9593048c2981a7c8c1272eaae50bc2bddf) |
| deployer | `0x8703Add845987738A745817f286a387105Bc1471` |
| `minHorizon` / `maxHorizon` | 100 / 216000 |
| Etherscan source verified | no (not yet) |
| constructor args | `100, 216000, false` |

### Live ledger (`requireCommitBeforeEntry = true`)

| field | value |
|---|---|
| address | [`0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17`](https://sepolia.etherscan.io/address/0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17) |
| deploy block | `12153590` |
| deploy tx | [`0xfbec949203000f560d63d157ff70962b3627f4468ca6903dcd007c39353b68c0`](https://sepolia.etherscan.io/tx/0xfbec949203000f560d63d157ff70962b3627f4468ca6903dcd007c39353b68c0) |
| deployer | `0x8703Add845987738A745817f286a387105Bc1471` |
| `minHorizon` / `maxHorizon` | 100 / 216000 |
| Etherscan source verified | no (not yet) |
| constructor args | `100, 216000, true` |

### How this deployment was run

- Deployer `0x8703…1471` is a throwaway key created for this purpose, funded with
  0.05 Sepolia ETH from the Google Cloud Web3 faucet. The key is kept outside the
  repository and is not shared.
- Foundry 1.9.0, solc 0.8.26 (`via_ir`, 200 runs). Before broadcasting, `forge test`
  passed (21/21, including the invariant suite) and both deployments were dry-run.
- Order: live ledger first (deployer nonce 0), then replay ledger (nonce 1).
  Gas used 6,562,580 and 6,562,568; total cost ≈ 0.0005 Sepolia ETH.
- RPC: public `https://ethereum-sepolia-rpc.publicnode.com`; no Etherscan key was set,
  so `--verify` was not passed.
- Foundry's own records are committed under
  `contracts/broadcast/Deploy.s.sol/11155111/` (transactions and receipts, no keys).
- The `block` value the script prints is the block it *simulated* against
  (12153588 / 12153590); the deploy blocks above are the ones from the receipts.
  Use the receipt blocks as `--deploy-block`.

### On-chain check (read back 2026-11-17)

| | live ledger | replay ledger |
|---|---|---|
| deployed code size | 4107 bytes | 4107 bytes |
| `minHorizon()` | 100 | 100 |
| `maxHorizon()` | 216000 | 216000 |
| `requireCommitBeforeEntry()` | `true` | `false` |
| receipt status | success | success |

Reproduce with:

```bash
cast call <address> "requireCommitBeforeEntry()(bool)" --rpc-url "$SEPOLIA_RPC_URL"
```

**Independent re-check (2026-11-17, Zhang Pei).** Read back from
`https://ethereum-sepolia-rpc.publicnode.com` at head `12,154,681` without the deployer's
machine or key: both addresses have 4,107 bytes of code, `minHorizon()=100`,
`maxHorizon()=216000`, and `requireCommitBeforeEntry()` is `true` / `false` as recorded
above. The two-address split is therefore verified from the chain, not only from the
deployment log.

### Still to do

1. **Etherscan source verification** for both addresses (needs an Etherscan API key):
   `forge verify-contract <address> src/SignalLedger.sol:SignalLedger --chain sepolia
   --constructor-args $(cast abi-encode "constructor(uint64,uint64,bool)" 100 216000 <true|false>)`.
   Without a key the source is not visible in a block explorer; this affects readability,
   not the contract's behaviour or any verifier check.
2. **First commitment smoke test** on the live ledger (table below).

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
