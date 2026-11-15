"""Package a CAS dataset for publication and verify one from its URI (B7).

The archive is deterministic: members are sorted, owned by uid 0 and dated at
the epoch, so the same dataset always yields the same archive digest.

``fetch_and_verify`` is what a third party runs. It needs only the URI. It
checks that every listed envelope is present, that each envelope re-hashes to
its ``files[].sha256``, that nothing unlisted is shipped, and that the file
list re-derives ``dataset_root``.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse
from urllib.request import url2pathname, urlopen

from data.cas import EnvelopeStore, IntegrityError
from schemas.canon import canonicalize
from schemas.manifest import DatasetManifest

MANIFEST = "manifest.json"


@dataclass(frozen=True)
class Verified:
    manifest: DatasetManifest
    files: int
    archive_sha256: str


def _manifest(directory: Path) -> DatasetManifest:
    return DatasetManifest.model_validate_json((directory / MANIFEST).read_bytes())


def _member(name: str, payload: bytes) -> tuple[tarfile.TarInfo, io.BytesIO]:
    info = tarfile.TarInfo(name)
    info.size = len(payload)
    info.mode = 0o644
    info.mtime = 0
    return info, io.BytesIO(payload)


def package(directory: Path, archive: Path, *, storage: str) -> DatasetManifest:
    """Write ``archive`` (``.tar.gz``) with the manifest's ``storage`` set to ``storage``.

    ``storage`` is outside ``dataset_root``, so the root is unchanged.
    """
    source = _manifest(directory)
    manifest = DatasetManifest.model_validate({**source.model_dump(mode="json"),
                                               "storage": storage})
    store = EnvelopeStore(directory)
    archive.parent.mkdir(parents=True, exist_ok=True)
    with archive.open("wb") as raw, gzip.GzipFile(
        filename="", mode="wb", fileobj=raw, mtime=0
    ) as zipped, tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as tar:
        tar.addfile(*_member(MANIFEST, canonicalize(manifest.model_dump(mode="json"))))
        for entry in manifest.files:
            store.get(entry.sha256)  # refuse to publish a corrupt store
            tar.addfile(*_member(entry.path, (directory / entry.path).read_bytes()))
    return manifest


def _download(uri: str, target: Path) -> None:
    parsed = urlparse(uri)
    if parsed.scheme == "file":
        shutil.copyfile(url2pathname(parsed.path), target)
    elif parsed.scheme == "https":
        with urlopen(uri, timeout=120) as response, target.open("wb") as out:
            shutil.copyfileobj(response, out)
    else:
        raise ValueError("dataset URI must be file:// or https://")


def _safe_extract(tar: tarfile.TarFile, root: Path) -> set[str]:
    names = set()
    for member in tar:
        path = PurePosixPath(member.name)
        if not member.isfile() or path.is_absolute() or ".." in path.parts:
            raise IntegrityError(f"unsafe archive member {member.name!r}")
        if member.name in names:
            raise IntegrityError(f"duplicate archive member {member.name!r}")
        names.add(member.name)
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tar.extractfile(member) as source, destination.open("wb") as out:
            shutil.copyfileobj(source, out)
    return names


def verify_directory(directory: Path, names: set[str] | None = None) -> DatasetManifest:
    manifest = _manifest(directory).verify_root()
    listed = {entry.path for entry in manifest.files}
    if names is not None and names != listed | {MANIFEST}:
        raise IntegrityError("archive members differ from the manifest file list")
    store = EnvelopeStore(directory)
    for entry in manifest.files:
        envelope = store.get(entry.sha256)
        if not manifest.start_block <= envelope.block_number <= manifest.cutoff_block:
            raise IntegrityError(f"{entry.path} lies outside the dataset block range")
        if envelope.chain_id != manifest.chain_id:
            raise IntegrityError(f"{entry.path} is on a different chain")
    return manifest


def fetch_and_verify(uri: str, expected_root: str | None = None,
                     keep: Path | None = None) -> Verified:
    """Download the archive at ``uri`` and verify it from scratch."""
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "dataset.tar.gz"
        _download(uri, archive)
        digest = "0x" + hashlib.sha256(archive.read_bytes()).hexdigest()
        root = keep or Path(temp) / "dataset"
        with tarfile.open(archive, "r:gz") as tar:
            names = _safe_extract(tar, root)
        manifest = verify_directory(root, names)
    if expected_root is not None and manifest.dataset_root != expected_root:
        raise IntegrityError(
            f"dataset_root {manifest.dataset_root} differs from expected {expected_root}"
        )
    return Verified(manifest, len(manifest.files), digest)


def describe(result: Verified) -> str:
    m = result.manifest
    return json.dumps({
        "dataset_id": m.dataset_id, "dataset_root": m.dataset_root, "files": result.files,
        "blocks": [m.start_block, m.cutoff_block], "archive_sha256": result.archive_sha256,
        "storage": m.storage,
    })
