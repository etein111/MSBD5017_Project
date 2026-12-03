"""Generate the ``signal_id`` conformance vectors for the Solidity contract.

    python scripts/gen_signal_id_vectors.py

Why this file exists at all. ``signal_id`` is the one value that must be
**byte-identical** in Python and in Solidity, and it is derived with a packed
encoding where a single padded word would change the digest. A test that runs both
implementations on the same inputs is the only way to be sure, so the inputs and
the expected outputs are written here once and checked in. Two consumers:

* ``contracts/test/vectors/signal_id.json`` — read by
  ``tests/test_contract_vectors.py``, which asserts the file still matches
  ``schemas.canon.signal_id`` (so it cannot go stale);
* ``contracts/test/vectors/SignalIdVectors.sol`` — a generated Solidity library the
  Foundry test decodes as literals. Emitting Solidity instead of parsing JSON in
  the test keeps the test dependent on nothing but `forge-std`.

This closes the F1 interface item that ``docs/impl_log.md`` §6 lists as blocking
Track C: the encoding was frozen off-chain, and the contract must reproduce it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from schemas.canon import DIRECTION_CODES, signal_id  # noqa: E402  (after sys.path tweak)

#: Chosen to exercise the parts of the encoding that can go wrong: mixed case, a
#: 16-character asset (the schema's maximum), both non-HOLD directions, block 0,
#: and a block number above 2^32 so a silent downcast would show up.
CASES: list[tuple[str, str, int]] = [
    ("WETH", "BUY", 23_100_012),
    ("WETH", "SELL", 23_100_012),
    ("WBTC", "BUY", 0),
    ("ETH", "HOLD", 4_294_967_296),
    ("1234567890abcdef", "SELL", 18_223_165),
]

PLAN_HASH = "0x" + "3c" * 32
DATASET_ROOT = "0x" + "d7" * 32


def build() -> list[dict]:
    return [
        {
            "asset": asset,
            "direction": direction,
            "directionCode": DIRECTION_CODES[direction],
            "entryBlock": entry_block,
            "planHash": PLAN_HASH,
            "datasetRoot": DATASET_ROOT,
            "signalId": signal_id(
                plan_hash=PLAN_HASH,
                dataset_root_hash=DATASET_ROOT,
                asset=asset,
                direction=direction,
                entry_block=entry_block,
            ),
        }
        for asset, direction, entry_block in CASES
    ]


def render_solidity(vectors: list[dict]) -> str:
    lines = [
        "// SPDX-License-Identifier: MIT",
        "// GENERATED FILE -- do not edit. Regenerate with:",
        "//   python scripts/gen_signal_id_vectors.py",
        "//",
        "// The vectors come from schemas.canon.signal_id, the reference implementation",
        "// for the packed encoding the contract must reproduce byte for byte.",
        "pragma solidity ^0.8.26;",
        "",
        "library SignalIdVectors {",
        "    struct Vector {",
        "        string asset;",
        "        uint8 directionCode;",
        "        uint256 entryBlock;",
        "        bytes32 planHash;",
        "        bytes32 datasetRoot;",
        "        bytes32 expected;",
        "    }",
        "",
        f"    function count() internal pure returns (uint256) {{ return {len(vectors)}; }}",
        "",
        "    function all() internal pure returns (Vector[] memory out) {",
        f"        out = new Vector[]({len(vectors)});",
    ]
    for index, vector in enumerate(vectors):
        lines.extend(
            [
                f'        out[{index}] = Vector({{',
                f'            asset: "{vector["asset"]}",',
                f'            directionCode: {vector["directionCode"]},',
                f'            entryBlock: {vector["entryBlock"]},',
                f'            planHash: {vector["planHash"]},',
                f'            datasetRoot: {vector["datasetRoot"]},',
                f'            expected: {vector["signalId"]}',
                "        });",
            ]
        )
    lines.extend(["    }", "}", ""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", type=Path, default=Path("contracts/test/vectors/signal_id.json")
    )
    parser.add_argument(
        "--sol", type=Path, default=Path("contracts/test/vectors/SignalIdVectors.sol")
    )
    args = parser.parse_args(argv)
    vectors = build()
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(vectors, indent=2) + "\n", encoding="utf-8")
    args.sol.write_text(render_solidity(vectors), encoding="utf-8")
    print(f"wrote {len(vectors)} vectors to {args.json} and {args.sol}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
