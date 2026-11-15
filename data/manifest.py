"""Build a versioned DatasetManifest over verified CAS entries."""

from __future__ import annotations

from collections.abc import Iterable

from agent.tools.context import parse_block, resolve_block
from data.cas import EnvelopeStore
from schemas.canon import dataset_root
from schemas.envelope import DataEnvelope
from schemas.manifest import DatasetManifest, FileEntry


def build_manifest(
    envelopes: Iterable[DataEnvelope],
    store: EnvelopeStore,
    *,
    dataset_id: str,
    chain_id: int,
    assets: list[str],
    start_block: int,
    end_block: int,
    cutoff_block: int,
    cutoff_block_hash: str,
    feature_defs_version: str,
    query_version: str,
    processing_code_hash: str,
    storage: str,
) -> DatasetManifest:
    """Store envelopes and build the root with the frozen Gate 0 formula."""
    files_by_path: dict[str, FileEntry] = {}
    for envelope in envelopes:
        if envelope.chain_id != chain_id:
            raise ValueError("envelope chain does not match dataset chain")
        height = resolve_block(envelope.params, tool=envelope.method, cutoff=end_block)
        if height != envelope.block_number or height < start_block:
            raise ValueError("envelope height does not match its query or dataset bounds")
        if envelope.method == "eth_getLogs":
            first = parse_block(
                envelope.params["fromBlock"],
                tool=envelope.method,
                field="fromBlock",
                cutoff=end_block,
            )
            if first < start_block:
                raise ValueError("log page starts before the dataset")
        if height == cutoff_block and envelope.block_hash != cutoff_block_hash:
            raise ValueError("envelope hash does not match the declared cutoff block hash")
        entry = store.put(envelope)
        files_by_path[entry.path] = entry

    files = sorted(files_by_path.values(), key=lambda entry: entry.path)
    return DatasetManifest(
        dataset_id=dataset_id,
        chain_id=chain_id,
        assets=assets,
        start_block=start_block,
        end_block=end_block,
        cutoff_block=cutoff_block,
        cutoff_block_hash=cutoff_block_hash,
        feature_defs_version=feature_defs_version,
        query_version=query_version,
        processing_code_hash=processing_code_hash,
        files=files,
        dataset_root=dataset_root(entry.model_dump(mode="json") for entry in files),
        storage=storage,
    )
