"""Content-addressed storage for DataEnvelope objects."""

from __future__ import annotations

import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from schemas.canon import canonicalize
from schemas.envelope import DataEnvelope
from schemas.manifest import FileEntry

_DIGEST = re.compile(r"0x[0-9a-f]{64}")


class IntegrityError(ValueError):
    """The stored envelope fails schema or digest verification."""


def write_once(path: Path, payload: bytes) -> None:
    """Publish a complete file atomically, raising if the destination exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary_path = Path(temp.name)
    try:
        with temp:
            temp.write(payload)
        path.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink()


def envelope_entry(digest: str) -> FileEntry:
    if not _DIGEST.fullmatch(digest):
        raise ValueError("expected a lowercase 0x-prefixed SHA-256 digest")
    return FileEntry(path=f"envelopes/{digest[2:]}.json", sha256=digest)


class EnvelopeStore:
    """Retain the first observation of each hashed envelope payload."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def put(self, envelope: DataEnvelope) -> FileEntry:
        entry = envelope_entry(envelope.envelope_hash())
        path = self.root / entry.path
        if not path.exists():
            payload = canonicalize(envelope.model_dump(mode="json"))
            try:
                write_once(path, payload)
                return entry
            except FileExistsError:
                # A concurrent writer published this envelope first.
                pass
        self.get(entry.sha256)
        return entry

    def get(self, digest: str) -> DataEnvelope:
        path = self.root / envelope_entry(digest).path
        payload = path.read_bytes()
        try:
            envelope = DataEnvelope.model_validate_json(payload)
            actual = envelope.envelope_hash()
        except (ValueError, TypeError) as exc:
            raise IntegrityError(f"invalid envelope at {path}") from exc
        if actual != digest:
            raise IntegrityError(f"envelope digest mismatch at {path}")
        return envelope
