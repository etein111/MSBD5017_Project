"""B1 transport, fixed query boundaries, and recovery tests."""

import io
import json
import sqlite3
import ssl
from contextlib import closing
from http.client import IncompleteRead
from urllib.error import HTTPError

import pytest

from agent.tools.errors import PITViolation
from data import fetcher
from scripts.datasets import backfill


@pytest.mark.parametrize("failure", [308, 408, 429, ssl.SSLError, IncompleteRead])
def test_pinned_retry_keeps_wire_params_and_response(monkeypatch, failure):
    requests = []
    raw = b'{"jsonrpc":"2.0","id":1,"result":[]}\n'

    def send(request, *, timeout):
        requests.append(json.loads(request.data))
        if len(requests) == 1:
            if failure is ssl.SSLError:
                raise ssl.SSLError("record layer failure")
            if failure is IncompleteRead:
                raise IncompleteRead(b"partial response")
            raise HTTPError(request.full_url, failure, "transient error", {}, None)
        return io.BytesIO(raw)

    monkeypatch.setattr(fetcher, "urlopen", send)
    monkeypatch.setattr(fetcher.time, "sleep", lambda _: None)
    provider = fetcher.RPCProvider("https://example.invalid", name="test")
    params = {"fromBlock": 3, "toBlock": "4"}
    assert provider.call("eth_getLogs", params, 4).raw == raw
    assert requests[0] == requests[1]
    assert requests[0]["params"] == [{"fromBlock": "0x3", "toBlock": "0x4"}]
    assert provider.attempts["eth_getLogs"] == 2
    with pytest.raises(PITViolation):
        provider.call("eth_getLogs", params, 3)
    assert len(requests) == 2


def test_page_bounds_and_resumable_empty_pages(monkeypatch, tmp_path):
    def response(request, *, timeout):
        message = json.loads(request.data)
        method = message["method"]
        if method == "eth_getBlockByNumber":
            result = {
                "number": message["params"][0], "hash": "0x" + "1" * 64, "timestamp": "0x1",
            }
        elif method == "eth_getLogs":
            result = []
        else:
            result = "0x" + "1" * 64
        return io.BytesIO(json.dumps({"id": message["id"], "result": result}).encode())

    monkeypatch.setattr(fetcher, "urlopen", response)
    monkeypatch.setattr(fetcher.time, "sleep", lambda _: None)
    monkeypatch.setitem(backfill.WINDOWS, "is", (10, 14))
    provider = fetcher.RPCProvider("https://example.invalid", name="test")
    output = tmp_path / "is.sqlite"
    assert backfill.backfill(provider, "is", 2, output, None) == 5
    calls = provider.attempts.copy()
    backfill.backfill(provider, "is", 2, output, None)
    assert provider.attempts == calls
    with pytest.raises(ValueError, match="different backfill"):
        backfill.backfill(provider, "is", 3, output, None)
    with closing(sqlite3.connect(output)) as db:
        payloads = [
            json.loads(payload) for (payload,) in
            db.execute("SELECT payload FROM envelopes ORDER BY id")
        ]
    pages = payloads[:6]
    assert [p["block_number"] for p in pages] == [11, 11, 13, 13, 14, 14]
    assert [p["params"]["fromBlock"] for p in pages] == ["0xa", "0xa", "0xc", "0xc", "0xe", "0xe"]
    assert all(p["response"] == [] for p in pages)
    assert len(payloads) == 12
