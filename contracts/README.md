# `contracts/` — SignalLedger (Track C · C1/C2/C3)

The on-chain half of the protocol: it timestamps the four hashes and the block
references of one signal. What it proves and does not prove is written down in
[`../docs/trust_model.md`](../docs/trust_model.md); this file is the operator's
manual.

## What is here

| Path | What it is |
|---|---|
| `src/SignalLedger.sol` | The contract (commit / settle / trial counter). |
| `test/SignalLedger.t.sol` | Unit, fuzz and invariant tests (C1, C2). |
| `test/vectors/SignalIdVectors.sol` | **Generated** `signal_id` vectors — see below. |
| `test/vectors/signal_id.json` | The same vectors for the Python side. |
| `script/Deploy.s.sol` | Deployment script (C3). |
| `foundry.toml` | Solidity 0.8.26, `via_ir = true` (required: 11-argument `commitSignal`). |

## Run the tests

Foundry is not vendored; install it once, then install the test library:

```bash
curl -L https://foundry.paradigm.xyz | bash && foundryup   # macOS / Linux / WSL
forge --version                                            # expect forge 1.x, solc 0.8.26
cd contracts
forge install foundry-rs/forge-std --no-commit
forge test -vv
```

`forge test` runs 20 unit tests, one fuzz test and two invariant tests. The
invariants are the two things that must never break:

* `invariant_trialCounterMatchesAcceptedWrites` — the on-chain trial counter
  equals the number of accepted commits/trials, so the `N` used for trial-count
  deflation cannot silently under-count;
* `invariant_signalIdsAreUniqueAndCommitted` — a used `signalId` is never
  overwritten.

## Why `via_ir = true`

`commitSignal` takes eleven arguments and returns one value. The legacy code
generator runs out of stack slots on it (`Stack too deep`), so the IR pipeline is
required. Do not "fix" it by widening the ABI or by splitting the function: the
ABI is frozen by plan.md §C.5 and both Track A's calldata builder and the
verifier's event decoder are pinned to it.

## `signal_id`: the one value that must match Python byte for byte

```
signal_id = keccak256(abi.encodePacked(planHash, datasetRoot,
                                       keccak256(bytes(asset)),
                                       uint8 direction, uint256 entryBlock))
```

`abi.encodePacked`, **not** `abi.encode`: the direction contributes exactly one
byte, so the preimage is 32 + 32 + 32 + 1 + 32 = 129 bytes. `abi.encode` pads the
direction to a whole word and yields a different digest. That is the F1 interface
item recorded in `../docs/impl_log.md` §6, and the reference implementation is
`schemas.canon.signal_id`.

The vectors in `test/vectors/` are generated **from Python**:

```bash
python scripts/tooling/gen_signal_id_vectors.py
```

`tests/test_contract_vectors.py` fails if the checked-in vectors no longer match
`schemas.canon`, so the file cannot go stale. `test_derive_signal_id_matches_python_vectors`
fails if the contract disagrees with the file. Between the two tests, a change on
either side breaks a test instead of silently corrupting every signal id.

## Deploy to Sepolia (C3)

Two instances are expected — see the comment in `script/Deploy.s.sol`.

```bash
export SEPOLIA_RPC_URL="https://eth-sepolia.g.alchemy.com/v2/..."
export PRIVATE_KEY="0x..."        # funded from a faucet; never commit this
export ETHERSCAN_API_KEY="..."

cd contracts
LIVE_MODE=false forge script script/Deploy.s.sol \
    --rpc-url "$SEPOLIA_RPC_URL" --broadcast --verify -vv
LIVE_MODE=true  forge script script/Deploy.s.sol \
    --rpc-url "$SEPOLIA_RPC_URL" --broadcast --verify -vv
```

Record both addresses, the deploy block and the transaction hash in
[`../docs/sepolia_deployment.md`](../docs/sepolia_deployment.md) — the verifier
needs `(address, deploy_block)` to index the ledger, and an unrecorded deploy
block means a third party cannot find the events.

## Design notes worth knowing before changing anything

* **Atomic commit, not a three-transaction state machine** (ADR-1): all artifacts
  are produced by one operator off-chain, so splitting them across transactions
  adds gas and failure modes without adding verifiable ordering.
* **`signalId` is not re-derived on-chain.** The frozen ABI carries no `asset` or
  `direction`, and both feed the packed preimage. The verifier re-derives the id
  from the commitment's own fields and rejects a mismatch (L3). `deriveSignalId`
  is the on-chain reference the verifier's tests compare against.
* **`settle` is restricted to the committing agent.** Settlement is irreversible
  and the outcome hash is self-reported; allowing anyone to write it would be a
  griefing vector, and the verifier does not need it (outcomes are recomputed from
  public price history).
* **Every commit increments the trial counter.** That is the audit trail for
  deflation; `commitTrial` exists so trials that produced no signal are
  representable on-chain too.
