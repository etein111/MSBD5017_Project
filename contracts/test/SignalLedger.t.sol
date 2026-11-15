// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {Test} from "forge-std/Test.sol";

import {SignalLedger} from "../src/SignalLedger.sol";
import {SignalIdVectors} from "./vectors/SignalIdVectors.sol";

/// @title SignalLedger unit + invariant tests (C1, C2)
/// @notice Run with `forge test -vv`. Every revert test asserts the *reason*
///         string, not merely that it reverted: a test that accepts any revert
///         keeps passing after the check it was written for is deleted.
contract SignalLedgerTest is Test {
    SignalLedger internal ledger;

    address internal agent = address(0xA11CE);
    address internal other = address(0xB0B);

    bytes32 internal constant DATASET_ROOT = keccak256("dataset-root");
    bytes32 internal constant PLAN_HASH = keccak256("plan-hash");
    bytes32 internal constant SIGNAL_HASH = keccak256("signal-hash");
    bytes32 internal constant CODE_HASH = keccak256("code-hash");
    bytes32 internal constant CUTOFF_HASH = keccak256("cutoff-block-hash");

    bytes32 internal constant SIGNAL_ID = keccak256("signal-1");
    bytes32 internal constant SIGNAL_ID_2 = keccak256("signal-2");

    uint64 internal constant CUTOFF = 900_000;
    uint64 internal constant ENTRY = 900_010;
    uint64 internal constant HORIZON = 7_200;
    uint64 internal constant HORIZON_END = ENTRY + HORIZON;

    function setUp() public {
        ledger = new SignalLedger(100, 216_000, false);
        // Commitments happen long after the data cutoff, but before the horizon ends.
        vm.roll(1_000);
    }

    // ------------------------------------------------------------- helpers

    function _commit(address who, bytes32 signalId) internal returns (uint32) {
        vm.prank(who);
        return
            ledger.commitSignal(
                signalId,
                DATASET_ROOT,
                PLAN_HASH,
                SIGNAL_HASH,
                CODE_HASH,
                1,
                CUTOFF,
                CUTOFF_HASH,
                ENTRY,
                HORIZON_END,
                "ipfs://bafy-demo"
            );
    }

    // --------------------------------------------------------------- commit

    function test_commit_stores_every_field() public {
        uint32 trialIndex = _commit(agent, SIGNAL_ID);
        assertEq(trialIndex, 1, "first trial index");

        SignalLedger.Commitment memory c = ledger.getCommitment(SIGNAL_ID);
        assertEq(c.datasetRoot, DATASET_ROOT);
        assertEq(c.planHash, PLAN_HASH);
        assertEq(c.signalHash, SIGNAL_HASH);
        assertEq(c.codeHash, CODE_HASH);
        assertEq(c.dataCutoffBlockHash, CUTOFF_HASH);
        assertEq(c.dataChainId, 1);
        assertEq(c.dataCutoffBlock, CUTOFF);
        assertEq(c.entryBlock, ENTRY);
        assertEq(c.horizonEndBlock, HORIZON_END);
        assertEq(c.committedAtBlock, 1_000);
        assertEq(c.trialIndex, 1);
        assertEq(uint8(c.status), uint8(SignalLedger.Status.COMMITTED));
        assertTrue(ledger.isSignalIdUsed(SIGNAL_ID));
        assertEq(ledger.getTrialCount(agent), 1);
    }

    function test_commit_emits_event() public {
        vm.expectEmit(true, true, false, true, address(ledger));
        emit SignalLedger.SignalCommitted(
            SIGNAL_ID,
            agent,
            DATASET_ROOT,
            PLAN_HASH,
            SIGNAL_HASH,
            CODE_HASH,
            1,
            CUTOFF,
            CUTOFF_HASH,
            ENTRY,
            HORIZON_END,
            1,
            "ipfs://bafy-demo"
        );
        _commit(agent, SIGNAL_ID);
    }

    function test_commit_rejects_reused_signal_id() public {
        _commit(agent, SIGNAL_ID);
        vm.startPrank(agent);
        vm.expectRevert(bytes("SIGNAL_ID_REUSED"));
        ledger.commitSignal(
            SIGNAL_ID,
            DATASET_ROOT,
            PLAN_HASH,
            SIGNAL_HASH,
            CODE_HASH,
            1,
            CUTOFF,
            CUTOFF_HASH,
            ENTRY,
            HORIZON_END,
            "again"
        );
        vm.stopPrank();
    }

    function test_commit_rejects_zero_hashes() public {
        vm.startPrank(agent);

        vm.expectRevert(bytes("ZERO_DATASET_ROOT"));
        ledger.commitSignal(
            SIGNAL_ID_2, bytes32(0), PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, HORIZON_END, "u"
        );

        vm.expectRevert(bytes("ZERO_PLAN_HASH"));
        ledger.commitSignal(
            SIGNAL_ID_2, DATASET_ROOT, bytes32(0), SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, HORIZON_END, "u"
        );

        vm.expectRevert(bytes("ZERO_CUTOFF_HASH"));
        ledger.commitSignal(
            SIGNAL_ID_2, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, bytes32(0), ENTRY, HORIZON_END, "u"
        );

        vm.stopPrank();
    }

    function test_commit_rejects_cutoff_not_before_entry() public {
        vm.startPrank(agent);
        vm.expectRevert(bytes("CUTOFF_NOT_BEFORE_ENTRY"));
        ledger.commitSignal(
            SIGNAL_ID_2, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, ENTRY, CUTOFF_HASH, ENTRY, HORIZON_END, "u"
        );
        vm.stopPrank();
    }

    function test_commit_rejects_entry_not_before_horizon_end() public {
        vm.startPrank(agent);
        vm.expectRevert(bytes("ENTRY_NOT_BEFORE_HORIZON_END"));
        ledger.commitSignal(
            SIGNAL_ID_2, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, HORIZON_END, HORIZON_END, "u"
        );
        vm.stopPrank();
    }

    function test_commit_rejects_horizon_out_of_bounds() public {
        vm.startPrank(agent);
        vm.expectRevert(bytes("HORIZON_OUT_OF_BOUNDS"));
        ledger.commitSignal(
            SIGNAL_ID_2, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, ENTRY + 50, "u"
        );
        vm.stopPrank();
    }

    function test_commit_rejects_after_horizon_end() public {
        vm.roll(HORIZON_END);
        vm.startPrank(agent);
        vm.expectRevert(bytes("COMMITTED_AFTER_HORIZON_END"));
        ledger.commitSignal(
            SIGNAL_ID_2, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, HORIZON_END, "u"
        );
        vm.stopPrank();
    }

    function testFuzz_horizon_bounds_hold(uint64 horizon) public {
        // The contract must accept exactly `[minHorizon, maxHorizon]` and nothing else,
        // while also requiring the commitment to precede the horizon end.
        horizon = uint64(bound(uint256(horizon), 0, 300_000));
        uint64 horizonEnd = ENTRY + horizon;

        vm.startPrank(agent);
        if (horizon < 100 || horizon > 216_000 || 1_000 >= horizonEnd) {
            vm.expectRevert();
            ledger.commitSignal(
                SIGNAL_ID, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, horizonEnd, "u"
            );
        } else {
            ledger.commitSignal(
                SIGNAL_ID, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, horizonEnd, "u"
            );
            assertEq(ledger.getCommitment(SIGNAL_ID).horizonEndBlock, horizonEnd);
        }
        vm.stopPrank();
    }

    // ---------------------------------------------------------------- live

    function test_live_mode_rejects_commit_after_entry() public {
        SignalLedger live = new SignalLedger(100, 216_000, true);
        vm.roll(ENTRY + 1);
        vm.startPrank(agent);
        vm.expectRevert(bytes("COMMITTED_AFTER_ENTRY"));
        live.commitSignal(
            SIGNAL_ID, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, HORIZON_END, "u"
        );
        vm.stopPrank();
    }

    function test_live_mode_accepts_commit_at_entry() public {
        SignalLedger live = new SignalLedger(100, 216_000, true);
        vm.roll(ENTRY);
        vm.startPrank(agent);
        live.commitSignal(
            SIGNAL_ID, DATASET_ROOT, PLAN_HASH, SIGNAL_HASH, CODE_HASH, 1, CUTOFF, CUTOFF_HASH, ENTRY, HORIZON_END, "u"
        );
        vm.stopPrank();
        assertEq(live.getCommitment(SIGNAL_ID).entryBlock, ENTRY);
    }

    // --------------------------------------------------------------- settle

    function test_settle_only_after_horizon() public {
        _commit(agent, SIGNAL_ID);
        vm.startPrank(agent);
        vm.expectRevert(bytes("HORIZON_NOT_OVER"));
        ledger.settle(SIGNAL_ID, keccak256("outcome"), 1);
        vm.stopPrank();
    }

    function test_settle_only_by_agent() public {
        _commit(agent, SIGNAL_ID);
        vm.roll(HORIZON_END + 1);
        vm.startPrank(other);
        vm.expectRevert(bytes("NOT_AGENT"));
        ledger.settle(SIGNAL_ID, keccak256("outcome"), 1);
        vm.stopPrank();
    }

    function test_settle_twice_reverts() public {
        _commit(agent, SIGNAL_ID);
        vm.roll(HORIZON_END + 1);
        vm.startPrank(agent);
        ledger.settle(SIGNAL_ID, keccak256("outcome"), 1);
        assertEq(uint8(ledger.getCommitment(SIGNAL_ID).status), uint8(SignalLedger.Status.SETTLED));
        vm.expectRevert(bytes("NOT_COMMITTED"));
        ledger.settle(SIGNAL_ID, keccak256("outcome"), 1);
        vm.stopPrank();
    }

    function test_settle_rejects_bad_direction() public {
        _commit(agent, SIGNAL_ID);
        vm.roll(HORIZON_END + 1);
        vm.startPrank(agent);
        vm.expectRevert(bytes("BAD_DIRECTION"));
        ledger.settle(SIGNAL_ID, keccak256("outcome"), 2);
        vm.stopPrank();
    }

    // --------------------------------------------------------------- trials

    function test_trial_counter_counts_commits_and_trials() public {
        _commit(agent, SIGNAL_ID);
        assertEq(ledger.getTrialCount(agent), 1);

        vm.prank(agent);
        assertEq(ledger.commitTrial(keccak256("trial-2")), 2);
        vm.prank(agent);
        assertEq(ledger.commitTrial(keccak256("trial-3")), 3);
        assertEq(ledger.getTrialCount(agent), 3);
    }

    function test_trial_counter_is_per_agent() public {
        _commit(agent, SIGNAL_ID);
        _commit(other, SIGNAL_ID_2);
        assertEq(ledger.getTrialCount(agent), 1);
        assertEq(ledger.getTrialCount(other), 1);
    }

    function test_trial_hash_cannot_repeat() public {
        vm.startPrank(agent);
        ledger.commitTrial(keccak256("trial-1"));
        vm.expectRevert(bytes("TRIAL_HASH_REUSED"));
        ledger.commitTrial(keccak256("trial-1"));
        vm.stopPrank();
    }

    // -------------------------------------------------------------- vectors

    /// @notice The F1 conformance check: Solidity must reproduce the off-chain key.
    /// @dev The expected values come from `schemas.canon.signal_id` via
    ///      `scripts/gen_signal_id_vectors.py`. If this fails, the contract and the
    ///      verifier disagree about every signal id in the system.
    function test_derive_signal_id_matches_python_vectors() public view {
        SignalIdVectors.Vector[] memory vectors = SignalIdVectors.all();
        for (uint256 i = 0; i < vectors.length; i++) {
            bytes32 derived = ledger.deriveSignalId(
                vectors[i].planHash,
                vectors[i].datasetRoot,
                vectors[i].asset,
                vectors[i].directionCode,
                vectors[i].entryBlock
            );
            assertEq(derived, vectors[i].expected, "signal id vector mismatch");
        }
    }

    /// @notice Guard against the classic mistake: `abi.encode` instead of
    ///         `abi.encodePacked`. The two differ precisely because the direction
    ///         is one byte in the packed form.
    function test_packed_encoding_differs_from_abi_encode() public view {
        bytes32 packed = ledger.deriveSignalId(PLAN_HASH, DATASET_ROOT, "WETH", 1, 23_100_012);
        bytes32 unpadded = keccak256(
            abi.encode(PLAN_HASH, DATASET_ROOT, keccak256(bytes("WETH")), uint8(1), uint256(23_100_012))
        );
        assertTrue(packed != unpadded, "packed and non-packed must differ; if equal the test is wrong");
    }
}

/// @title Invariant handler
/// @notice Drives random commit/trial sequences. Reverts are expected (the contract
///         must reject most random arguments), so the handler records only successes
///         and the invariant compares the chain against that count.
contract LedgerHandler is Test {
    SignalLedger public immutable ledger;
    uint32 public successes;

    bytes32 internal constant DATASET_ROOT = keccak256("dataset-root");
    bytes32 internal constant PLAN_HASH = keccak256("plan-hash");
    bytes32 internal constant SIGNAL_HASH = keccak256("signal-hash");
    bytes32 internal constant CODE_HASH = keccak256("code-hash");
    bytes32 internal constant CUTOFF_HASH = keccak256("cutoff-block-hash");

    uint64 internal constant CUTOFF = 900_000;
    uint64 internal constant ENTRY = 900_010;
    uint64 internal constant HORIZON_END = ENTRY + 7_200;

    bytes32[] public issued;

    constructor(SignalLedger ledger_) {
        ledger = ledger_;
    }

    function commitSignal(uint256 seed) public {
        bytes32 signalId = keccak256(abi.encode(seed, successes));
        try
            ledger.commitSignal(
                signalId,
                DATASET_ROOT,
                PLAN_HASH,
                SIGNAL_HASH,
                CODE_HASH,
                1,
                CUTOFF,
                CUTOFF_HASH,
                ENTRY,
                HORIZON_END,
                "u"
            )
        returns (uint32) {
            successes += 1;
            issued.push(signalId);
        } catch {}
    }

    function commitTrial(uint256 seed) public {
        try ledger.commitTrial(keccak256(abi.encode("trial", seed, successes))) returns (uint32) {
            successes += 1;
        } catch {}
    }

    function issuedCount() external view returns (uint256) {
        return issued.length;
    }
}

contract SignalLedgerInvariantTest is Test {
    SignalLedger internal ledger;
    LedgerHandler internal handler;

    function setUp() public {
        vm.roll(1_000);
        ledger = new SignalLedger(100, 216_000, false);
        handler = new LedgerHandler(ledger);
        targetContract(address(handler));
    }

    /// @notice The trial counter must equal the number of accepted writes, so the
    ///         on-chain `N` used for deflation cannot silently under-count.
    function invariant_trialCounterMatchesAcceptedWrites() public view {
        assertEq(ledger.getTrialCount(address(handler)), handler.successes());
    }

    /// @notice Every issued id must be recorded exactly once and never overwritten.
    function invariant_signalIdsAreUniqueAndCommitted() public view {
        uint256 issued = handler.issuedCount();
        for (uint256 i = 0; i < issued; i++) {
            assertTrue(ledger.isSignalIdUsed(handler.issued(i)));
            assertEq(ledger.getCommitment(handler.issued(i)).planHash, keccak256("plan-hash"));
        }
    }
}
