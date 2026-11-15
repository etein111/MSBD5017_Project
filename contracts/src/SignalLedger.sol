// SPDX-License-Identifier: MIT
pragma solidity ^0.8.26;

/// @title SignalLedger
/// @notice Timestamps the identifying hashes of one research signal, so a third
///         party can later check *when* the operator's declared inputs existed.
/// @dev What this contract proves: the four hashes and the block references were
///      in a block at a known height and time. What it does **not** prove: that
///      the data was used, that the reasoning is sound, that the model weights do
///      not contain the future. Those limits are stated in `docs/trust_model.md`
///      and are part of the deliverable, not a disclaimer bolted on afterwards.
///
///      Design notes (plan.md §C.5, ADR-1):
///      * **one atomic commit**, not a three-transaction state machine. All
///        artifacts are produced by one operator off-chain, so splitting them
///        across transactions adds gas and failure modes without adding any
///        verifiable ordering that the block references do not already give;
///      * **the signal id is not re-derived here.** The frozen ABI carries no
///        `asset` or `direction`, and both are inputs to
///        `keccak256(abi.encodePacked(planHash, datasetRoot, keccak256(asset),
///        direction, entryBlock))`. Rather than widen the ABI, the *verifier*
///        re-derives the id from the commitment's own fields and rejects a
///        mismatch (L3, `l3.signal_id_derivation`). `deriveSignalId` below is the
///        on-chain reference for that comparison.
contract SignalLedger {
    enum Status {
        NONE,
        COMMITTED,
        SETTLED
    }

    struct Commitment {
        bytes32 datasetRoot;
        bytes32 planHash;
        bytes32 signalHash;
        bytes32 codeHash;
        bytes32 dataCutoffBlockHash;
        uint64 dataChainId;
        uint64 dataCutoffBlock;
        uint64 entryBlock;
        uint64 horizonEndBlock;
        uint64 committedAtBlock;
        uint32 trialIndex;
        Status status;
    }

    /// @notice Shortest admissible `horizonEndBlock - entryBlock`, in blocks.
    uint64 public immutable minHorizon;
    /// @notice Longest admissible horizon, in blocks.
    uint64 public immutable maxHorizon;
    /// @notice Live mode additionally requires the commitment to land no later
    ///         than the entry block. Replay mode cannot require that: a replay run
    ///         is committed after the fact by construction, and the honest claim
    ///         there is the weaker `commit < horizonEndBlock`. Deploy two
    ///         instances if both modes are needed on one chain.
    bool public immutable requireCommitBeforeEntry;

    mapping(bytes32 => Commitment) private _commitments;
    mapping(bytes32 => address) private _agents;
    mapping(address => uint32) private _trialCount;
    mapping(bytes32 => bool) private _usedSignalId;
    mapping(bytes32 => bool) private _usedTrialHash;

    event SignalCommitted(
        bytes32 indexed signalId,
        address indexed agent,
        bytes32 datasetRoot,
        bytes32 planHash,
        bytes32 signalHash,
        bytes32 codeHash,
        uint64 dataChainId,
        uint64 dataCutoffBlock,
        bytes32 dataCutoffBlockHash,
        uint64 entryBlock,
        uint64 horizonEndBlock,
        uint32 trialIndex,
        string manifestURI
    );

    event SignalSettled(bytes32 indexed signalId, bytes32 outcomeHash, int8 realizedDirection);

    event TrialCommitted(address indexed agent, bytes32 indexed trialHash, uint32 trialIndex);

    constructor(uint64 minHorizon_, uint64 maxHorizon_, bool requireCommitBeforeEntry_) {
        require(minHorizon_ > 0, "MIN_HORIZON_ZERO");
        require(minHorizon_ <= maxHorizon_, "HORIZON_RANGE_INVERTED");
        minHorizon = minHorizon_;
        maxHorizon = maxHorizon_;
        requireCommitBeforeEntry = requireCommitBeforeEntry_;
    }

    // ------------------------------------------------------------------ write

    /// @notice Commit one signal's identifying hashes and its block references.
    /// @return trialIndex The agent's trial counter *after* this call. The counter
    ///         is the auditable `N` for trial-count deflation (plan.md §D.4), which
    ///         is why every commitment increments it: a trial that produced no
    ///         signal is exactly what an operator would otherwise omit.
    function commitSignal(
        bytes32 signalId,
        bytes32 datasetRoot,
        bytes32 planHash,
        bytes32 signalHash,
        bytes32 codeHash,
        uint64 dataChainId,
        uint64 dataCutoffBlock,
        bytes32 dataCutoffBlockHash,
        uint64 entryBlock,
        uint64 horizonEndBlock,
        string calldata manifestURI
    ) external returns (uint32 trialIndex) {
        require(signalId != bytes32(0), "ZERO_SIGNAL_ID");
        require(!_usedSignalId[signalId], "SIGNAL_ID_REUSED");
        require(datasetRoot != bytes32(0), "ZERO_DATASET_ROOT");
        require(planHash != bytes32(0), "ZERO_PLAN_HASH");
        require(signalHash != bytes32(0), "ZERO_SIGNAL_HASH");
        require(codeHash != bytes32(0), "ZERO_CODE_HASH");
        require(dataCutoffBlockHash != bytes32(0), "ZERO_CUTOFF_HASH");
        require(dataChainId != 0, "ZERO_CHAIN_ID");
        require(dataCutoffBlock < entryBlock, "CUTOFF_NOT_BEFORE_ENTRY");
        require(entryBlock < horizonEndBlock, "ENTRY_NOT_BEFORE_HORIZON_END");

        uint64 horizon = horizonEndBlock - entryBlock;
        require(horizon >= minHorizon && horizon <= maxHorizon, "HORIZON_OUT_OF_BOUNDS");
        require(block.number < horizonEndBlock, "COMMITTED_AFTER_HORIZON_END");
        if (requireCommitBeforeEntry) {
            require(block.number <= entryBlock, "COMMITTED_AFTER_ENTRY");
        }

        trialIndex = _nextTrial(msg.sender);

        _commitments[signalId] = Commitment({
            datasetRoot: datasetRoot,
            planHash: planHash,
            signalHash: signalHash,
            codeHash: codeHash,
            dataCutoffBlockHash: dataCutoffBlockHash,
            dataChainId: dataChainId,
            dataCutoffBlock: dataCutoffBlock,
            entryBlock: entryBlock,
            horizonEndBlock: horizonEndBlock,
            committedAtBlock: uint64(block.number),
            trialIndex: trialIndex,
            status: Status.COMMITTED
        });
        _agents[signalId] = msg.sender;
        _usedSignalId[signalId] = true;

        emit SignalCommitted(
            signalId,
            msg.sender,
            datasetRoot,
            planHash,
            signalHash,
            codeHash,
            dataChainId,
            dataCutoffBlock,
            dataCutoffBlockHash,
            entryBlock,
            horizonEndBlock,
            trialIndex,
            manifestURI
        );
    }

    /// @notice Record a trial that produced no committed signal.
    /// @dev Exposed separately so that "we tried 40 configurations and kept one"
    ///      is representable on-chain; otherwise `trialIndex` would count only the
    ///      successes and deflation would be trivially defeatable.
    function commitTrial(bytes32 trialHash) external returns (uint32 trialIndex) {
        require(trialHash != bytes32(0), "ZERO_TRIAL_HASH");
        require(!_usedTrialHash[trialHash], "TRIAL_HASH_REUSED");
        _usedTrialHash[trialHash] = true;
        trialIndex = _nextTrial(msg.sender);
        emit TrialCommitted(msg.sender, trialHash, trialIndex);
    }

    /// @notice Attach the realised outcome to a commitment, once, after the horizon.
    /// @dev Restricted to the committing agent. Settlement is irreversible and the
    ///      outcome hash is self-reported; letting anyone write it would let a third
    ///      party permanently mislabel someone else's signal, which is a griefing
    ///      vector with no upside for the verifier (it reads the outcome from public
    ///      price history anyway, not from this field).
    function settle(bytes32 signalId, bytes32 outcomeHash, int8 realizedDirection) external {
        Commitment storage commitment = _commitments[signalId];
        require(commitment.status == Status.COMMITTED, "NOT_COMMITTED");
        require(msg.sender == _agents[signalId], "NOT_AGENT");
        require(block.number > commitment.horizonEndBlock, "HORIZON_NOT_OVER");
        require(outcomeHash != bytes32(0), "ZERO_OUTCOME_HASH");
        require(realizedDirection >= -1 && realizedDirection <= 1, "BAD_DIRECTION");

        commitment.status = Status.SETTLED;
        emit SignalSettled(signalId, outcomeHash, realizedDirection);
    }

    // ------------------------------------------------------------------- read

    function getCommitment(bytes32 signalId) external view returns (Commitment memory) {
        return _commitments[signalId];
    }

    function getTrialCount(address agent) external view returns (uint32) {
        return _trialCount[agent];
    }

    function isSignalIdUsed(bytes32 signalId) external view returns (bool) {
        return _usedSignalId[signalId];
    }

    /// @notice The primary key of a signal, exactly as derived off-chain.
    /// @dev `abi.encodePacked`, **not** `abi.encode`: the `uint8` direction
    ///      contributes one byte, so the preimage is 32 + 32 + 32 + 1 + 32 = 129
    ///      bytes. `abi.encode` would pad the direction to a whole word and produce
    ///      a different digest — that single difference is the F1 interface issue
    ///      recorded in `docs/impl_log.md`, and `schemas.canon.signal_id` is the
    ///      reference implementation this must match byte for byte.
    function deriveSignalId(
        bytes32 planHash,
        bytes32 datasetRoot,
        string calldata asset,
        uint8 direction,
        uint256 entryBlock
    ) public pure returns (bytes32) {
        return
            keccak256(
                abi.encodePacked(planHash, datasetRoot, keccak256(bytes(asset)), direction, entryBlock)
            );
    }

    // --------------------------------------------------------------- internal

    function _nextTrial(address agent) private returns (uint32) {
        uint32 next = _trialCount[agent] + 1;
        _trialCount[agent] = next;
        return next;
    }
}
