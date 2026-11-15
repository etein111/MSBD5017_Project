"""Chain access, with two interchangeable backends.

The verifier never trusts the operator's node. It reads the chain through this
narrow interface and can be pointed at **two different providers** — that is what
turns "the digest matches" into "two independent nodes agree with the committed
digest" (plan.md §C.6, L1).

Two implementations ship here:

``JsonRpcChain``
    A plain JSON-RPC client (``eth_getBlockByNumber``, ``eth_call``,
    ``eth_getLogs``). It deliberately does not use ``web3.py``: the verifier only
    needs three methods, and a small client is easier to audit than a framework
    whose version could change what it sends.

``RecordedChain``
    A file-backed replay of one capture: block headers, RPC answers and logs.
    This is what makes the reproduction harness runnable with **no network**
    (C7) and what the fault-injection fixtures mutate (C6). It is *not* a trust
    anchor: a recording proves only what the person who made it saw, and every
    report names the backend that produced it.

There are two chains in a verification, and conflating them is a real mistake:

* the **data chain** (Ethereum mainnet, id 1) — where the cutoff block lives;
* the **settlement chain** (Sepolia in this project) — where the commitment lives.

``ChainRecording`` holds one capture per chain id, so a single file can carry
both and ``verify`` still knows which node to ask for which height.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final, Protocol, runtime_checkable

import httpx

from schemas.canon import sha256_payload

from .types import BlockHeader

__all__ = [
    "ChainError",
    "ChainReader",
    "ChainRecording",
    "DataUnavailable",
    "JsonRpcChain",
    "ProviderError",
    "RecordedChain",
    "call_key",
    "rpc_params",
]

#: JSON-RPC error messages that mean "this node cannot answer for that height"
#: rather than "your request was malformed". Free-tier archive nodes return these
#: instead of an HTTP error, so they have to be classified by text.
_UNAVAILABLE_MARKERS: Final[tuple[str, ...]] = (
    "missing trie node",
    "header not found",
    "unknown block",
    "beyond current head",
    "not found",
    "pruned",
    "limit exceeded",
    "query returned more than",
)


class ChainError(Exception):
    """The chain could not be read. Never a verdict about a signal."""


class DataUnavailable(ChainError):
    """This provider cannot serve the requested height. Mapped to DATA_UNAVAILABLE."""


class ProviderError(ChainError):
    """The provider answered, but with an error we cannot attribute."""


@runtime_checkable
class ChainReader(Protocol):
    """Everything the verifier needs from a chain, and nothing else."""

    chain_id: int
    name: str

    def header(self, number: int) -> BlockHeader:
        """The canonical header at ``number``. Raises ``DataUnavailable``."""
        ...

    def call_at(self, method: str, params: Mapping[str, Any], block_number: int) -> Any:
        """Re-execute one pinned-height query and return the raw result."""
        ...

    def logs(
        self,
        *,
        address: str,
        from_block: int,
        to_block: int,
        topics: Sequence[str | None] = (),
    ) -> list[dict[str, Any]]:
        """Logs in ``[from_block, to_block]``, as JSON-RPC returned them."""
        ...


# ------------------------------------------------------------------ json-rpc


class JsonRpcChain:
    """A minimal, auditable JSON-RPC client for one pinned-height read at a time."""

    def __init__(
        self,
        url: str,
        *,
        chain_id: int,
        name: str = "rpc",
        page_size: int = 2_000,
        timeout: float = 30.0,
        retries: int = 3,
        client: httpx.Client | None = None,
    ) -> None:
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"not an HTTP endpoint: {url!r}")
        if page_size <= 0:
            raise ValueError("page_size must be positive")
        self.url = url
        self.chain_id = chain_id
        self.name = name
        self.page_size = page_size
        self.timeout = timeout
        self.retries = retries
        self._client = client or httpx.Client(timeout=timeout)
        self._calls = 0

    # ------------------------------------------------------------------ rpc

    def _rpc(self, method: str, params: list[Any]) -> Any:
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        last: Exception | None = None
        for attempt in range(self.retries):
            try:
                response = self._client.post(self.url, json=payload)
                self._calls += 1
                if response.status_code in (429, 502, 503, 504):
                    last = DataUnavailable(f"{self.name}: HTTP {response.status_code} for {method}")
                    time.sleep(0.5 * (attempt + 1))
                    continue
                response.raise_for_status()
                body = response.json()
            except (httpx.HTTPError, json.JSONDecodeError) as exc:
                last = DataUnavailable(f"{self.name}: transport failure on {method}: {exc}")
                time.sleep(0.5 * (attempt + 1))
                continue

            if "error" in body:
                message = str(body["error"].get("message", body["error"]))
                lowered = message.lower()
                if any(marker in lowered for marker in _UNAVAILABLE_MARKERS):
                    raise DataUnavailable(f"{self.name}: {method}: {message}")
                raise ProviderError(f"{self.name}: {method}: {message}")
            return body.get("result")
        raise last or DataUnavailable(f"{self.name}: {method}: retries exhausted")

    # --------------------------------------------------------------- reader

    def header(self, number: int) -> BlockHeader:
        """Canonical header at ``number``, or ``DataUnavailable``.

        ``eth_getBlockByNumber`` on a pruned height returns ``null`` rather than an
        error, and ``null`` must not be read as "this block has no hash": that
        difference is what separates a missing provider from a tampered manifest.
        """
        result = self._rpc("eth_getBlockByNumber", [hex(number), False])
        if not isinstance(result, dict):
            raise DataUnavailable(f"{self.name}: no header at block {number}")
        block_hash = result.get("hash")
        timestamp = result.get("timestamp")
        if not isinstance(block_hash, str) or not isinstance(timestamp, str):
            raise DataUnavailable(f"{self.name}: malformed header at block {number}")
        return BlockHeader(
            chain_id=self.chain_id,
            number=number,
            hash=block_hash.lower(),
            timestamp=int(timestamp, 16),
        )

    def call_at(self, method: str, params: Mapping[str, Any], block_number: int) -> Any:
        return self._rpc(method, rpc_params(method, params, block_number))

    def logs(
        self,
        *,
        address: str,
        from_block: int,
        to_block: int,
        topics: Sequence[str | None] = (),
    ) -> list[dict[str, Any]]:
        """Page through ``eth_getLogs``; the page size is a provider limit, not ours."""
        if from_block > to_block:
            raise ValueError(f"from_block {from_block} > to_block {to_block}")
        out: list[dict[str, Any]] = []
        cursor = from_block
        while cursor <= to_block:
            end = min(cursor + self.page_size - 1, to_block)
            flt: dict[str, Any] = {
                "address": address,
                "fromBlock": hex(cursor),
                "toBlock": hex(end),
            }
            if topics:
                flt["topics"] = list(topics)
            page = self._rpc("eth_getLogs", [flt])
            if not isinstance(page, list):
                raise ProviderError(f"{self.name}: eth_getLogs returned {type(page).__name__}")
            out.extend(page)
            cursor = end + 1
        return out

    @property
    def call_count(self) -> int:
        return self._calls


def rpc_params(method: str, params: Mapping[str, Any], block_number: int) -> list[Any]:
    """Translate the repo's envelope ``params`` dict into JSON-RPC positional params.

    The envelope stores params as a *dict* with a ``tag`` key (Track A's frozen
    shape: ``{"to": ..., "data": ..., "tag": "0x..."}``). JSON-RPC wants positional
    parameters with the height last, so the translation lives here — in one place,
    with unsupported shapes raising instead of guessing.
    """
    if block_number < 0:
        raise ValueError("block_number must be >= 0")
    tag = hex(block_number)
    fields = dict(params)

    if method == "eth_getBlockByNumber":
        fields.pop("tag", None)
        return [tag, bool(fields.pop("full_transactions", False))]

    if method == "eth_getLogs":
        if isinstance(fields.get("fromBlock"), int):
            fields["fromBlock"] = hex(fields["fromBlock"])
        fields["toBlock"] = tag
        fields.pop("tag", None)
        return [fields]

    if method == "eth_call":
        fields.pop("tag", None)
        return [fields, tag]

    if method == "eth_getCode":
        address = fields.pop("address", None) or fields.pop("to", None)
        fields.pop("tag", None)
        if not address:
            raise ValueError("eth_getCode needs an address")
        return [address, tag]

    if method == "eth_getStorageAt":
        address = fields.pop("address", None) or fields.pop("to", None)
        position = fields.pop("position", None) or fields.pop("slot", None)
        fields.pop("tag", None)
        if not address or position is None:
            raise ValueError("eth_getStorageAt needs an address and a position")
        return [address, position, tag]

    raise ValueError(f"no JSON-RPC translation for {method!r}")


# ------------------------------------------------------------------- recorded


def call_key(method: str, params: Mapping[str, Any], block_number: int) -> str:
    """Content key of one pinned query, so a recording cannot be replayed loosely."""
    return sha256_payload({"method": method, "params": dict(params), "block": block_number})


class RecordedChain:
    """One captured view of **one** chain, replayable byte-for-byte with no network.

    ``calls`` maps ``call_key(method, params, block)`` to the result the provider
    returned. A missing key raises ``DataUnavailable`` — exactly what a third
    party gets when their provider cannot serve a height, so the offline path
    exercises the same failure branch as the live one.
    """

    def __init__(
        self,
        *,
        chain_id: int,
        blocks: Mapping[int, BlockHeader],
        calls: Mapping[str, Any] | None = None,
        logs: Sequence[Mapping[str, Any]] = (),
        name: str = "recorded",
    ) -> None:
        self.chain_id = chain_id
        self.name = f"{name}:{chain_id}"
        self._blocks = {int(number): block for number, block in blocks.items()}
        self._calls = dict(calls or {})
        self._logs = [dict(log) for log in logs]

    # --------------------------------------------------------------- reader

    def header(self, number: int) -> BlockHeader:
        try:
            return self._blocks[number]
        except KeyError:
            raise DataUnavailable(f"{self.name}: no recorded header at block {number}") from None

    def call_at(self, method: str, params: Mapping[str, Any], block_number: int) -> Any:
        key = call_key(method, params, block_number)
        if key not in self._calls:
            raise DataUnavailable(
                f"{self.name}: no recorded answer for {method} at block {block_number}"
            )
        return self._calls[key]

    def logs(
        self,
        *,
        address: str,
        from_block: int,
        to_block: int,
        topics: Sequence[str | None] = (),
    ) -> list[dict[str, Any]]:
        out = []
        for log in self._logs:
            if str(log.get("address", "")).lower() != address.lower():
                continue
            number = _quantity(log.get("blockNumber"))
            if not from_block <= number <= to_block:
                continue
            if topics and not _topics_match(topics, log.get("topics") or []):
                continue
            out.append(dict(log))
        return out

    # ---------------------------------------------------------- persistence

    def copy(self, *, name: str | None = None) -> RecordedChain:
        """A second reader over the same capture.

        Used to model "two provider processes" in offline mode. The report then
        says ``same_capture=true``, because two copies of one recording are two
        code paths, not two independent observations.
        """
        clone = RecordedChain.from_dict(self.to_dict())
        if name:
            clone.name = name
        return clone

    def to_dict(self) -> dict[str, Any]:
        return {
            "chain_id": self.chain_id,
            "name": self.name,
            "blocks": {
                str(number): block.to_dict() for number, block in sorted(self._blocks.items())
            },
            "calls": dict(sorted(self._calls.items())),
            "logs": list(self._logs),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> RecordedChain:
        blocks = {
            int(number): BlockHeader(**block)
            for number, block in dict(payload.get("blocks") or {}).items()
        }
        return cls(
            chain_id=int(payload["chain_id"]),
            blocks=blocks,
            calls=dict(payload.get("calls") or {}),
            logs=list(payload.get("logs") or []),
            name=str(payload.get("name", "recorded")),
        )


class ChainRecording:
    """A capture of several chains (data chain + settlement chain) in one file."""

    def __init__(self, chains: Mapping[int, RecordedChain]) -> None:
        self.chains = {int(chain_id): chain for chain_id, chain in chains.items()}

    def reader(self, chain_id: int) -> RecordedChain:
        try:
            return self.chains[chain_id]
        except KeyError:
            raise DataUnavailable(
                f"recording has no capture for chain {chain_id}; "
                f"it contains {sorted(self.chains)}"
            ) from None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "chain-recording/1.0",
            "chains": {str(chain_id): chain.to_dict() for chain_id, chain in self.chains.items()},
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> ChainRecording:
        if "chains" in payload:
            chains = {
                int(chain_id): RecordedChain.from_dict(body)
                for chain_id, body in dict(payload["chains"]).items()
            }
        else:  # tolerate a single-chain file
            chain = RecordedChain.from_dict(payload)
            chains = {chain.chain_id: chain}
        return cls(chains)

    def save(self, path: Path | str) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return target

    @classmethod
    def load(cls, path: Path | str) -> ChainRecording:
        return cls.from_dict(json.loads(Path(path).read_text("utf-8")))


def _topics_match(wanted: Sequence[str | None], actual: Sequence[str]) -> bool:
    if len(wanted) > len(actual):
        return False
    for want, have in zip(wanted, actual, strict=False):
        if want is None:
            continue
        if want.lower() != str(have).lower():
            return False
    return True


def _quantity(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    text = str(value)
    return int(text, 16) if text.startswith(("0x", "0X")) else int(text)
