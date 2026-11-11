"""Track B's ABI decoding and sample integrity checks."""

from decimal import Decimal

import pytest

from data.fetcher import AAVE_POOL, EVENT_TOPICS, LIQUIDITY, RESERVE, SLOT0
from data.quality import POOLS, decode_inputs


def abi(*values):
    return "0x" + "".join(f"{value % (1 << 256):064x}" for value in values)


@pytest.mark.parametrize(("asset", "deltas"), [("WETH", (2, -10**18)), ("WBTC", (-10**8, 2))])
def test_decodes_buy_direction_and_pinned_samples(envelope, asset, deltas):
    pool = POOLS[asset]
    height = envelope.block_number
    tag = hex(height)
    reserve = RESERVE + pool.base_address[2:].zfill(64)
    calls = [
        envelope.model_copy(update={
            "params": {"to": to, "data": data, "tag": tag}, "response": response,
        })
        for to, data, response in (
            (pool.address, SLOT0, abi(1 << 96, 0, 0, 0, 0, 0, 1)),
            (pool.address, LIQUIDITY, abi(100)),
            (AAVE_POOL, reserve, abi(0, 0, 0, 0, 10**25, *([0] * 10))),
        )
    ]
    common = {
        "address": pool.address, "blockHash": envelope.block_hash, "blockNumber": tag,
        "removed": False,
    }
    swap = {
        **common, "logIndex": "0x0", "topics": [EVENT_TOPICS[0], abi(1), abi(2)],
        "data": abi(*deltas, 1 << 96, 100, 0),
    }
    burn = {
        **common, "logIndex": "0x1", "topics": [EVENT_TOPICS[2], abi(1), abi(-10), abi(10)],
        "data": abi(7, 1, 2),
    }
    page = envelope.model_copy(update={
        "method": "eth_getLogs",
        "params": {"address": pool.address, "fromBlock": tag, "toBlock": tag},
        "response": [swap, burn],
    })

    result = decode_inputs([page, *calls], asset)
    assert result.swaps[0].side == "buy"
    assert result.swaps[0].amount_base == Decimal(1)
    assert result.snapshots[0].base_is_token0 == pool.base_is_token0
    assert result.borrow_rates == {height: 10**25}
    assert result.liquidity_changes[0].liquidity_delta == -7
    with pytest.raises(ValueError, match="duplicate log"):
        decode_inputs([page, page, *calls], asset)
    with pytest.raises(ValueError, match="incomplete state"):
        decode_inputs([page, *calls[:-1]], asset)
