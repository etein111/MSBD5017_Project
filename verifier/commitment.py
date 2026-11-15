"""The on-chain half of the protocol: event ABI, calldata, signal hash.

Three byte-level contracts live here, and each of them is a place where an
off-by-one word would silently break agreement between Python and Solidity:

**``signal_id``.** Frozen at Gate 0 with a deviation from plan.md §C.4 (recorded
as F1 in ``docs/impl_log.md``): the asset is hashed to ``bytes32`` first, so the
tuple is fully static. ``schemas.canon.signal_id`` is the reference
implementation; this module only *re-exposes* the same layout for the contract
tests, never re-implements it.

**``signal_hash``.** plan.md §C.5 commits ``signalHash`` but never defines it.
The definition used here hashes the record's *decision-bearing identity* only:

    schema_version, signal_id, dataset_id, asset, direction, horizon_blocks,
    dataset_root, plan_hash, cutoff_block, entry_block, executor_version

``confidence``, ``evidence[].value`` and ``signal_timestamp`` are excluded, for
the same reason they are excluded from every other digest in this project: the
first two are floats (report-facing), the third is an observation about when the
operator looked. Including any of them would make ``signal_hash`` depend on
something that legitimately differs between two honest verifiers.

**``SignalCommitted``.** The event signature is spelled out once, and topic0 is
derived from it with keccak-256, so the indexer and the contract cannot drift.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from eth_abi import decode as abi_decode
from eth_abi import encode as abi_encode
from eth_utils import keccak

from schemas.canon import DIRECTION_CODES, keccak256_hex, sha256_payload, strip0x
from schemas.canon import signal_id as derive_signal_id
from schemas.signal import SignalRecord

__all__ = [
    "COMMIT_SIGNAL_SIGNATURE",
    "COMMIT_SIGNAL_TYPES",
    "SIGNAL_COMMITTED_SIGNATURE",
    "SIGNAL_COMMITTED_TOPIC0",
    "commit_signal_calldata",
    "decode_commit_signal_log",
    "derive_signal_id",
    "encode_signal_id_args",
    "signal_hash",
    "signal_hash_payload",
]

#: plan.md §C.5, verbatim argument order. ``signalId`` is passed in (frozen ABI)
#: *and* re-derived by the contract, which rejects a mismatch — the caller cannot
#: choose a different primary key than the one its own fields imply.
COMMIT_SIGNAL_SIGNATURE: Final[str] = (
    "commitSignal(bytes32,bytes32,bytes32,bytes32,bytes32,uint64,uint64,bytes32,uint64,uint64,string)"
)
COMMIT_SIGNAL_TYPES: Final[list[str]] = [
    "bytes32",
    "bytes32",
    "bytes32",
    "bytes32",
    "bytes32",
    "uint64",
    "uint64",
    "bytes32",
    "uint64",
    "uint64",
    "string",
]

SIGNAL_COMMITTED_SIGNATURE: Final[str] = (
    "SignalCommitted(bytes32,address,bytes32,bytes32,bytes32,bytes32,uint64,uint64,"
    "bytes32,uint64,uint64,uint32,string)"
)

SIGNAL_COMMITTED_TOPIC0: Final[str] = keccak256_hex(SIGNAL_COMMITTED_SIGNATURE.encode("ascii"))

#: Types of the *non-indexed* part of ``SignalCommitted``, in declaration order.
_SIGNAL_COMMITTED_DATA_TYPES: Final[list[str]] = [
    "bytes32",  # datasetRoot
    "bytes32",  # planHash
    "bytes32",  # signalHash
    "bytes32",  # codeHash
    "uint64",  # dataChainId
    "uint64",  # dataCutoffBlock
    "bytes32",  # dataCutoffBlockHash
    "uint64",  # entryBlock
    "uint64",  # horizonEndBlock
    "uint32",  # trialIndex
    "string",  # manifestURI
]


# --------------------------------------------------------------------- hashing


def signal_hash_payload(record: SignalRecord) -> dict[str, Any]:
    """The exact payload ``signal_hash`` is taken over. Floats can never enter it."""
    return {
        "schema_version": record.schema_version,
        "signal_id": record.signal_id,
        "dataset_id": record.dataset_id,
        "asset": record.asset,
        "direction": record.direction.value,
        "horizon_blocks": record.horizon_blocks,
        "dataset_root": record.dataset_root,
        "plan_hash": record.plan_hash,
        "cutoff_block": record.cutoff_block,
        "entry_block": record.entry_block,
        "executor_version": record.executor_version,
    }


def signal_hash(record: SignalRecord) -> str:
    """SHA-256 over JCS of :func:`signal_hash_payload`."""
    return sha256_payload(signal_hash_payload(record))


# -------------------------------------------------------------------- calldata


def commit_signal_calldata(
    *,
    signal_id: str,
    dataset_root: str,
    plan_hash: str,
    signal_hash_value: str,
    code_hash: str,
    data_chain_id: int,
    data_cutoff_block: int,
    data_cutoff_block_hash: str,
    entry_block: int,
    horizon_end_block: int,
    manifest_uri: str,
) -> bytes:
    """ABI-encoded ``commitSignal(...)`` call, selector included.

    Used by ``verifier.ledger.Submitter`` (the Sepolia writer) and by the
    contract tests, so the same bytes that the tests exercise are the bytes the
    operator sends.
    """
    selector = keccak(text=COMMIT_SIGNAL_SIGNATURE)[:4]
    body = abi_encode(
        COMMIT_SIGNAL_TYPES,
        [
            _b32(signal_id),
            _b32(dataset_root),
            _b32(plan_hash),
            _b32(signal_hash_value),
            _b32(code_hash),
            data_chain_id,
            data_cutoff_block,
            _b32(data_cutoff_block_hash),
            entry_block,
            horizon_end_block,
            manifest_uri,
        ],
    )
    return selector + body


def encode_signal_id_args(
    *,
    plan_hash: str,
    dataset_root: str,
    asset: str,
    direction: str,
    entry_block: int,
) -> bytes:
    """The 129-byte packed preimage of ``signal_id``.

    Deliberately built by the *same* expression the reference implementation
    uses (``schemas.canon.signal_id`` builds it inline), so a contract test can
    compare ``keccak256`` of this against ``SignalLedger.deriveSignalId``.

    Note for Solidity: this is ``abi.encodePacked``, not ``abi.encode``. The
    ``uint8`` direction contributes exactly one byte; ``abi.encode`` would pad it
    to 32 and produce a different digest. This is the one line in the whole
    system where "packed" versus "non-packed" decides whether the on-chain key
    equals the off-chain key.
    """
    return b"".join(
        (
            bytes.fromhex(strip0x(plan_hash)),
            bytes.fromhex(strip0x(dataset_root)),
            keccak(text=asset),
            bytes([DIRECTION_CODES[direction]]),
            entry_block.to_bytes(32, "big"),
        )
    )

# ----------------------------------------------------------------- log decode


def decode_commit_signal_log(log: Mapping[str, Any]) -> dict[str, Any]:
    """Decode one ``SignalCommitted`` log into plain values.

    Accepts the dict shape returned by ``eth_getLogs`` (``topics``/``data``).
    Returns the event fields only; the caller adds the block context, because
    only the caller knows which chain and height it scanned.
    """
    topics = list(log.get("topics") or [])
    if not topics:
        raise ValueError("log has no topics")
    if _hexstr(topics[0]).lower() != SIGNAL_COMMITTED_TOPIC0:
        raise ValueError(
            f"not a SignalCommitted log: topic0 {topics[0]!r} != {SIGNAL_COMMITTED_TOPIC0}"
        )
    if len(topics) != 3:
        raise ValueError(f"SignalCommitted has 2 indexed args, got {len(topics) - 1} topics")

    signal_id = topics[1]
    agent_word = topics[2]
    if not isinstance(agent_word, str) or len(agent_word) != 66:
        raise ValueError(f"agent topic is not a 32-byte word: {agent_word!r}")
    agent = "0x" + agent_word[-40:].lower()

    data = log.get("data")
    if not isinstance(data, str):
        raise ValueError("log has no data")
    values = abi_decode(_SIGNAL_COMMITTED_DATA_TYPES, bytes.fromhex(_strip(data)))

    return {
        "signal_id": _hexstr(signal_id).lower(),
        "agent": agent,
        "dataset_root": _hexstr(values[0]).lower(),
        "plan_hash": _hexstr(values[1]).lower(),
        "signal_hash": _hexstr(values[2]).lower(),
        "code_hash": _hexstr(values[3]).lower(),
        "data_chain_id": int(values[4]),
        "data_cutoff_block": int(values[5]),
        "data_cutoff_block_hash": _hexstr(values[6]).lower(),
        "entry_block": int(values[7]),
        "horizon_end_block": int(values[8]),
        "trial_index": int(values[9]),
        "manifest_uri": str(values[10]),
        "tx_hash": str(log.get("transactionHash", "")),
        "log_index": _int(log.get("logIndex", 0)),
    }


# --------------------------------------------------------------------- helpers


def _b32(value: str) -> bytes:
    raw = _strip(value)
    if len(raw) != 64:
        raise ValueError(f"expected a 32-byte hex string, got {value!r}")
    return bytes.fromhex(raw)


def _strip(value: str) -> str:
    text = str(value)
    return text[2:] if text.startswith(("0x", "0X")) else text


def _hexstr(value: Any) -> str:
    if isinstance(value, bytes):
        return "0x" + value.hex()
    return str(value)


def _int(value: Any) -> int:
    """Accept an int or a ``0x``-prefixed JSON-RPC quantity."""
    if value is None:
        return 0
    if isinstance(value, bool):
        raise ValueError("bool is not a quantity")
    if isinstance(value, int):
        return value
    text = str(value)
    return int(text, 16) if text.startswith(("0x", "0X")) else int(text)
