// SPDX-License-Identifier: MIT
// GENERATED FILE -- do not edit. Regenerate with:
//   python scripts/gen_signal_id_vectors.py
//
// The vectors come from schemas.canon.signal_id, the reference implementation
// for the packed encoding the contract must reproduce byte for byte.
pragma solidity ^0.8.26;

library SignalIdVectors {
    struct Vector {
        string asset;
        uint8 directionCode;
        uint256 entryBlock;
        bytes32 planHash;
        bytes32 datasetRoot;
        bytes32 expected;
    }

    function count() internal pure returns (uint256) { return 5; }

    function all() internal pure returns (Vector[] memory out) {
        out = new Vector[](5);
        out[0] = Vector({
            asset: "WETH",
            directionCode: 1,
            entryBlock: 23100012,
            planHash: 0x3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c,
            datasetRoot: 0xd7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7,
            expected: 0x8fe8bda11e397ec1e62fa73cf7e51b4646e29aa7e3d50cde8497d6db9224bc02
        });
        out[1] = Vector({
            asset: "WETH",
            directionCode: 2,
            entryBlock: 23100012,
            planHash: 0x3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c,
            datasetRoot: 0xd7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7,
            expected: 0x9e001b237743d59823866724c27139b61f98e850c7faeea1fcf31ca7ab3e7f8d
        });
        out[2] = Vector({
            asset: "WBTC",
            directionCode: 1,
            entryBlock: 0,
            planHash: 0x3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c,
            datasetRoot: 0xd7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7,
            expected: 0x76d5c711c48fc7282e002a4559ad94069332437cdf46097b0558056040a8d709
        });
        out[3] = Vector({
            asset: "ETH",
            directionCode: 0,
            entryBlock: 4294967296,
            planHash: 0x3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c,
            datasetRoot: 0xd7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7,
            expected: 0xdf0e54dfbe8b786cbcfed74f95f4619e956f20f7d291f47fede55fc4c6091a87
        });
        out[4] = Vector({
            asset: "1234567890abcdef",
            directionCode: 2,
            entryBlock: 18223165,
            planHash: 0x3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c,
            datasetRoot: 0xd7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7d7,
            expected: 0x9f49c4118681def026b3b540e44f456f9eb6d0610cd8428835ab47d1c6dcec07
        });
    }
}
