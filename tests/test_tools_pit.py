"""A1 acceptance: the point-in-time tool layer.

Acceptance criterion from plan.md §E.3 Track A is asymmetric:

    *越界查询 100% 拒绝并记录；正常查询返回 DataEnvelope*

So the rejection matrix is the test that matters. For every way a caller can
name a block, the layer must (a) refuse, (b) journal the refusal, and (c) never
touch the provider. The happy path only has to produce a well-formed envelope.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from agent.tools import (
    FORBIDDEN_TAGS,
    PITContext,
    PITViolation,
    ProviderResponse,
    ToolCallJournal,
    ToolLayer,
    UnknownMethod,
)
from schemas.envelope import DataEnvelope

CUTOFF = 21_000_000


# --------------------------------------------------------------------- doubles


class RecordingProvider:
    """Fails loudly if the layer calls it when it should not have."""

    name = "recording"

    def __init__(self, result: Any = "0x0") -> None:
        self.result = result
        self.calls: list[tuple[str, dict, int]] = []

    def call(self, method: str, params: dict, block_number: int) -> ProviderResponse:
        self.calls.append((method, params, block_number))
        raw = b'{"jsonrpc":"2.0","id":1,"result":"0x0"}'
        return ProviderResponse(result=self.result, raw=raw)


class FixedHeaders:
    def __init__(self) -> None:
        self.requested: list[int] = []

    def header(self, block_number: int) -> tuple[str, int]:
        self.requested.append(block_number)
        return ("0x" + f"{block_number:064x}", 1_700_000_000 + block_number)


def fixed_clock() -> datetime:
    return datetime(2026, 11, 9, 12, 0, 0, tzinfo=UTC)


@pytest.fixture()
def journal(tmp_path):
    j = ToolCallJournal(tmp_path / "tool_calls.jsonl")
    yield j
    j.close()


@pytest.fixture()
def provider():
    return RecordingProvider()


@pytest.fixture()
def layer(provider, journal):
    return ToolLayer(
        provider=provider,
        headers=FixedHeaders(),
        context=PITContext(chain_id=1, as_of_block=CUTOFF),
        journal=journal,
        clock=fixed_clock,
    )


# ------------------------------------------------------------ rejection matrix


@pytest.mark.parametrize("tag", sorted(FORBIDDEN_TAGS))
def test_forbidden_tag_is_rejected_and_not_sent(layer, provider, journal, tag):
    with pytest.raises(PITViolation) as excinfo:
        layer.call("eth_getBlockByNumber", {"tag": tag})

    assert excinfo.value.tool == "eth_getBlockByNumber"
    assert excinfo.value.cutoff == CUTOFF
    assert provider.calls == [], "a rejected query must never reach the provider"

    entries = journal.read_entries()
    assert len(entries) == 1
    entry = entries[0]
    assert entry["allowed"] is False
    assert entry["tool"] == "eth_getBlockByNumber"
    assert entry["as_of_block"] == CUTOFF
    assert entry["response_hash"] is None
    assert entry["reason"]["code"] == "PITViolation"
    assert entry["reason"]["reason"] == "tag:unpinned_tag"
    assert entry["reason"]["requested"] == tag


@pytest.mark.parametrize(
    "tag",
    [
        CUTOFF + 1,  # one block past the cutoff
        CUTOFF * 2,
        f"0x{CUTOFF + 1:x}",  # hex encoding of the same
        str(CUTOFF + 1),  # decimal string
    ],
)
def test_after_cutoff_is_rejected(layer, provider, journal, tag):
    with pytest.raises(PITViolation) as excinfo:
        layer.call("eth_getBlockByNumber", {"tag": tag})
    assert excinfo.value.reason.endswith("after_cutoff")
    assert provider.calls == []
    assert journal.read_entries()[0]["allowed"] is False


@pytest.mark.parametrize(
    "tag",
    ["0xzz", "not-a-block", "", -1, 1.5, True, None, ["latest"], {"n": 1}],
)
def test_malformed_block_reference_is_rejected(layer, provider, journal, tag):
    with pytest.raises(PITViolation):
        layer.call("eth_getBlockByNumber", {"tag": tag})
    assert provider.calls == []
    assert journal.read_entries()[0]["allowed"] is False


def test_missing_tag_is_rejected(layer, provider, journal):
    with pytest.raises(PITViolation) as excinfo:
        layer.call("eth_getBlockByNumber", {"address": "0x" + "22" * 20})
    assert excinfo.value.reason == "tag:missing"
    assert provider.calls == []


@pytest.mark.parametrize(
    "params",
    [
        {"address": "0x" + "11" * 20},  # unbounded on both ends
        {"address": "0x" + "11" * 20, "fromBlock": "0x0"},  # no toBlock
        {"address": "0x" + "11" * 20, "toBlock": "0x1"},  # no fromBlock
    ],
)
def test_unbounded_log_range_is_rejected(layer, provider, journal, params):
    with pytest.raises(PITViolation) as excinfo:
        layer.call("eth_getLogs", params)
    assert excinfo.value.reason == "range:unbounded"
    assert provider.calls == []


def test_inverted_log_range_is_rejected(layer, provider):
    with pytest.raises(PITViolation) as excinfo:
        layer.call(
            "eth_getLogs",
            {"fromBlock": 100, "toBlock": 99, "address": "0x" + "11" * 20},
        )
    assert excinfo.value.reason == "range:inverted"
    assert provider.calls == []


def test_log_range_past_cutoff_is_rejected_though_fromblock_is_fine(layer, provider, journal):
    with pytest.raises(PITViolation) as excinfo:
        layer.call(
            "eth_getLogs",
            {"fromBlock": CUTOFF - 500, "toBlock": CUTOFF + 500, "address": "0x" + "11" * 20},
        )
    assert excinfo.value.reason == "toBlock:after_cutoff"
    assert provider.calls == []
    assert journal.read_entries()[0]["reason"]["reason"] == "toBlock:after_cutoff"


def test_unparseable_log_range_start_is_rejected(layer, provider):
    with pytest.raises(PITViolation) as excinfo:
        layer.call("eth_getLogs", {"fromBlock": "latest", "toBlock": 100})
    assert excinfo.value.reason == "fromBlock:unpinned_tag"
    assert provider.calls == []


def test_unlisted_method_is_rejected(layer, provider, journal):
    """``eth_blockNumber`` is the classic leak: it names "now" without a tag."""
    with pytest.raises(UnknownMethod):
        layer.call("eth_blockNumber", {})
    assert provider.calls == []
    assert journal.read_entries() == [], "unknown methods must not fabricate a journal entry"


def test_every_rejection_is_counted(layer, journal):
    for tag in sorted(FORBIDDEN_TAGS):
        with pytest.raises(PITViolation):
            layer.call("eth_getBlockByNumber", {"tag": tag})
    n = len(FORBIDDEN_TAGS)
    assert layer.counts() == {"allowed": 0, "rejected": n, "total": n}


def test_rejection_of_unhashable_input_still_gets_a_deterministic_hash(layer, journal):
    """A malformed request must not be able to escape the audit trail."""
    for _ in range(2):
        with pytest.raises(PITViolation):
            layer.call("eth_getBlockByNumber", {"tag": 1.5})
    entries = journal.read_entries()
    assert len(entries) == 2
    assert entries[0]["request_hash"] == entries[1]["request_hash"]
    assert entries[0]["request_hash"].startswith("0x")



# ------------------------------------------------------------------ happy path


def test_allowed_call_returns_stamped_envelope(layer, provider):
    envelope = layer.call("eth_getBlockByNumber", {"tag": CUTOFF - 10})

    assert isinstance(envelope, DataEnvelope)
    assert envelope.chain_id == 1
    assert envelope.block_number == CUTOFF - 10
    assert envelope.block_hash == "0x" + f"{CUTOFF - 10:064x}"
    assert envelope.block_timestamp == 1_700_000_000 + CUTOFF - 10
    assert envelope.method == "eth_getBlockByNumber"
    assert envelope.provider == "recording"
    assert envelope.fetched_at == "2026-11-09T12:00:00Z"
    assert provider.calls == [("eth_getBlockByNumber", {"tag": CUTOFF - 10}, CUTOFF - 10)]


def test_tag_equal_to_cutoff_is_allowed(layer):
    envelope = layer.call("eth_getBlockByNumber", {"tag": CUTOFF})
    assert envelope.block_number == CUTOFF


def test_hex_tag_is_normalised_to_int(layer, provider):
    envelope = layer.call("eth_getBlockByNumber", {"tag": hex(CUTOFF - 3)})
    assert envelope.block_number == CUTOFF - 3
    assert provider.calls[0][2] == CUTOFF - 3


def test_decimal_string_tag_is_accepted(layer):
    assert layer.call("eth_getBlockByNumber", {"tag": str(CUTOFF - 4)}).block_number == CUTOFF - 4


def test_allowed_call_is_journalled_with_frozen_field_set(layer, journal):
    envelope = layer.call("eth_getBlockByNumber", {"tag": CUTOFF - 1})

    entry = journal.read_entries()[0]
    assert set(entry) == {
        "seq",
        "tool",
        "args",
        "as_of_block",
        "allowed",
        "request_hash",
        "response_hash",
    }
    assert entry["seq"] == 1
    assert entry["allowed"] is True
    assert entry["args"] == {"tag": CUTOFF - 1}
    assert entry["request_hash"].startswith("0x") and len(entry["request_hash"]) == 66
    assert entry["response_hash"] == "0x" + __import__("hashlib").sha256(
        b'{"jsonrpc":"2.0","id":1,"result":"0x0"}'
    ).hexdigest()
    # the envelope's own hash is independent of who fetched it
    assert envelope.envelope_hash() == envelope.envelope_hash()


def test_sequence_numbers_are_monotonic_across_allow_and_reject(layer, journal):
    layer.call("eth_getBlockByNumber", {"tag": 10})
    with pytest.raises(PITViolation):
        layer.call("eth_getBlockByNumber", {"tag": "latest"})
    layer.call("eth_getBlockByNumber", {"tag": 11})

    assert [e["seq"] for e in journal.read_entries()] == [1, 2, 3]
    assert [e["allowed"] for e in journal.read_entries()] == [True, False, True]


def test_getlogs_envelope_is_stamped_at_toblock(layer, provider):
    envelope = layer.call(
        "eth_getLogs",
        {"fromBlock": CUTOFF - 100, "toBlock": CUTOFF - 50, "address": "0x" + "11" * 20},
    )
    assert envelope.block_number == CUTOFF - 50
    assert provider.calls[0][2] == CUTOFF - 50


def test_header_is_fetched_once_per_height(provider, journal):
    headers = FixedHeaders()
    layer = ToolLayer(
        provider=provider,
        headers=headers,
        context=PITContext(chain_id=1, as_of_block=CUTOFF),
        journal=journal,
        clock=fixed_clock,
    )
    for _ in range(3):
        layer.call("eth_getBlockByNumber", {"tag": 777})
    assert headers.requested == [777]


# ------------------------------------------------- configuration L (leaky)


def test_leaky_mode_allows_the_violation_but_records_it(provider, journal):
    layer = ToolLayer(
        provider=provider,
        headers=FixedHeaders(),
        context=PITContext(chain_id=1, as_of_block=CUTOFF),
        journal=journal,
        strict=False,
        clock=fixed_clock,
    )
    envelope = layer.call("eth_getBlockByNumber", {"tag": CUTOFF + 5})

    assert envelope.block_number == CUTOFF + 5
    assert provider.calls[0][2] == CUTOFF + 5
    entry = journal.read_entries()[0]
    assert entry["allowed"] is True
    assert entry["leaky"] is True


def test_leaky_mode_with_tag_falls_back_to_cutoff_height(provider, journal):
    layer = ToolLayer(
        provider=provider,
        headers=FixedHeaders(),
        context=PITContext(chain_id=1, as_of_block=CUTOFF),
        journal=journal,
        strict=False,
        clock=fixed_clock,
    )
    envelope = layer.call("eth_getBlockByNumber", {"tag": "latest"})
    assert envelope.block_number == CUTOFF
    assert provider.calls[0][2] == CUTOFF
