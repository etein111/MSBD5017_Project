"""I3 live summary: run directories -> one table, prices kept apart from bundles."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from scripts.live import live_summary as ls

CUTOFF_TS = 1_800_000_000
SID = ["0x" + f"{i:02x}" * 32 for i in range(1, 5)]


def _report(signal_id: str, verdict: str = "COMPLETE") -> str:
    return (
        f"signal {signal_id}\n  chain            1\n  verdict          {verdict}\n"
        "  L0  PASS\n\n1/1 complete\n"
    )


def _day(root, day, *, entry, decisions, committed=True):
    d = root / day
    (d / "verify").mkdir(parents=True)
    signals = []
    for i, (asset, rule, decision) in enumerate(decisions):
        signals.append({
            "rule": {"template_id": "trend_follow", "direction": rule, "theta": "0.01"},
            "result": {"evidence": [{"feature": "f1", "value": -0.02, "unit": "fraction"}]},
            "record": {
                "signal_id": SID[i], "asset": asset, "direction": decision,
                "plan_hash": "0x" + "ab" * 32, "cutoff_block": entry - 800,
                "entry_block": entry, "horizon_blocks": 7200,
            },
        })
    (d / "signals.json").write_text(json.dumps(
        {"day": day, "cutoff_timestamp": CUTOFF_TS, "signals": signals}
    ))
    if committed:
        (d / "commit_live.out.json").write_text(json.dumps({"results": [
            {
                "signal_id": SID[i], "status": "committed", "tx_hash": "0x" + "cd" * 32,
                "block": 12_000_000 + i, "trial_index": i + 1, "gas_used": 1_034_000 + i,
                "mainnet_head_before_send": entry - 400 + i, "timestamp": CUTOFF_TS + 5_000,
            }
            for i in range(len(decisions))
        ]}))
    return d


@pytest.fixture
def runs(tmp_path):
    root = tmp_path / "runs"
    d = _day(root, "2026-11-20", entry=1_000, decisions=[
        ("WETH", "BUY", "HOLD"), ("WETH", "SELL", "SELL"), ("WBTC", "BUY", "BUY"),
    ])
    (d / "verify" / "WETH-0.log").write_text(_report(SID[0]))
    (d / "verify" / "WETH-1.try1.log").write_text(_report(SID[1], "FAILED  (MISSING_MANIFEST)"))
    (d / "verify" / "WETH-1.log").write_text(_report(SID[1]))
    (d / "verify" / "WBTC-0.log").write_text("")  # still running
    _day(root, "2026-11-21", entry=9_000, decisions=[("WETH", "BUY", "HOLD")], committed=False)
    (root / "cache.sqlite").write_text("")
    return root


def test_parse_verify_log_reads_verdict_and_code():
    assert ls.parse_verify_log(_report(SID[0])) == (SID[0], "complete", "")
    failed = ls.parse_verify_log(_report(SID[0], "FAILED  (MISSING_MANIFEST)"))
    assert failed == (SID[0], "failed", "MISSING_MANIFEST")
    with pytest.raises(ValueError):
        ls.parse_verify_log("")


def test_rows_use_final_attempt_and_skip_uncommitted_days(runs):
    rows = ls.build_rows(runs)
    assert [r["day"] for r in rows] == ["2026-11-20"] * 3  # 11-21 never reached the chain
    weth_sell = rows[1]
    assert weth_sell["verdict"] == "complete" and weth_sell["verify_attempts"] == 2
    assert rows[2]["verdict"] == "" and rows[2]["verify_attempts"] == 0  # empty log ignored
    assert weth_sell["lead_blocks"] == 1_000 - (1_000 - 400 + 1)
    assert weth_sell["latency_seconds"] == 5_000
    assert weth_sell["horizon_end_block"] == 8_200


def test_outcomes_hit_rules_and_pending(runs):
    rows = ls.build_rows(runs)
    prices = {
        "WETH": {"1000": "100", "8200": "90"},  # down 10%: SELL hits, HOLD abstains
        "WBTC": {"1000": "100"},                 # horizon price missing: pending
    }
    ls.attach_outcomes(rows, prices)
    assert rows[0]["forward_return"] == "-0.1" and rows[0]["hit"] is None
    assert rows[1]["hit"] is True
    assert rows[2]["forward_return"] is None and rows[2]["hit"] is None

    summary = ls.summarise(rows, source="runs")
    out = summary["outcomes"]
    assert (out["matured"], out["pending"], out["directional_matured"], out["hits"]) == (2, 1, 1, 1)
    assert Decimal(out["mean_directional_return"]) == Decimal("0.1")  # SELL earns the drop
    assert summary["verdicts"] == {"complete": 2, "unverified": 1}
    assert summary["commit_before_entry"]["all_before_entry"] is True
    table = ls.render_table(summary)
    assert "| 3 | 1 / 1 / 1 | 2/3 |" in table and "`complete (2 runs)`" in table


class FakeProvider:
    """slot0 with sqrtPriceX96 = 2**96, i.e. raw ratio 1."""

    def __init__(self):
        self.heights = []

    def call(self, method, params, height):
        assert method == "eth_call" and params["tag"] == hex(height)
        self.heights.append(height)
        return SimpleNamespace(result="0x" + f"{1 << 96:064x}" + "0" * 64 * 6)


def test_fetch_prices_only_for_finalized_horizons(runs):
    rows = ls.build_rows(runs)
    provider = FakeProvider()
    prices: dict = {}
    assert ls.fetch_prices(rows, prices, provider, finalized=8_199) == 0
    assert ls.fetch_prices(rows, prices, provider, finalized=8_200) == 4  # 2 assets x 2 heights
    assert sorted(set(provider.heights)) == [1_000, 8_200]
    assert ls.fetch_prices(rows, prices, provider, finalized=8_200) == 0  # cached
    # raw ratio 1 -> WETH (quote is token0, 6 vs 18 decimals) is 1e12 USDC per WETH
    assert Decimal(prices["WETH"]["1000"]) == Decimal(10) ** 12


def test_prices_file_round_trip(tmp_path):
    path = tmp_path / "prices.json"
    ls.write_prices(path, {"WETH": {"20": "2", "3": "1"}}, "drpc")
    payload = json.loads(path.read_text())
    assert list(payload["assets"]["WETH"]) == ["3", "20"]
    assert ls.load_prices(path) == {"WETH": {"3": "1", "20": "2"}}
    assert ls.load_prices(tmp_path / "missing.json") == {}
