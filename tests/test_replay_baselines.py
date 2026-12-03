"""B9 replay cuts and B10 baselines, end to end on a fake mainnet backfill."""

import json
import sqlite3
from contextlib import closing

import pytest

from agent.baselines import BASELINES, decide
from agent.executor import EXECUTOR_VERSION, build_signal_record
from agent.metrics.table import build_table
from data import replay
from data.fetcher import RPCProvider
from data.quality import decode_inputs
from schemas.plan import BlockRef, Direction
from scripts.datasets import backfill, build_manifest, build_replay, run_baselines
from tests.test_live_daily import chain  # noqa: F401 - fixture

START = 1_000_000
BLOCKS = 2 * replay.STRIDE_BLOCKS + replay.HISTORY_BLOCKS + replay.ENTRY_DELAY + (
    replay.HORIZON_BLOCKS
) + 1


@pytest.fixture
def window(chain, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setitem(backfill.WINDOWS, "is", (START, START + BLOCKS - 1))
    provider = RPCProvider("https://example.invalid", name="fake", rps=1e9)
    database = tmp_path / "is.sqlite"
    backfill.backfill(provider, "is", 100, database, None)
    parent = tmp_path / "is-dataset"
    build_manifest.export_backfill(database, parent, dataset_id="test-is-v1",
                                   storage="file:test", query_version="queries/b1-raw/1")
    return database, parent


def test_schedule_leaves_history_and_horizon():
    cutoffs = replay.schedule(START, START + BLOCKS - 1)
    assert cutoffs == [START + replay.HISTORY_BLOCKS + i * replay.STRIDE_BLOCKS for i in range(3)]
    assert cutoffs[-1] + replay.ENTRY_DELAY + replay.HORIZON_BLOCKS <= START + BLOCKS - 1


def test_replay_cut_excludes_the_page_past_the_cutoff(window, tmp_path):
    database, parent = window
    with closing(sqlite3.connect(database)) as db:
        config = replay.read_config(db)
        cutoff = replay.schedule(config.start, config.end)[1]
        envelopes = replay.select(db, config, cutoff)
        with pytest.raises(ValueError, match="off the grid"):
            replay.select(db, config, cutoff + 1)
    assert max(e.block_number for e in envelopes) == cutoff
    log_end = max(e.block_number for e in envelopes if e.method == "eth_getLogs")
    assert log_end == cutoff - 1
    assert min(e.block_number for e in envelopes) == cutoff - replay.HISTORY_BLOCKS

    out = tmp_path / "replay"
    summary = build_replay.build("is", database, parent, out)
    assert len(summary["points"]) == 3
    roots = {p["dataset_root"] for p in summary["points"]}
    assert len(roots) == 3
    outcomes = json.loads((out / "outcomes.json").read_text())
    assert len(outcomes) == 3 * len(build_replay.ASSETS)
    # Rebuilding is byte-identical (manifests are write-once and would raise otherwise).
    assert build_replay.build("is", database, parent, out)["points"] == summary["points"]


def test_baselines_use_execute_and_respect_the_cutoff(window, tmp_path):
    database, parent = window
    out = tmp_path / "replay"
    build_replay.build("is", database, parent, out)
    report = run_baselines.run(database, out, frozen=tmp_path / "none.json")
    assert set(report["summary"]) == set(BASELINES)
    assert all(s["signals"] == 3 * 2 for s in report["summary"].values())
    assert report["summary"]["always_long"]["directions"] == {"BUY": 6}

    with closing(sqlite3.connect(database)) as db:
        config = replay.read_config(db)
        cutoff = replay.schedule(config.start, config.end)[0]
        envelopes = replay.select(db, config, cutoff)
    head = next(e for e in envelopes if e.block_number == cutoff)
    created = BlockRef(chain_id=1, block_number=cutoff, block_hash=head.block_hash)
    decoded = decode_inputs(envelopes, "WETH")
    table = build_table(asset="WETH", as_of_block=cutoff, snapshots=decoded.snapshots,
                        swaps=decoded.swaps, borrow_rates=decoded.borrow_rates)
    for name in BASELINES:
        first = decide(name, table, created, 7200, EXECUTOR_VERSION)
        again = decide(name, table, created, 7200, EXECUTOR_VERSION)
        assert first.plan.plan_hash() == again.plan.plan_hash()
        assert first.result == again.result
        assert first.plan.created_at_block == created
        record = build_signal_record(first.result, first.plan, dataset_id="x",
                                     dataset_root="0x" + "11" * 32, entry_block=cutoff + 100,
                                     signal_timestamp="2026-01-01T00:00:00Z")
        assert record.direction == first.result.direction
        if first.result.direction is not Direction.HOLD:
            assert first.plan.rule.action.direction == first.result.direction
    with pytest.raises(ValueError, match="table cutoff"):
        decide("always_long", table, created.model_copy(update={"block_number": cutoff + 100}),
               7200, EXECUTOR_VERSION)


def test_random_baseline_is_seeded_by_asset_and_block():
    created = BlockRef(chain_id=1, block_number=123, block_hash="0x" + "ab" * 32)
    first = BASELINES["random"]("WETH", created, 7200)[0]
    assert first.plan_hash() == BASELINES["random"]("WETH", created, 7200)[0].plan_hash()
    directions = {
        BASELINES["random"]("WETH", created.model_copy(update={"block_number": b}), 7200)[0]
        .rule.action.direction for b in range(100, 140)
    }
    assert directions == {Direction.BUY, Direction.SELL}


def test_quality_report_passes_on_a_complete_backfill(window):
    from scripts.datasets import quality_report

    database, _ = window
    result = quality_report.report(database)
    assert result["passed"], result
    assert result["WETH"]["swaps"] > 0
    for asset in ("WETH", "WBTC"):
        summary = result[asset]
        assert summary["max_depth_move"].endswith("%")
        assert summary["max_depth_move_block"] is not None
        assert isinstance(summary["tick_move_at_max_depth_move"], int)


def test_quality_report_tick_matches_uniswap_definition():
    from agent.metrics import PoolSnapshot
    from scripts.datasets.quality_report import _tick

    def at(sqrt_price_x96):
        return _tick(PoolSnapshot(1, sqrt_price_x96, 1, 6, 18, False))

    assert at(1 << 96) == 0
    # Just above / below sqrt(1.0001^100): the tick is the floor of log_1.0001(price).
    root = (1 << 96) * 1.0001 ** 50
    assert at(int(root * (1 + 1e-9))) == 100
    assert at(int(root * (1 - 1e-9))) == 99
    assert at(int((1 << 96) / 1.0001 ** 50 * (1 + 1e-9))) == -100


def test_rule_combo_search_space_and_selection():
    from decimal import Decimal

    from agent.baselines import rule_combo

    space = rule_combo.candidates()
    assert len(space) == 48
    assert len({c.candidate_id for c in space}) == 48

    a, b, c = space[:3]
    trials = [
        (a, rule_combo.score([Decimal("0.01")] * 20)),
        (b, rule_combo.score([Decimal("0.05")] * 5 + [None] * 20)),  # too few trades
        (c, rule_combo.score([Decimal("0.01")] * 20)),  # tie with a: earliest id wins
    ]
    assert rule_combo.select(trials) == min((a, c), key=lambda p: p.candidate_id)


def test_rule_combo_fade_mirrors_follow():
    from agent.baselines import rule_combo

    created = BlockRef(chain_id=1, block_number=123, block_hash="0x" + "ab" * 32)
    follow = rule_combo.RuleParams("price_momentum", 3600, "0.01", "1", "follow")
    fade = rule_combo.RuleParams("price_momentum", 3600, "0.01", "1", "fade")
    buy_follow, sell_follow = rule_combo.plans(follow, "WETH", created, 7200)
    buy_fade, sell_fade = rule_combo.plans(fade, "WETH", created, 7200)
    assert buy_follow.rule.conditions[0] == sell_fade.rule.conditions[0]
    assert sell_follow.rule.conditions[0] == buy_fade.rule.conditions[0]
    assert buy_follow.rule.conditions[1].rhs == "1"


def test_rule_combo_is_selected_on_is_once(window, tmp_path, monkeypatch):
    from agent.baselines import rule_combo
    from scripts.datasets import select_rule_combo

    database, parent = window
    out = tmp_path / "replay"
    build_replay.build("is", database, parent, out)
    # The fake chain's regular swaps never confirm on volume, so every candidate
    # holds; selection itself is covered by test_rule_combo_search_space_and_selection.
    with pytest.raises(ValueError, match="no candidate"):
        select_rule_combo.search(database, out)
    monkeypatch.setattr(rule_combo, "select", lambda trials, min_trades: trials[0][0])
    log = select_rule_combo.search(database, out)
    assert all(t["trades"] == 0 for t in log["trials"])
    assert log["trial_count"] == len(log["trials"]) == 48

    frozen = tmp_path / "frozen.json"
    frozen.write_text(json.dumps({"search_version": rule_combo.SEARCH_VERSION,
                                  "selected": rule_combo.candidates()[0].to_dict()}))
    report = run_baselines.run(database, out, frozen=frozen)
    assert report["summary"]["rule_combo"]["signals"] == 6
    assert report["rule_combo"]["candidate_id"] == rule_combo.candidates()[0].candidate_id

    points = json.loads((out / "points.json").read_text())
    (out / "points.json").write_text(json.dumps({**points, "window": "oos"}))
    with pytest.raises(ValueError, match="IS only"):
        select_rule_combo.search(database, out)
