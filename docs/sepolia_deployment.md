# Sepolia deployment record (C3)

> **Status: deployed 2026-11-17 (UTC 09:45–09:46).** Both ledgers are on Sepolia
> (chain id 11155111) and their parameters were read back from chain (see
> *On-chain check* below). The first commitment went in on 2026-11-18, and the I3 live
> run ended on 2026-11-26 with 34 commitments (trial 1–34). **Source verified on
> Etherscan on 2026-11-28** (and `exact_match` on Sourcify; Blockscout verified) — see
> *Source verification* below. The report must not cite an address that is not written
> here. Everything downstream (`--address`, `--deploy-block`) depends on the two tables
> below.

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
| Etherscan source verified | ✅ [yes](https://sepolia.etherscan.io/address/0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17#code) (2026-11-28); Sourcify `exact_match`; Blockscout `Pass - Verified` |
| constructor args | `100, 216000, false` |

### Live ledger (`requireCommitBeforeEntry = true`)

| field | value |
|---|---|
| address | [`0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17`](https://sepolia.etherscan.io/address/0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17) |
| deploy block | `12153590` |
| deploy tx | [`0xfbec949203000f560d63d157ff70962b3627f4468ca6903dcd007c39353b68c0`](https://sepolia.etherscan.io/tx/0xfbec949203000f560d63d157ff70962b3627f4468ca6903dcd007c39353b68c0) |
| deployer | `0x8703Add845987738A745817f286a387105Bc1471` |
| `minHorizon` / `maxHorizon` | 100 / 216000 |
| Etherscan source verified | ✅ [yes](https://sepolia.etherscan.io/address/0x0302a0224F9347EBc88124453a80EB7898B3aC93#code) (2026-11-28); Sourcify `exact_match`; Blockscout `Pass - Verified` |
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

### Source verification (2026-11-28)

The standard-json input was reconstructed from `contracts/src/SignalLedger.sol` with
solc 0.8.26, optimizer 200, `viaIR`, `metadata.bytecodeHash = "ipfs"`, remapping
`forge-std/=lib/forge-std/src/`. Its metadata hash matches the CBOR trailer of the
deployed runtime code byte for byte, and the only runtime differences are the immutable
slots that carry the constructor arguments.

| venue | live ledger | replay ledger |
|---|---|---|
| Sourcify | [`exact_match`](https://repo.sourcify.dev/11155111/0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17) | [`exact_match`](https://repo.sourcify.dev/11155111/0x0302a0224F9347EBc88124453a80EB7898B3aC93) |
| Blockscout | [`Pass - Verified`](https://eth-sepolia.blockscout.com/address/0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17#code) | [`Pass - Verified`](https://eth-sepolia.blockscout.com/address/0x0302a0224F9347EBc88124453a80EB7898B3aC93#code) |
| Etherscan | ✅ verified 2026-11-28 | ✅ verified 2026-11-28 |

`exact_match` means the source, settings and constructor arguments reconstruct the
deployed bytecode exactly (metadata included). Etherscan returned the same result on
2026-11-28: both addresses now report 11,121 characters of source, contract
`SignalLedger`, compiler `v0.8.26+commit.8a97fa7a`.

### Still to do

1. ~~Etherscan source verification~~ — done 2026-11-28 (API v2, `chainid=11155111`);
   both addresses return 11,121 characters of source with compiler
   `v0.8.26+commit.8a97fa7a`.
2. ~~First commitment smoke test~~ — done 2026-11-18 (table below).

### First commitment (smoke test)

Sent 2026-11-18 by the deployer wallet `0x8703…1471` to the **live** ledger, from
`runs/i3/2026-11-18` (I3 day 1, rule plan `trend_follow` BUY θ=0.01, both decisions HOLD).
Mainnet cutoff `26441100` (hash `0x34464b72…14abd57d`), entry `26441952`, horizon end
`26449152`; the mainnet head was `26441573` just before sending, 379 blocks before entry.

| field | WETH | WBTC |
|---|---|---|
| signal id | `0x4ffea663b193f0882f784b279c7b15e67698f73a7d45f8b19a97786af06ed800` | `0x41a4d0700b108088604b91c43cd705a6b8e6347c0b060fe7dfbad20601dade49` |
| `commitSignal` tx | [`0xb917a833…25c0d0`](https://sepolia.etherscan.io/tx/0xb917a833c336c30667ef507930dcc339b98320d30c532fe956ab72d34525c0d0) | [`0xb3aabd90…1f7418`](https://sepolia.etherscan.io/tx/0xb3aabd90bf5f44668b9d0dba80b7b63e5e44839b874130ee762490340b1f7418) |
| block | `12161096` (11:14:12 UTC) | `12161098` (11:14:36 UTC) |
| trial index returned | `1` | `2` |
| gas used | 1,132,081 | 1,034,161 |
| `manifest_uri` | `https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/15a5d9ed125bfe6dbac22d93acb02503fe51c020/live/2026-11-18/bundles/WETH-0-trend_follow/manifest.json` | same base, `WBTC-0-trend_follow` |

Both receipts are `status 1`. At a Sepolia gas price of ~21 wei the two commitments
cost about 5×10⁻¹¹ ETH; the wallet still holds 0.0495 ETH. Gas *used* (~1.1M per
commitment, dominated by the 11-field event and the `manifest_uri` string) is the
number that carries over to mainnet pricing.

**End-to-end verification (2026-11-18): both `complete`.** Run from the *public* bundles
(the `manifest_uri` above), not the local run directory, with the ledger re-indexed from
the deploy block (`index` found exactly these 2 commitments). Data providers: Alchemy
(A) and public dRPC (B), reported as `independent=true`.

| | WETH | WBTC |
|---|---|---|
| verdict | `complete` (L0–L3 all pass) | `complete` (L0–L3 all pass) |
| L0 `finalized` (cross-chain, by timestamp) | 5,689 s after cutoff (needs 768 s) | 5,713 s after cutoff |
| L0 `commit_before_horizon` | 5,689 s < 96,624 s | 5,713 s < 96,624 s |
| L1 envelopes re-fetched | 2,896 / 2,896 (`sampled=false`) | 2,896 / 2,896 (`sampled=false`) |
| L2 replay | HOLD, status OK | HOLD, status OK |

Full L1 re-fetch took about 37 minutes per signal. This is the first real cross-chain
commitment to pass L0's timestamp path (`track_c_handover.md` §11.2).

Running it exposed a CLI bug, fixed on the same branch: `verify --bundle` was parsed as a
`Path`, which turns `https://` into `https:/`, so no published bundle could be verified by
URL (C7 used a local directory and never hit it). `--bundle` is now passed through as a
string; regression test `test_verify_keeps_an_https_bundle_url_intact`.

### I3 day 2 (2026-11-19): four commitments, all `complete`

First day with both rules (`trend_follow` BUY and SELL, θ=0.01) on both assets. Mainnet
cutoff `26447200` (hash `0x063e629f…`), entry `26447982`, horizon end `26455182`; the
mainnet head was `26447412` before the first send, 570 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/c4bfc0f1aa086e3cf35634c9a74982442a3dee7a/live/2026-11-19/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | **BUY** (+1.90%) | [`0x1595191d…`](https://sepolia.etherscan.io/tx/0x1595191da5b1bb2eb73644a874432bb7da6eaf3bde30d7b6c8a0111fd663ff7f) | `12166773` | 3 | 1,034,185 | `complete` |
| WETH SELL | HOLD (+1.90%) | [`0x9cad45a3…`](https://sepolia.etherscan.io/tx/0x9cad45a38cdaa1375f80305e82d8e99cfb0443c9b7c1364a1e4cf8ebf754eb9e) | `12166774` | 4 | 1,034,173 | `complete` |
| WBTC BUY | HOLD (+0.43%) | [`0x59645323…`](https://sepolia.etherscan.io/tx/0x59645323a4b21ad2d02740894ebb7d8ae4001fa4185bbbf4872ae38083f029d1) | `12166775` | 5 | 1,034,173 | `complete` |
| WBTC SELL | HOLD (+0.43%) | [`0x80989d81…`](https://sepolia.etherscan.io/tx/0x80989d81f3b8d61c7081d609c204380dcbcc4507a202131e919d020ac5013d15) | `12166776` | 6 | 1,034,173 | `complete` |

Commitments landed 2,557–2,593 s after the cutoff timestamp (L0 needs 768 s). All four
verified from the public bundles, L1 full re-fetch 2,896 / 2,896 with Alchemy (A) and dRPC
(B), `independent=true`; about 48 minutes per signal. WETH BUY is the first non-HOLD live
signal.

**Indexing changed.** `index --deploy-block 12153590` now fails on the public publicnode
Sepolia RPC with `pruned history unavailable` (sepolia.drpc.org and rpc.sepolia.org fail
too). Index only the blocks the day's commitments landed in, taken from
`commit_live.out.json`; the scan still reports `0 duplicates` for that range:

```bash
python -m verifier.cli index --rpc-settlement https://ethereum-sepolia-rpc.publicnode.com \
    --rpc-data-a "$ETH_RPC_URL" --data-chain-id 1 --settlement-chain-id 11155111 \
    --address 0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17 --deploy-block 12166773 \
    --to-block 12166776 --out events.jsonl
```

A full rescan from the deploy block (to show no other commitment shares a `signal_id`)
needs an archive Sepolia RPC; the on-chain `signal_id` uniqueness check already rejects a
duplicate commit, so this only affects the independent re-check.

### I3 day 3 (2026-11-20): four commitments, all `complete`

Mainnet cutoff `26453200`, entry `26454034`, horizon end `26461234`; the mainnet head was
`26453650` before the first send, 384 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/0f278c4c17daf8416112d432e84125f345d04fd2/live/2026-11-20/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | HOLD (−3.93%) | [`0x25c2c5f9…`](https://sepolia.etherscan.io/tx/0x25c2c5f91ad44b3ff0af4925ae453da1abc6980142f1bdcaca69b9544d8b88f9) | `12172784` | 7 | 1,034,185 | `complete` |
| WETH SELL | **SELL** (−3.93%) | [`0xd602e1ba…`](https://sepolia.etherscan.io/tx/0xd602e1ba15d4217956887745b26dea09b628e3a9d8a0a4974cf3f4ad7274d971) | `12172785` | 8 | 1,034,173 | `complete` |
| WBTC BUY | HOLD (−3.46%) | [`0xeb010e5c…`](https://sepolia.etherscan.io/tx/0xeb010e5c4d923ef7077fdc3e9046275ddaf583c1d0ed3b99c4fdfc05435e25bb) | `12172786` | 9 | 1,034,185 | `complete` |
| WBTC SELL | **SELL** (−3.46%) | [`0xed01a719…`](https://sepolia.etherscan.io/tx/0xed01a719af621b68ad65b427729f44f733fda48ffb0d9f3b06a8f88ded484dc2) | `12172787` | 10 | 1,034,185 | `complete` |

Commitments landed 5,437–5,473 s after the cutoff timestamp (L0 needs 768 s). Same
verification setup as day 2 (public bundles, index over blocks `12172784..12172787`,
full L1 re-fetch 2,896 / 2,896, Alchemy + dRPC, `independent=true`). First live SELL
signals. Cumulative live commitments: 10 (trial 1–10).

**Transient `MISSING_MANIFEST`.** Five verify runs (three on the first pass, two on the
retry) failed in under a second with `MISSING_MANIFEST`. The cause was not the bundle: every
manifest returned HTTP 200 to curl, and the failing request died with
`httpx.ReadError: [SSL] record layer failure` from this machine to
`raw.githubusercontent.com` (2 of 30 manifest loads failed in a loop test). Each failed
signal passed on a rerun 30 s later; the failed logs are kept as `*.try1.log` /
`*.retry1.log` in `runs/i3/2026-11-20/verify/`.

### I3 day 4 (2026-11-21): four commitments, all `complete`

Mainnet cutoff `26461000` (hash `0x2245ea9b…`), entry `26461799`, horizon end `26468999`; the
mainnet head was `26461319` before the first send, 480 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/3ae42100551ce0312a04e4a037ac8a4582ac87ab/live/2026-11-21/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | HOLD (−6.02%) | [`0x15be62ed…`](https://sepolia.etherscan.io/tx/0x15be62ed3e626eaab731f9addd7d0cbf6a5c55d2588c0b9d5b40cfece029d20c) | `12179813` | 11 | 1,034,173 | `complete` |
| WETH SELL | **SELL** (−6.02%) | [`0x14c9f071…`](https://sepolia.etherscan.io/tx/0x14c9f0710b15119a5b1cb27d252c8a4a42371f7f0e9bb4df3765db49b51f18a5) | `12179814` | 12 | 1,034,173 | `complete` |
| WBTC BUY | HOLD (−5.86%) | [`0x9d38170c…`](https://sepolia.etherscan.io/tx/0x9d38170cb935de57b4b0ca89d58ab9f59f3ba0c9538dcd8d09297e747c7ad82f) | `12179816` | 13 | 1,034,185 | `complete` |
| WBTC SELL | **SELL** (−5.86%) | [`0x5d8a8272…`](https://sepolia.etherscan.io/tx/0x5d8a827290e627d09a4a677f46b190add9002d021ba531d22ba5e3fe2e04778a) | `12179818` | 14 | 1,034,185 | `complete` |

Commitments landed 3,889–3,961 s after the cutoff timestamp (L0 needs 768 s). Same
verification setup as day 2 (public bundles, index over blocks `12179813..12179818`, 4
commitments, 0 duplicates; full L1 re-fetch 2,896 / 2,896, Alchemy + dRPC,
`independent=true`). Cumulative live commitments: 14 (trial 11–14 today).

**Run the verifier one signal at a time.** The first pass ran two signals in parallel; after
1 h 44 min both ended `FAILED (DATA_UNAVAILABLE)`, with 39 envelope checks hitting
`503 Service Unavailable` (mostly dRPC, a few Alchemy). L0 passed and no envelope mismatched;
the providers were refusing load. Run one at a time, each signal passed on its first try
(64, 45, 38 and 37 min). The failed logs are kept as
`*.parallel1.log` in `runs/i3/2026-11-21/verify/`.

### I3 day 5 (2026-11-22): four commitments, all `complete`

Mainnet cutoff `26467900` (hash `0xf4271034…`), entry `26468711`, horizon end `26475911`; the
mainnet head was `26468371` before the first send, 340 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/2e2cf0d464894097615e803bb2c6db5f99d78b39/live/2026-11-22/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | HOLD (−1.74%) | [`0x723c0967…`](https://sepolia.etherscan.io/tx/0x723c0967da3935a306df4029067c8e9d54dd4e269ae7ec3ec4cbc3293541055b) | `12186545` | 15 | 1,034,185 | `complete` |
| WETH SELL | **SELL** (−1.74%) | [`0x52249d15…`](https://sepolia.etherscan.io/tx/0x52249d15b62d6daa6379785a2f620cfcef817c482e0b21d80d9e1867284e2390) | `12186546` | 16 | 1,034,173 | `complete` |
| WBTC BUY | HOLD (−1.67%) | [`0x17b85eea…`](https://sepolia.etherscan.io/tx/0x17b85eea2e207d8f95c35afa157222ba30f5d512490b8009f5ab5387bae74007) | `12186547` | 17 | 1,034,173 | `complete` |
| WBTC SELL | **SELL** (−1.67%) | [`0xaca391e3…`](https://sepolia.etherscan.io/tx/0xaca391e3311c19562998679bbe6c7e8241490680b37ff887fa6b43087039ebad) | `12186548` | 18 | 1,034,185 | `complete` |

Commitments landed 5,689–5,725 s after the cutoff timestamp (L0 needs 768 s). Same
verification setup as day 2 (public bundles, index over blocks `12186545..12186548`, 4
commitments, 0 duplicates; full L1 re-fetch 2,896 / 2,896, Alchemy + dRPC,
`independent=true`), run one signal at a time (38, 37, 45 and 43 min); no `503`.
Cumulative live commitments: 18 (trial 15–18 today).

WBTC BUY failed three times in a row with `MISSING_MANIFEST` before passing on the fourth
run. Same cause as 11-20: loading the manifest died with `httpx.ReadError: [SSL] record
layer failure` to `raw.githubusercontent.com`, while the remote manifest matched the local
file byte for byte (SHA-256) and returned HTTP 200 to curl. In a loop test 3 of 15 manifest
loads failed. The failed logs are kept as `WBTC-0-trend_follow.try{1,2,3}.log` in
`runs/i3/2026-11-22/verify/`.

### I3 day 6 (2026-11-23): four commitments, all `complete`

Mainnet cutoff `26475300` (hash `0xe4773f9f…`), entry `26476043`, horizon end `26483243`; the
mainnet head was `26475524` before the first send, 519 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/32c755efc4c5302f08a558efdfa93c3723e9c874/live/2026-11-23/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | HOLD (+0.77%) | [`0x3f7be21d…`](https://sepolia.etherscan.io/tx/0x3f7be21db5b5f35dd2a23db96c6a3220979f7837232b999d49b3cc3cfc150a55) | `12193448` | 19 | 1,034,185 | `complete` |
| WETH SELL | HOLD (+0.77%) | [`0x1d0807c8…`](https://sepolia.etherscan.io/tx/0x1d0807c8e333a7ef0e60726b07bfce67f448b3a418632df8f7a25f191c61cd10) | `12193449` | 20 | 1,034,185 | `complete` |
| WBTC BUY | HOLD (+0.89%) | [`0x47e67a0c…`](https://sepolia.etherscan.io/tx/0x47e67a0cd7df586934a19613394e3de7e8fb5fde3cf402add5e5482c7b2b81e4) | `12193450` | 21 | 1,034,161 | `complete` |
| WBTC SELL | HOLD (+0.89%) | [`0x53e34dbf…`](https://sepolia.etherscan.io/tx/0x53e34dbfcb95885d8992798758047ad93f12242fbf0d41c8ddf9d14c33315ddc) | `12193451` | 22 | 1,034,185 | `complete` |

No rule fired: both 12h momenta stayed inside ±1%, the first day with no directional
signal. Commitments landed 2,713–2,749 s after the cutoff timestamp (L0 needs 768 s). Same
verification setup as day 2 (public bundles, index over blocks `12193448..12193451`, 4
commitments, 0 duplicates; full L1 re-fetch 2,896 / 2,896, Alchemy + dRPC,
`independent=true`), run one signal at a time (33, 34, 35 and 34 min); every signal passed
on its first run, with no `503` and no `MISSING_MANIFEST`. Cumulative live commitments: 22
(trial 19–22 today).

### I3 day 7 (2026-11-24): four commitments, all `complete` (bundles read from a pinned checkout)

Mainnet cutoff `26482400` (hash `0x32ff6dc3…`), entry `26483151`, horizon end `26490351`; the
mainnet head was `26482750` before the first send, 401 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/fc65393614dab96ae5d9b9d6a51b10cc2e2cc89e/live/2026-11-24/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | HOLD (−4.95%) | [`0xd02597c8…`](https://sepolia.etherscan.io/tx/0xd02597c886188606b46770fb5bac57509a6f02c24926dc0cba06305d00f95217) | `12200416` | 23 | 1,034,185 | `complete` |
| WETH SELL | **SELL** (−4.95%) | [`0xf8cc6b69…`](https://sepolia.etherscan.io/tx/0xf8cc6b693ba40ace878acb5f797904f3126bb0bcae8d8462ddc01bcecd9c2545) | `12200417` | 24 | 1,034,185 | `complete` |
| WBTC BUY | HOLD (−4.74%) | [`0xdcd67e21…`](https://sepolia.etherscan.io/tx/0xdcd67e21ad6d4322e4f8bfc0c2432174f23e83002f7f4f7d4f6ebb37903f346a) | `12200418` | 25 | 1,034,185 | `complete` |
| WBTC SELL | **SELL** (−4.74%) | [`0xfe3fe42a…`](https://sepolia.etherscan.io/tx/0xfe3fe42a907790b6dba042dc816251f2f31b8e24682e0db22af22ebb2e332816) | `12200419` | 26 | 1,034,185 | `complete` |

Both SELL rules fired again after the flat day 6. Commitments landed 4,225–4,261 s after the
cutoff timestamp (L0 needs 768 s). Index over blocks `12200416..12200419`: 4 commitments, 0
duplicates. Cumulative live commitments: 26 (trial 23–26 today), past the 24 the plan asks for.

**Verification did not run from the public URLs today.** The first three signals, verified
one at a time from the public bundles as on every earlier day, each failed L1 with
`MISSING_MANIFEST` after 52–59 min: raw.githubusercontent.com answered `HTTP 503` for 5
(WETH BUY), 66 (WETH SELL) and 52 (WBTC BUY) of the 2,896 envelope files. L0 passed each
time. The files were not missing: refetched by hand they returned `200`, byte-identical to
the local copies. The traffic went through the local proxy (Shadowrocket, TUN mode, a shared
US VPS exit); a 300-file probe through it got 300 × `200`, so the failure needed a sustained
~50-min fetch to show up. The WBTC SELL run from the public URL was cut off when the proxy
reloaded and left no report. The failed reports are kept as `verify/*.try1.log`.

All four were then verified from a clean `git worktree` of `msbd5017-data` checked out at
`fc653936…`, passing the bundle as a local path. That tree is the one GitHub serves: its git
tree hash for `live/2026-11-24/bundles` is `393b62ca…`, the same hash the GitHub contents API
returns for that path at that SHA, and it is identical file for file to
`runs/i3/2026-11-24/bundles`. Everything else was unchanged: L0 against Sepolia, full L1
re-fetch 2,896 / 2,896 from Alchemy + dRPC, `independent=true`. Each signal passed on its
first run from the checkout (19, 18, 18 and 18 min, against 33–35 min from the URL on day 6;
the difference is the GitHub download). What today's verdicts show is that the bundle at
the committed SHA is consistent with the chain; that a third party can download it from the
public URL was shown on days 1–6, not today.

### I3 day 8 (2026-11-25): four commitments, all `complete`

Mainnet cutoff `26489400` (hash `0x50631570…`), entry `26490177`, horizon end `26497377`; the
mainnet head was `26489665` before the first send, 512 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/bb4eecfe83b9755b29d3c74c4443c7314c670791/live/2026-11-25/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | HOLD (−1.99%) | [`0xf59cb781…`](https://sepolia.etherscan.io/tx/0xf59cb7819af8a3f66d7e8e8c6fb308975dafbbd7755eaf334ecb9e8c7af00316) | `12207086` | 27 | 1,034,185 | `complete` |
| WETH SELL | **SELL** (−1.99%) | [`0x43c40a77…`](https://sepolia.etherscan.io/tx/0x43c40a775d099b83e1805dbc90510a37bb87142f3de1eb49c71730ed74f8ac8e) | `12207087` | 28 | 1,034,185 | `complete` |
| WBTC BUY | HOLD (−1.92%) | [`0xc08d3d99…`](https://sepolia.etherscan.io/tx/0xc08d3d991f1718eb83cfd55348173925a38ddd0d31bd179166a9f111e23e8f78) | `12207088` | 29 | 1,034,173 | `complete` |
| WBTC SELL | **SELL** (−1.92%) | [`0x17b7d9d9…`](https://sepolia.etherscan.io/tx/0x17b7d9d97734d773154ea96c8ba6e4fe06906220c1bc3c75e63a8d9db889633c) | `12207089` | 30 | 1,034,185 | `complete` |

Both SELL rules fired for the second day running. Commitments landed 3,217–3,253 s after
the cutoff timestamp (L0 needs 768 s). Index over blocks `12207086..12207089`: 4
commitments, 0 duplicates. Cumulative live commitments: 30 (trial 27–30 today).

**Verified from the public URLs again**, one signal at a time, L1 full re-fetch 2,896 /
2,896 from Alchemy + dRPC, `independent=true`. WETH BUY and WETH SELL passed on their first
run (37 and 38 min). The first WBTC BUY and WBTC SELL runs each failed within a second
with `MISSING_MANIFEST`: the `manifest.json` download from raw.githubusercontent.com failed,
so L0 was not reached. Both manifests then returned `200` by hand, SHA-256 equal to the
local files; rerun from the same URLs, both passed (40 and 40 min). The failed reports are
kept as `verify/WBTC-*.try1.log`. Unlike 11-24, every verdict today read its bundle from
the public URL.

### I3 day 9 (2026-11-26): four commitments, all `complete` (last day)

Mainnet cutoff `26497300` (hash `0x3faf4486…`), entry `26498053`, horizon end `26505253`; the
mainnet head was `26497560` before the first send, 493 blocks before entry. Bundles at
`https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/6463cd40fb0a4260e671d3f0bc0a1d8d50dd5144/live/2026-11-26/bundles/`.

| asset / rule | decision (12h momentum) | `commitSignal` tx | block | trial | gas used | verdict |
|---|---|---|---|---|---|---|
| WETH BUY | **BUY** (+2.32%) | [`0xea3f64f5…`](https://sepolia.etherscan.io/tx/0xea3f64f581ca42c4851f5651f5aa21fc395ab6de63abdbf9fece83304e58fd1e) | `12214739` | 31 | 1,034,161 | `complete` |
| WETH SELL | HOLD (+2.32%) | [`0x3e2d13f3…`](https://sepolia.etherscan.io/tx/0x3e2d13f3fc5d4ff2154fba0273fd69356916f5c2ce25c9d2c2b280fbd6c93843) | `12214740` | 32 | 1,034,173 | `complete` |
| WBTC BUY | **BUY** (+3.01%) | [`0x5ce242fb…`](https://sepolia.etherscan.io/tx/0x5ce242fbe2d16b6d7a219cf74a1fd61cad274d59bd0c29b3cfcea4c7e33591cc) | `12214764` | 33 | 1,034,161 | `complete` |
| WBTC SELL | HOLD (+3.01%) | [`0x68773d32…`](https://sepolia.etherscan.io/tx/0x68773d32089d5ce2124acdefb112295c21813c69336d2cf8adcf52b33f856b2f) | `12214765` | 34 | 1,034,161 | `complete` |

Both BUY rules fired for the first time since 11-18 (one BUY in the first 30). Commitments
landed 3,157–3,481 s after the cutoff timestamp (L0 needs 768 s). Index over blocks
`12214739..12214765`: 4 commitments, 0 duplicates. Cumulative live commitments: 34.

**The live run ends here** (decided 2026-11-26): 34 commitments over nine days, past the
≥ 24 the plan asks for; the planned 11-27 and 11-28 batches (8 more signals from the same
two rules on the same two assets) were dropped. The last horizon ends at mainnet block
`26505253` (about 2026-11-27 08:20 UTC finalized); `scripts.live_summary --fetch-prices`
after that gives the final table. Run on 2026-11-27, it matured all 34: both 11-26 BUYs hit
(WETH +2.81%, WBTC +1.98%), for a final 6 of 13 directional hits.

**The first send crashed after two commitments.** `cast send` returned the receipt for the
WETH SELL transaction (block `12214740`), but the submitter's follow-up
`eth_getBlockByNumber` on publicnode returned `null` for that block, and the
`DataUnavailable` escaped before the record was written. WETH BUY (trial 31) had already
been persisted; WETH SELL (trial 32) was on chain (`isSignalIdUsed` = true) without a local
record. It was rebuilt from the chain: receipt `status=1`, one `SignalCommitted` log whose
signal id and agent match, and the transaction input equal byte for byte to the calldata
`commit_live` builds for that signal. Its `mainnet_head_before_send` was never captured;
the recovered record uses `26497563`, the last mainnet block at or before the Sepolia
block's timestamp, which is an upper bound (so the 490-block lead is a lower bound). The
pre-crash `signals.json` is kept as `signals.partial-crash.json`. `CastSubmitter` now retries
the header read (10 × 3 s) instead of failing on the first `null`. The second `--send`
skipped the two WETH signals (already committed) and sent the two WBTC ones;
`commit_live.out.json` merges both sends, and the second send's own output is
`commit_live.out.send2.json`.

**Verification**, from the public URLs, one signal at a time, L1 full re-fetch 2,896 / 2,896
from Alchemy + dRPC, `independent=true`. WETH BUY, WETH SELL and WBTC SELL passed on their
first run (40, 42 and 40 min). WBTC BUY failed three times without any mismatch:
`DATA_UNAVAILABLE` after the full re-fetch because dRPC answered `408` for one `eth_call`
(45 min); then `MISSING_MANIFEST` with 1,546 envelope files undelivered by
raw.githubusercontent.com and 38 Alchemy `503`s (90 min); then `MISSING_MANIFEST` again with
2,516 files undelivered and `Connection refused` from the data provider (3 h 8 min), which
points at the local network path rather than either host. Files named in the failure
reports downloaded afterwards with SHA-256 equal to the local copies. After checking that
Alchemy, dRPC, publicnode and GitHub raw all answered, the fourth run from the same public
URL passed (38 min).
The failed reports are kept as `verify/WBTC-0-trend_follow.try{1,2,3}.log`.

The 11-18 commands, for reference:

```bash
B=https://raw.githubusercontent.com/arianaxinjie/msbd5017-data/15a5d9ed125bfe6dbac22d93acb02503fe51c020/live/2026-11-18/bundles
python -m verifier.cli index --rpc-settlement https://ethereum-sepolia-rpc.publicnode.com \
    --rpc-data-a "$ETH_RPC_URL" --data-chain-id 1 --settlement-chain-id 11155111 \
    --address 0x8Ce44ED6E77a3Ff1ECecb07426e61b86A2AE6F17 --deploy-block 12153590 \
    --to-block 12161098 --out events.jsonl
python -m verifier.cli verify --bundle "$B/WETH-0-trend_follow/manifest.json" \
    --events <WETH event line> --rpc-settlement https://ethereum-sepolia-rpc.publicnode.com \
    --rpc-data-a "$ETH_RPC_URL" --rpc-data-b https://eth.drpc.org \
    --data-chain-id 1 --settlement-chain-id 11155111 --max-envelopes 0
```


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
