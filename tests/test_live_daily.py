"""I3 daily live run against a fake mainnet RPC."""

import io
import json

import pytest

from agent.executor import execute
from agent.orchestrator import TABLE_PATH
from data import fetcher
from data.fetcher import AAVE_POOL, EVENT_TOPICS, LIQUIDITY, POOL_ASSETS, SLOT0
from schemas.signal import SignalRecord
from scripts.live import live_daily
from verifier import artifacts
from verifier.store import open_bundle

FINALIZED = 1_000_123
LATEST = FINALIZED + 70


def abi(*values):
    return "0x" + "".join(f"{value % (1 << 256):064x}" for value in values)


def block_hash(height):
    return f"0x{height:064x}"


class FakeChain:
    def __init__(self):
        self.calls = []
        self.finalized = FINALIZED

    def __call__(self, request, *, timeout):
        message = json.loads(request.data)
        method, params = message["method"], message["params"]
        self.calls.append(method)
        if method == "eth_chainId":
            result = "0x1"
        elif method == "eth_getBlockByNumber":
            tag = params[0]
            height = {"finalized": self.finalized, "latest": self.finalized + 70}.get(tag) or (
                int(tag, 16)
            )
            result = {
                "number": hex(height), "hash": block_hash(height),
                "timestamp": hex(1_700_000_000 + 12 * height),
            }
        elif method == "eth_getLogs":
            result = self.logs(params[0])
        else:
            result = self.state(params[0], int(params[1], 16))
        return io.BytesIO(json.dumps({"id": message["id"], "result": result}).encode())

    @staticmethod
    def logs(query):
        first = int(query["fromBlock"], 16)
        pool = query["address"]
        weth = pool == POOL_ASSETS[0][0]
        base = (first % 7 + 1) * (10**18 if weth else 10**8)
        base = base if first % 3 else -base
        quote = -base // 1000
        deltas = (quote, base) if weth else (base, quote)
        return [{
            "address": pool, "blockNumber": hex(first), "blockHash": block_hash(first),
            "logIndex": "0x0", "removed": False,
            "topics": [EVENT_TOPICS[0], abi(1), abi(2)],
            "data": abi(*deltas, 1 << 96, 100, 0),
        }]

    @staticmethod
    def state(call, height):
        if call["to"] == AAVE_POOL:
            return abi(0, 0, 0, 0, 10**25 + height, *([0] * 10))
        if call["data"] == SLOT0:
            # ~3000 USDC/WETH (USDC is token0) and ~60000 USDC/WBTC (WBTC is token0).
            root = 18_257 if call["to"] == POOL_ASSETS[0][0] else 24
            return abi((root << 96) + (height % 997) * (1 << 80), 0, 0, 0, 0, 0, 1)
        if call["data"] == LIQUIDITY:
            return abi(10**18 + height)
        raise AssertionError(f"unexpected call {call}")


@pytest.fixture
def chain(monkeypatch):
    fake = FakeChain()
    monkeypatch.setattr(fetcher, "urlopen", fake)
    monkeypatch.setattr(fetcher.time, "sleep", lambda _: None)
    return fake


def test_cutoff_is_finalized_depth_on_grid():
    assert live_daily.choose_cutoff(FINALIZED) == 1_000_000
    assert live_daily.choose_cutoff(1_000_064) == 1_000_000
    assert live_daily.choose_cutoff(1_000_063) == 999_900
    with pytest.raises(ValueError):
        live_daily.choose_cutoff(live_daily.HISTORY_BLOCKS)


def test_daily_run_emits_verifiable_signals_and_reuses_cache(chain, tmp_path):
    provider = live_daily.LiveProvider("https://example.invalid", name="fake", rps=1e9)
    out = tmp_path / "i3"
    cache = tmp_path / "cache.sqlite"
    summary = live_daily.run(provider, output=out, cache=cache, storage="file:test")

    assert summary["cutoff_block"] == 1_000_000
    assert summary["entry_block"] == LATEST + 300
    assert len(summary["signals"]) == len(live_daily.ASSETS) * len(live_daily.RULE_PLANS)
    day_dir = out / summary["day"]
    roots = {asset: d["dataset_root"] for asset, d in summary["datasets"].items()}
    assert set(roots) == set(live_daily.ASSETS)
    # Each asset commits its own table, so the roots differ from each other
    # and from the envelope-only manifest.
    assert len(set(roots.values()) | {summary["envelope_root"]}) == len(roots) + 1
    for signal in summary["signals"]:
        record = SignalRecord.model_validate(signal["record"])
        assert record.dataset_root == roots[record.asset]
        assert record.cutoff_block == 1_000_000 <= record.entry_block
        assert signal["result"]["status"] == "OK"
        assert signal["plan"]["created_at_block"]["block_hash"] == block_hash(1_000_000)

        # The bundle is what the verifier opens: its manifest lists the table,
        # re-derives the committed root, and replaying the table reproduces the
        # committed decision.
        bundle = open_bundle(day_dir / signal["bundle"])
        manifest = artifacts.load_manifest(bundle).verify_root()
        assert manifest.dataset_root == record.dataset_root
        assert TABLE_PATH in {entry.path for entry in manifest.files}
        assert len(manifest.files) == summary["envelopes"] + 1
        table = artifacts.load_table(bundle)
        assert table.table_hash() == signal["table_hash"]
        assert table.asset == record.asset
        plan = artifacts.load_plan(bundle)
        assert execute(plan, table, record.executor_version).to_dict() == signal["result"]
        assert artifacts.load_signal(bundle) == record
    saved = json.loads((day_dir / "signals.json").read_text())
    assert saved["datasets"] == summary["datasets"]
    assert (day_dir / "dataset" / "manifest.json").is_file()
    with pytest.raises(ValueError, match="one run per UTC day"):
        live_daily.run(provider, output=out, cache=cache, storage="file:test")

    # A day later only the 7200 new blocks are fetched; the overlap comes from cache.
    chain.calls.clear()
    chain.finalized += 7200
    tomorrow = live_daily.LiveProvider("https://example.invalid", name="fake", rps=1e9)
    later = live_daily.run(tomorrow, output=tmp_path / "next", cache=cache, storage="file:test")
    assert later["cutoff_block"] == 1_007_200
    assert later["envelope_root"] != summary["envelope_root"]
    # 72 new pages plus the old one-block cutoff page, now a full page.
    assert chain.calls.count("eth_getLogs") == 73 * len(POOL_ASSETS)
    assert chain.calls.count("eth_call") == 72 * len(POOL_ASSETS) * 3
