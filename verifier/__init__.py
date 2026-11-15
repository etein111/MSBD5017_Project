"""Track C: the four-level verifier and the reproduction harness.

Public surface (the only names other tracks should import):

    from verifier import (
        Commitment, EventIndexer, VerificationReport,
        open_bundle, verify, VerifyConfig,
    )

C-line constraint (plan.md §E.3): the verifier **imports** Track A's
``agent.executor.execute`` and never re-implements it. A second implementation in
another language would introduce exactly the canonicalisation and numeric-format
divergence that L2 is supposed to rule out.
"""

from .chain import (
    ChainError,
    ChainReader,
    ChainRecording,
    DataUnavailable,
    JsonRpcChain,
    ProviderError,
    RecordedChain,
)
from .commitment import (
    SIGNAL_COMMITTED_TOPIC0,
    commit_signal_calldata,
    decode_commit_signal_log,
    signal_hash,
)
from .errors import DESCRIPTION, LEVEL_OF, FailureCode, MissingArtifact, VerifierError
from .indexer import EventIndexer, ScanResult, load_events, save_events
from .ledger import ChainCommit, LedgerSubmitter, build_chain_commit
from .report import aggregate, render_report, render_summary, write_json, write_jsonl
from .store import Bundle, DirectoryStore, HttpStore, MemoryStore, open_bundle
from .types import (
    DEFAULT_FINALITY_DEPTH,
    BlockHeader,
    Check,
    Commitment,
    LevelResult,
    VerificationReport,
)
from .verify import VERIFIER_VERSION, VerifyConfig, verify, verify_many

__all__ = [
    "DEFAULT_FINALITY_DEPTH",
    "DESCRIPTION",
    "LEVEL_OF",
    "SIGNAL_COMMITTED_TOPIC0",
    "VERIFIER_VERSION",
    "BlockHeader",
    "Bundle",
    "ChainCommit",
    "ChainError",
    "ChainReader",
    "ChainRecording",
    "Check",
    "Commitment",
    "DataUnavailable",
    "DirectoryStore",
    "EventIndexer",
    "FailureCode",
    "HttpStore",
    "JsonRpcChain",
    "LedgerSubmitter",
    "LevelResult",
    "MemoryStore",
    "MissingArtifact",
    "ProviderError",
    "RecordedChain",
    "ScanResult",
    "VerificationReport",
    "VerifierError",
    "VerifyConfig",
    "aggregate",
    "build_chain_commit",
    "commit_signal_calldata",
    "decode_commit_signal_log",
    "load_events",
    "open_bundle",
    "render_report",
    "render_summary",
    "save_events",
    "signal_hash",
    "verify",
    "verify_many",
    "write_json",
    "write_jsonl",
]
