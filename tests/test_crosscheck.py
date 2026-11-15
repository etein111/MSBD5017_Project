"""B5 cross-provider comparison: classification of differences."""

from data.crosscheck import compare_envelope, compare_logs, sample_indices

LOG = {
    "address": "0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640", "blockHash": "0x" + "ab" * 32,
    "blockNumber": "0x10", "data": "0x00", "logIndex": "0x1", "removed": False,
    "topics": ["0x" + "cd" * 32], "transactionHash": "0x" + "ef" * 32,
    "transactionIndex": "0x0",
}


def test_identical_logs_match():
    assert compare_logs([LOG], [dict(LOG)]) == ("match", [])


def test_hex_case_and_extra_fields_are_format_only():
    other = {**LOG, "blockHash": LOG["blockHash"].upper().replace("0X", "0x"),
             "blockTimestamp": "0x1"}
    status, details = compare_logs([LOG], [other])
    assert status == "format"
    assert any("hex case" in d for d in details)
    assert any("blockTimestamp" in d for d in details)


def test_changed_or_missing_log_is_a_value_difference():
    assert compare_logs([LOG], [{**LOG, "data": "0x01"}])[0] == "value"
    assert compare_logs([LOG], [])[0] == "value"


def _header(envelope):
    return lambda height: (envelope.block_hash, envelope.block_timestamp)


def test_state_call_comparison(envelope):
    envelope = envelope.model_copy(update={"response": "0x" + "ab" * 32})
    same = compare_envelope(0, envelope, lambda *a: envelope.response, _header(envelope),
                            log_page=10)
    assert same.status == "match"
    upper = "0x" + envelope.response[2:].upper()
    assert compare_envelope(0, envelope, lambda *a: upper, _header(envelope),
                            log_page=10).status == "format"
    assert compare_envelope(0, envelope, lambda *a: "0x" + "00" * 32, _header(envelope),
                            log_page=10).status == "value"


def test_header_mismatch_and_provider_failure(envelope):
    wrong = compare_envelope(0, envelope, lambda *a: envelope.response,
                             lambda h: ("0x" + "00" * 32, envelope.block_timestamp), log_page=10)
    assert wrong.status == "value"

    def fail(*args):
        raise TimeoutError("slow")

    assert compare_envelope(0, envelope, fail, _header(envelope), log_page=10).status == (
        "unavailable"
    )


def test_log_page_is_split_for_the_second_provider(envelope):
    height = envelope.block_number
    page = envelope.model_copy(update={
        "method": "eth_getLogs",
        "params": {
            "address": LOG["address"], "fromBlock": hex(height - 24), "toBlock": hex(height),
        },
        "response": [],
    })
    calls = []

    def call(method, params, sub_height):
        calls.append((params["fromBlock"], params["toBlock"], sub_height))
        return []

    assert compare_envelope(0, page, call, _header(page), log_page=10).status == "match"
    assert calls == [
        (hex(height - 24), hex(height - 15), height - 15),
        (hex(height - 14), hex(height - 5), height - 5),
        (hex(height - 4), hex(height), height),
    ]


def test_sample_is_deterministic_and_balanced():
    picks = sample_indices(100, 400, 10, seed=1)
    assert picks == sample_indices(100, 400, 10, seed=1)
    assert sum(p < 100 for p in picks) == 5
    assert len(set(picks)) == 10
