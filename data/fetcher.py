"""Pinned Ethereum RPC transport and fixed-size historical queries."""

from __future__ import annotations

import json
import ssl
import time
from collections import Counter
from collections.abc import Iterator
from functools import lru_cache
from http.client import IncompleteRead
from itertools import count
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from Crypto.Hash import keccak

from agent.tools.context import resolve_block
from agent.tools.provider import ProviderResponse


class RPCError(RuntimeError):
    pass


class RetryableRPCError(RPCError):
    """A transient request failure that exhausted its short retries."""


class RPCProvider:
    """Serial HTTP transport with rate limiting and bounded retries."""

    def __init__(self, url: str, *, name: str, rps: float = 5, attempts: int = 4) -> None:
        if not 0 < rps < float("inf") or attempts < 1:
            raise ValueError("rps and attempts must be positive")
        self._url = url
        self.name = name
        self._interval = 1 / rps
        self._attempt_limit = attempts
        self._next_request = 0.0
        self._ids = count(1)
        self._cached_header = lru_cache(maxsize=128)(self._read_header)
        self.attempts: Counter[str] = Counter()
        self.successes: Counter[str] = Counter()

    def _request(self, method: str, params: list) -> ProviderResponse:
        request_id = next(self._ids)
        body = json.dumps(
            {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        ).encode()
        request = Request(
            self._url, data=body,
            headers={"Content-Type": "application/json", "User-Agent": "msbd5017-pit-trade/0.1"},
        )
        for attempt in range(self._attempt_limit):
            time.sleep(max(0, self._next_request - time.monotonic()))
            self._next_request = time.monotonic() + self._interval
            self.attempts[method] += 1
            retry_after = ""
            try:
                with urlopen(request, timeout=30) as response:
                    raw = response.read()
            except HTTPError as exc:
                status = exc.code
                retry_after = exc.headers.get("Retry-After", "")
                exc.close()
                # A transient redirect can clear on retry. Keep POSTing to the
                # configured RPC URL so the request and credentials stay there.
                if status not in (308, 408, 429) and not 500 <= status < 600:
                    raise RPCError(f"{method}: HTTP {status}") from None
                failure = f"HTTP {status}"
            except ssl.SSLCertVerificationError:
                raise RPCError(f"{method}: TLS certificate verification failed") from None
            except (URLError, TimeoutError, ConnectionError, ssl.SSLError, IncompleteRead) as exc:
                if isinstance(getattr(exc, "reason", None), ssl.SSLCertVerificationError):
                    raise RPCError(f"{method}: TLS certificate verification failed") from None
                failure = type(getattr(exc, "reason", exc)).__name__
            else:
                try:
                    message = json.loads(raw)
                except ValueError:
                    raise RPCError(f"{method}: invalid JSON response") from None
                if not isinstance(message, dict) or message.get("id") != request_id:
                    raise RPCError(f"{method}: invalid JSON-RPC response ID")
                error = message.get("error")
                if error is None and "result" in message:
                    self.successes[method] += 1
                    return ProviderResponse(message["result"], raw)
                code = error.get("code") if isinstance(error, dict) else None
                failure = f"JSON-RPC error {code if type(code) is int else 'unknown'}"
                if code != 429:
                    raise RPCError(f"{method}: {failure}")
            if attempt + 1 < self._attempt_limit:
                delay = min(int(retry_after), 60) if retry_after.isascii() and (
                    retry_after.isdecimal() and len(retry_after) <= 6
                ) else 0
                time.sleep(max(delay, 2**attempt))
        raise RetryableRPCError(f"{method}: {failure} after {self._attempt_limit} attempts")

    def chain_id(self) -> int:
        return int(self._request("eth_chainId", []).result, 16)

    def call(self, method: str, params: dict, block_number: int) -> ProviderResponse:
        if resolve_block(params, tool=method, cutoff=block_number) != block_number:
            raise ValueError("request height must match the envelope height")
        tag = hex(block_number)
        match method:
            case "eth_getLogs":
                if "blockHash" in params:
                    raise ValueError("blockHash cannot be combined with a log range")
                start = params["fromBlock"]
                start = int(start, 16 if start.startswith("0x") else 10) if (
                    isinstance(start, str)
                ) else start
                wire_params = [{**params, "fromBlock": hex(start), "toBlock": tag}]
            case "eth_call":
                wire_params = [{key: value for key, value in params.items() if key != "tag"}, tag]
            case "eth_getBlockByNumber":
                wire_params = [tag, params.get("full_transactions", False)]
            case "eth_getCode":
                wire_params = [params["address"], tag]
            case "eth_getStorageAt":
                wire_params = [params["address"], params["position"], tag]
            case "eth_getTransactionReceipt":
                wire_params = [params["transactionHash"]]
            case _:
                raise ValueError(f"unsupported method: {method}")
        response = self._request(method, wire_params)
        if method == "eth_getTransactionReceipt":
            if not response.result or response.result.get("blockNumber") != tag:
                raise RPCError("receipt does not belong to the requested block")
        return response

    def header(self, block_number: int) -> tuple[str, int]:
        return self._cached_header(block_number)

    def _read_header(self, block_number: int) -> tuple[str, int]:
        block = self.call("eth_getBlockByNumber", {"tag": hex(block_number)}, block_number).result
        if not isinstance(block, dict) or block.get("number") != hex(block_number):
            raise RPCError(f"missing or mismatched header at block {block_number}")
        try:
            return block["hash"], int(block["timestamp"], 16)
        except (KeyError, TypeError, ValueError):
            raise RPCError(f"invalid header at block {block_number}") from None


def _signature(signature: str) -> str:
    return keccak.new(digest_bits=256, data=signature.encode()).hexdigest()


POOL_ASSETS = (
    ("0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640", "c02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"),
    ("0x99ac8ca7087fa4a2a1fb6357269965a2014abc35", "2260fac5e5542a773aa44fbcfedf7c193bc2c599"),
)
AAVE_POOL = "0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2"
EVENT_TOPICS = [
    "0x" + _signature(event) for event in (
        "Swap(address,address,int256,int256,uint160,uint128,int24)",
        "Mint(address,address,int24,int24,uint128,uint256,uint256)",
        "Burn(address,int24,int24,uint128,uint256,uint256)",
    )
]
SLOT0 = "0x" + _signature("slot0()")[:8]
LIQUIDITY = "0x" + _signature("liquidity()")[:8]
RESERVE = "0x" + _signature("getReserveData(address)")[:8]


def log_queries(start: int, end: int, page_size: int) -> Iterator[tuple[str, dict]]:
    """Yield gapless inclusive pages aligned to the requested start."""
    if not 0 <= start <= end or page_size < 1:
        raise ValueError("invalid block range or page size")
    for first in range(start, end + 1, page_size):
        last = min(end, first + page_size - 1)
        for pool, _ in POOL_ASSETS:
            yield "eth_getLogs", {
                "address": pool,
                "topics": [EVENT_TOPICS],
                "fromBlock": hex(first),
                "toBlock": hex(last),
            }


def snapshot_queries(start: int, end: int) -> Iterator[tuple[str, dict]]:
    """Read pool price/liquidity and Aave reserve state every 100 blocks."""
    for height in range(start, end + 1, 100):
        for pool, asset in POOL_ASSETS:
            for target, data in (
                (pool, SLOT0), (pool, LIQUIDITY), (AAVE_POOL, RESERVE + asset.zfill(64)),
            ):
                yield "eth_call", {"to": target, "data": data, "tag": hex(height)}
