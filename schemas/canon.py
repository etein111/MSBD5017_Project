"""RFC 8785 (JCS) canonicalisation + hash primitives.

Frozen at Gate 0 (2026-11-10). Any change here is a schema-version bump.

Rules enforced in this module:

1. **Floats are forbidden in any hashed payload.** IEEE-754 binary64 values do
   not round-trip through decimal text identically across languages, and JCS
   would otherwise silently hash the shortest round-trip representation. Every
   quantity that enters a hash must therefore be an ``int`` (scaled to a fixed
   unit, e.g. micro-USD or wei) or a ``str``. ``FloatInPayload`` is raised at
   hashing time, not at validation time, so the schema layer stays usable.
2. NaN / +Inf / -Inf are therefore rejected too (they are floats).
3. Hashes are SHA-256 over JCS bytes, rendered as ``0x`` + lowercase hex.
4. Distinct prefixes prevent cross-domain collisions: a dataset root can never
   equal a code hash by accident. ``_domain("...")`` is prepended to every
   domain-separated digest.

The Ethereum-side digest (``signal_id``) uses keccak-256, not SHA-256, because
it is computed on-chain by `SignalLedger.sol`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from typing import Any

import rfc8785
from Crypto.Hash import keccak

HASH_ALGO = "sha256"
CANONICALIZATION = "RFC8785-JCS"


class FloatInPayload(TypeError):
    """Raised when a float appears in a payload that is about to be hashed."""


class NonCanonicalType(TypeError):
    """Raised for types JCS cannot represent (sets, bytes, datetimes, ...)."""


def _walk(node: Any, path: str = "$") -> None:
    """Reject floats and non-JSON types before JCS sees them."""
    if isinstance(node, bool):  # bool before int: bool is an int subclass
        return
    if isinstance(node, float):
        raise FloatInPayload(
            f"float at {path}: quantise to int or use a decimal string "
            f"(value={node!r}). Floats must never enter a hashed payload."
        )
    if isinstance(node, int) or isinstance(node, str) or node is None:
        return
    if isinstance(node, Mapping):
        for key, value in node.items():
            if not isinstance(key, str):
                raise NonCanonicalType(f"non-string key at {path}: {key!r}")
            _walk(value, f"{path}.{key}")
        return
    if isinstance(node, (list, tuple)):
        for index, value in enumerate(node):
            _walk(value, f"{path}[{index}]")
        return
    raise NonCanonicalType(f"type {type(node).__name__} at {path} is not JSON")


def canonicalize(payload: Any) -> bytes:
    """RFC 8785 canonical bytes of ``payload``. Raises on floats."""
    _walk(payload)
    return rfc8785.dumps(payload)


def strip0x(digest: str) -> str:
    return digest[2:] if digest.startswith(("0x", "0X")) else digest


def sha256_hex(data: bytes) -> str:
    return "0x" + hashlib.sha256(data).hexdigest()


def sha256_payload(payload: Any) -> str:
    """SHA-256 over the JCS bytes of a JSON payload."""
    return sha256_hex(canonicalize(payload))


def _keccak_bytes(data: bytes) -> bytes:
    return keccak.new(digest_bits=256, data=data).digest()


def keccak256_hex(data: bytes) -> str:
    return "0x" + _keccak_bytes(data).hex()


def _domain(tag: str, payload: bytes) -> bytes:
    return tag.encode("utf-8") + b"\x00" + payload


def file_digest(data: bytes) -> str:
    """Digest written into a manifest ``files[]`` entry."""
    return sha256_hex(data)


def dataset_root(files: Iterable[Mapping[str, str]]) -> str:
    """dataset_root = sha256( join("\\n", f"{path}:{sha}") for sorted(files) + "\\n" )

    ``files`` entries are ``{"path": ..., "sha256": "0x..."}``. The digest is
    normalised (0x stripped, lowercased) so that a producer that writes the
    prefix and a verifier that omits it agree. Sorting is by ``path`` using
    ordinal UTF-8 comparison (Python's default ``str`` order).
    """
    rows = sorted(
        (str(f["path"]), strip0x(str(f["sha256"])).lower()) for f in files
    )
    paths = {p for p, _ in rows}
    if len(paths) != len(rows):
        raise ValueError("duplicate path in files[]")
    body = "\n".join(f"{path}:{digest}" for path, digest in rows) + "\n"
    return sha256_hex(_domain("dataset-root/1.0", body.encode("utf-8")))


DIRECTION_CODES = {"HOLD": 0, "BUY": 1, "SELL": 2}


def signal_id(
    *,
    plan_hash: str,
    dataset_root_hash: str,
    asset: str,
    direction: str,
    entry_block: int,
) -> str:
    """keccak256 over ABI-encode(planHash, datasetRoot, keccak(asset), direction, entryBlock).

    **Gate 0 deviation from plan.md §C.4, deliberate.** The plan wrote
    ``abi.encode(plan_hash, dataset_root, asset, ...)`` with ``asset`` as a
    dynamic ``string``. A dynamic type in the middle of an ``abi.encode`` tuple
    is easy to encode differently off-chain (padding, offset words) and is the
    classic failure mode when Solidity and Python must agree byte-for-byte.
    We remove the ambiguity by hashing the asset to ``bytes32`` first, which
    makes *every* field statically sized — so ``abi.encode`` and
    ``abi.encodePacked`` produce identical bytes and there is nothing left to
    get wrong:

        bytes32 planHash | bytes32 datasetRoot | bytes32 keccak256(asset)
                        | uint8 direction | uint256 entryBlock

    This must be mirrored exactly in ``SignalLedger.sol`` (Track C, C1).
    """
    if direction not in DIRECTION_CODES:
        raise ValueError(f"unknown direction {direction!r}")
    if entry_block < 0:
        raise ValueError("entry_block must be >= 0")
    payload = b"".join(
        (
            bytes.fromhex(strip0x(plan_hash)),
            bytes.fromhex(strip0x(dataset_root_hash)),
            _keccak_bytes(asset.encode("utf-8")),
            bytes([DIRECTION_CODES[direction]]),
            entry_block.to_bytes(32, "big"),
        )
    )
    return keccak256_hex(payload)


def code_hash(version: str, sources: Iterable[tuple[str, bytes]]) -> str:
    """``processing_code_hash`` / executor ``codeHash``.

    Domain-separated over the executor version string plus every source file,
    so that a one-character logic change moves the digest and a comment-only
    change in another module does not. ``sources`` is ``(relative_path, bytes)``.
    """
    rows = sorted((p, sha256_hex(b)) for p, b in sources)
    body = "\n".join(f"{p}:{h}" for p, h in rows) + "\n"
    return sha256_hex(_domain(f"code/{version}", body.encode("utf-8")))
