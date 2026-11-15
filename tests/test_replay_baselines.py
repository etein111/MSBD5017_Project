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
from scripts import backfill, build_manifest, build_replay, run_baselines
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
    report = run_baselines.run(database, out)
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
    from scripts import quality_report

    database, _ = window
    result = quality_report.report(database)
    assert result["passed"], result
    assert result["WETH"]["swaps"] > 0
