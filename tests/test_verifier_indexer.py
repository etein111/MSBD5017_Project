"""C4 acceptance: the ledger can be rebuilt from the deploy block onward."""

from __future__ import annotations

import json

import pytest

from verifier.commitment import SIGNAL_COMMITTED_TOPIC0
from verifier.demo import SETTLEMENT_CHAIN_ID, build
from verifier.indexer import EventIndexer, load_events, save_events

CONTRACT = "0x" + "5e" * 20


@pytest.fixture(scope="module")
def scenario(tmp_path_factory):
    return build(tmp_path_factory.mktemp("indexer"))


def test_scan_finds_the_commitment_and_stamps_its_block(scenario) -> None:
    indexer = EventIndexer(
        scenario.settlement, CONTRACT, from_block=scenario.commitment.committed_at_block
    )
    scan = indexer.scan(scenario.commitment.committed_at_block)

    assert scan.logs_seen == 1
    assert len(scan.commitments) == 1
    commitment = scan.commitments[0]
    assert commitment.signal_id == scenario.commitment.signal_id
    # The timestamp comes from the header, not from the event payload.
    assert commitment.committed_at_timestamp == scenario.commitment.committed_at_timestamp


def test_scan_before_the_deploy_block_finds_nothing(scenario) -> None:
    indexer = EventIndexer(
        scenario.settlement, CONTRACT, from_block=scenario.commitment.committed_at_block + 1
    )
    scan = indexer.scan(scenario.commitment.committed_at_block + 1)
    assert scan.logs_seen == 0
    assert scan.commitments == ()


def test_scan_filters_by_address(scenario) -> None:
    indexer = EventIndexer(
        scenario.settlement, "0x" + "00" * 20, from_block=0
    )
    scan = indexer.scan(30_000_000)
    assert scan.logs_seen == 0


def test_scan_filters_by_topic(scenario) -> None:
    logs = scenario.settlement.logs(
        address=CONTRACT, from_block=0, to_block=30_000_000, topics=["0x" + "00" * 32]
    )
    assert logs == []
    logs = scenario.settlement.logs(
        address=CONTRACT, from_block=0, to_block=30_000_000, topics=[SIGNAL_COMMITTED_TOPIC0]
    )
    assert len(logs) == 1


def test_a_duplicate_event_is_counted_not_silently_overwritten(scenario) -> None:
    payload = scenario.recording.to_dict()
    chain = payload["chains"][str(SETTLEMENT_CHAIN_ID)]
    duplicate = dict(chain["logs"][0])
    duplicate["logIndex"] = "0x1"
    chain["logs"].append(duplicate)

    from verifier.chain import ChainRecording

    settlement = ChainRecording.from_dict(payload).reader(SETTLEMENT_CHAIN_ID)
    scan = EventIndexer(settlement, CONTRACT, from_block=0).scan(30_000_000)
    assert scan.logs_seen == 2
    assert len(scan.commitments) == 1
    assert scan.duplicates == 1


def test_events_round_trip_through_jsonl(scenario, tmp_path) -> None:
    indexer = EventIndexer(scenario.settlement, CONTRACT, from_block=0)
    scan = indexer.scan(30_000_000)
    path = save_events(tmp_path / "events.jsonl", list(scan.commitments))

    rows = path.read_text("utf-8").strip().splitlines()
    assert len(rows) == 1
    assert json.loads(rows[0])["signal_id"] == scenario.commitment.signal_id

    loaded = load_events(path)
    assert loaded == list(scan.commitments)


def test_indexer_rejects_a_bad_address(scenario) -> None:
    with pytest.raises(ValueError, match="not an address"):
        EventIndexer(scenario.settlement, "0x123", from_block=0)
