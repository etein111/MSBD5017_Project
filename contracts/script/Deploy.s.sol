// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

import {Script} from "forge-std/Script.sol";
import {console2} from "forge-std/console2.sol";

import {SignalLedger} from "../src/SignalLedger.sol";

/// @title Deploy SignalLedger to a testnet
/// @notice C3. Reads everything from the environment so the command itself is
///         reproducible and no key is ever committed:
///
///             export PRIVATE_KEY=0x...          # funded Sepolia key, never commit
///             export MIN_HORIZON=100
///             export MAX_HORIZON=216000
///             export LIVE_MODE=false            # true for the live ledger
///             forge script script/Deploy.s.sol \
///                 --rpc-url $SEPOLIA_RPC_URL --broadcast --verify -vv
///
///         Two deployments are expected, not one:
///         * `LIVE_MODE=false` for the replay experiments (I2), where a commitment
///           necessarily lands after the entry block;
///         * `LIVE_MODE=true` for the two-week live window (I3), where the claim is
///           the stronger "committed no later than entry".
///         Mixing them in one contract would force every replay signal to fail the
///         live check, or weaken the live claim to the replay one.
contract Deploy is Script {
    function run() external returns (SignalLedger ledger) {
        uint64 minHorizon = uint64(vm.envOr("MIN_HORIZON", uint256(100)));
        uint64 maxHorizon = uint64(vm.envOr("MAX_HORIZON", uint256(216_000)));
        bool liveMode = vm.envOr("LIVE_MODE", false);
        uint256 deployerKey = vm.envUint("PRIVATE_KEY");

        vm.startBroadcast(deployerKey);
        ledger = new SignalLedger(minHorizon, maxHorizon, liveMode);
        vm.stopBroadcast();

        console2.log("SignalLedger", address(ledger));
        console2.log("minHorizon", minHorizon);
        console2.log("maxHorizon", maxHorizon);
        console2.log("requireCommitBeforeEntry", liveMode);
        console2.log("deployer", vm.addr(deployerKey));
        console2.log("block", block.number);
    }
}
