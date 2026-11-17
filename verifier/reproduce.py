"""C7 — the clean-room reproduction harness.

The claim under test is *third-party* verification, so the harness is built to be
run by someone who does not have the operator's machine, wallet or database. Its
whole input is:

    a bundle directory        (manifest + envelopes + plan + signal + table)
    a chain recording  *or*   two RPC URLs
    the contract address and the block it was deployed at

and its whole output is a report per signal plus a summary. There is no import of
any operator-side runner, no write outside ``--out``, and no network unless RPC
URLs are given.

``docs/reproduction.md`` is the one-page instruction sheet a teammate follows;
this module is what that sheet invokes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .chain import ChainReader, JsonRpcChain
from .errors import MissingArtifact
from .indexer import EventIndexer, ScanResult
from .report import aggregate, render_report
from .store import Bundle
from .types import Commitment, VerificationReport
from .verify import VerifyConfig, verify

__all__ = ["ReproductionResult", "live_readers", "reproduce", "reproduce_commitments"]


@dataclass
class ReproductionResult:
    reports: list[VerificationReport]
    scan: ScanResult
    bundle_root: Path
    source: str

    @property
    def summary(self) -> dict[str, Any]:
        data = aggregate(self.reports)
        data["bundle_root"] = str(self.bundle_root)
        data["chain_source"] = self.source
        data["scanned"] = {
            "from_block": self.scan.from_block,
            "to_block": self.scan.to_block,
            "logs_seen": self.scan.logs_seen,
            "commitments": len(self.scan.commitments),
            "duplicates": self.scan.duplicates,
        }
        return data

    def render(self) -> str:
        return "\n\n".join(render_report(report) for report in self.reports)


def reproduce_commitments(
    *,
    bundle_root: Path | str,
    commitments: list[Commitment],
    settlement: ChainReader,
    data: ChainReader,
    independent: ChainReader,
    finality_depth: int = 64,
    max_envelopes: int = 0,
    source: str = "",
) -> ReproductionResult:
    """Verify a known set of commitments against the bundles under ``bundle_root``."""
    root = Path(bundle_root)
    if not root.is_dir():
        raise MissingArtifact("bundle root", str(root))
    config = VerifyConfig(finality_depth=finality_depth, max_envelopes=max_envelopes)
    cache: dict = {}
    reports = [
        verify(
            commitment,
            bundle=_bundle_for(root, commitment),
            settlement=settlement,
            data=data,
            independent=independent,
            config=config,
            cache=cache,
        )
        for commitment in commitments
    ]
    scan = ScanResult(
        commitments=tuple(commitments),
        from_block=min((c.committed_at_block for c in commitments), default=0),
        to_block=max((c.committed_at_block for c in commitments), default=0),
        logs_seen=len(commitments),
        duplicates=0,
    )
    return ReproductionResult(reports=reports, scan=scan, bundle_root=root, source=source)


def reproduce(
    *,
    bundle_root: Path | str,
    settlement: ChainReader,
    data: ChainReader,
    independent: ChainReader,
    address: str,
    deploy_block: int,
    to_block: int,
    finality_depth: int = 64,
    max_envelopes: int = 0,
    source: str = "",
) -> ReproductionResult:
    """Index the ledger from ``deploy_block`` and verify every signal it holds.

    ``bundle_root`` is either one bundle (``manifest.json`` at its top) or a
    directory of bundles named by ``signal_id``. The second layout is what a
    published dataset looks like when it carries dozens of signals.
    """
    root = Path(bundle_root)
    if not root.is_dir():
        raise MissingArtifact("bundle root", str(root))
    indexer = EventIndexer(settlement, address, from_block=deploy_block)
    scan = indexer.scan(to_block)
    result = reproduce_commitments(
        bundle_root=root,
        commitments=list(scan.commitments),
        settlement=settlement,
        data=data,
        independent=independent,
        finality_depth=finality_depth,
        max_envelopes=max_envelopes,
        source=source,
    )
    result.scan = scan
    return result


def _bundle_for(root: Path, commitment: Commitment) -> Bundle:
    single = root / "manifest.json"
    if single.is_file():
        return Bundle.open(root)
    nested = root / commitment.signal_id
    if nested.is_dir():
        return Bundle.open(nested)
    # A publication may keep the operator's run-directory names; ``bundle-index.json``
    # then maps the committed ``signal_id`` to the directory. Paths are resolved
    # inside the published root so the index cannot point outside it.
    index_path = root / "bundle-index.json"
    if index_path.is_file():
        index = json.loads(index_path.read_text("utf-8"))
        relative = index.get(commitment.signal_id)
        if isinstance(relative, str):
            target = (root / relative).resolve()
            if target.is_relative_to(root.resolve()) and target.is_dir():
                return Bundle.open(target)
    raise MissingArtifact(f"bundle for {commitment.signal_id}", str(nested))


def live_readers(
    *,
    data_url_a: str,
    data_url_b: str | None = None,
    settlement_url: str | None = None,
    data_chain_id: int = 1,
    settlement_chain_id: int = 11_155_111,
    page_size: int = 2_000,
) -> tuple[ChainReader, ChainReader, ChainReader]:
    """The C7 configuration: two *different* data providers plus the settlement node."""
    data_a = JsonRpcChain(data_url_a, chain_id=data_chain_id, name="data-a", page_size=page_size)
    data_b = JsonRpcChain(
        data_url_b or data_url_a,
        chain_id=data_chain_id,
        name="data-b" if data_url_b else "data-a",
        page_size=page_size,
    )
    settlement = JsonRpcChain(
        settlement_url or data_url_a,
        chain_id=settlement_chain_id,
        name="settlement",
        page_size=page_size,
    )
    return data_a, data_b, settlement
