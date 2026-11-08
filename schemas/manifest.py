"""DatasetManifest — the index a third party needs to rebuild a dataset.

The manifest is the *only* trust anchor the verifier accepts off-chain: given
``dataset_root`` + the file list + a public RPC, anyone can re-fetch every
envelope and recompute the root. Nothing in here is authoritative because we
say so; it is authoritative because recomputing it from public data is cheap.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .canon import CANONICALIZATION, HASH_ALGO, dataset_root

SCHEMA_VERSION = "dataset-manifest/1.0"


class FileEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str = Field(..., min_length=1, pattern=r"^[A-Za-z0-9._/-]+$")
    sha256: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")


class DatasetManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["dataset-manifest/1.0"] = SCHEMA_VERSION
    dataset_id: str = Field(..., min_length=1, pattern=r"^[a-z0-9][a-z0-9.-]*$")
    chain_id: int = Field(..., ge=1)
    assets: list[str] = Field(..., min_length=1)
    start_block: int = Field(..., ge=0)
    end_block: int = Field(..., ge=0)
    cutoff_block: int = Field(..., ge=0)
    cutoff_block_hash: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")
    feature_defs_version: str = Field(..., min_length=1)
    query_version: str = Field(..., min_length=1)
    processing_code_hash: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")
    canonicalization: Literal["RFC8785-JCS"] = CANONICALIZATION
    hash_algorithm: Literal["sha256"] = HASH_ALGO
    files: list[FileEntry] = Field(..., min_length=1)
    dataset_root: str = Field(..., pattern=r"^0x[0-9a-f]{64}$")
    storage: str = Field(..., min_length=1, description="ipfs://... or https://...")

    @model_validator(mode="after")
    def _check_bounds(self) -> "DatasetManifest":
        if self.start_block > self.end_block:
            raise ValueError("start_block must be <= end_block")
        if self.end_block > self.cutoff_block:
            raise ValueError(
                "end_block must be <= cutoff_block: a dataset may not contain "
                "data from after its own cutoff"
            )
        paths = [f.path for f in self.files]
        if len(paths) != len(set(paths)):
            raise ValueError("duplicate path in files[]")
        # Internal consistency only: this proves the declared root matches the
        # declared file list. It does *not* prove the files match their digests
        # — that requires the bytes and is the verifier's job (L1).
        recomputed = dataset_root(f.model_dump(mode="json") for f in self.files)
        if recomputed != self.dataset_root:
            raise ValueError(
                f"dataset_root mismatch: declared {self.dataset_root}, "
                f"recomputed {recomputed}"
            )
        return self

    # ---------------------------------------------------------------- hashing

    def computed_root(self) -> str:
        return dataset_root(f.model_dump(mode="json") for f in self.files)

    def verify_root(self) -> "DatasetManifest":
        """Raise if ``dataset_root`` does not match the file list."""
        actual = self.computed_root()
        if actual != self.dataset_root:
            raise ValueError(
                f"dataset_root mismatch: declared {self.dataset_root}, "
                f"recomputed {actual}"
            )
        return self

    def find(self, path: str) -> FileEntry:
        for entry in self.files:
            if entry.path == path:
                return entry
        raise KeyError(path)
