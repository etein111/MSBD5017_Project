"""Where the off-chain artifacts live, and how a third party reads them.

A *bundle* is the directory a signal's non-chain artifacts are published in:

    manifest.json                  DatasetManifest (the index, with dataset_root)
    envelopes/<path>               one DataEnvelope per file listed in the manifest
    artifacts/plan.json            the SignalPlan the signal claims to execute
    artifacts/signal.json          the SignalRecord that was committed
    artifacts/metrics_table.json   the frozen integer table the executor read

The verifier reads the bundle through ``ArtifactStore`` so that "published on
GitHub over HTTPS" and "copied onto a USB stick" go through the same code path.
A store can only read *relative* paths: a manifest that lists ``../../etc/passwd``
is rejected rather than followed, because a manifest is attacker-controlled input
the moment a third party verifies someone else's signal.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any, Protocol, runtime_checkable

import httpx

from .errors import MissingArtifact

__all__ = [
    "ArtifactStore",
    "Bundle",
    "DirectoryStore",
    "HttpStore",
    "MemoryStore",
    "open_bundle",
]

_MANIFEST = "manifest.json"


@runtime_checkable
class ArtifactStore(Protocol):
    """A read-only view of one published bundle."""

    name: str

    def read(self, path: str) -> bytes:
        """Bytes at ``path``. Raises ``MissingArtifact``."""
        ...

    def exists(self, path: str) -> bool: ...


class DirectoryStore:
    """A local directory. Used for development, CI and the reproduction harness."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise MissingArtifact("bundle directory", str(root))
        self.name = f"dir:{self.root}"

    def _resolve(self, path: str) -> Path:
        candidate = (self.root / PurePosixPath(path)).resolve()
        if not candidate.is_relative_to(self.root):
            raise MissingArtifact(f"path escaping the bundle: {path!r}")
        return candidate

    def read(self, path: str) -> bytes:
        target = self._resolve(path)
        if not target.is_file():
            raise MissingArtifact(path, str(self.root))
        return target.read_bytes()

    def exists(self, path: str) -> bool:
        try:
            return self._resolve(path).is_file()
        except MissingArtifact:
            return False

    # ------------------------------------------------------------- writing
    def write_bytes(self, path: str, data: bytes) -> Path:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def write_json(self, path: str, payload: Any) -> Path:
        text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        return self.write_bytes(path, text.encode("utf-8"))


class MemoryStore:
    """An in-memory bundle, for tests that must not touch the filesystem."""

    def __init__(self, files: Mapping[str, bytes] | None = None, *, name: str = "memory") -> None:
        self._files = dict(files or {})
        self.name = name

    def read(self, path: str) -> bytes:
        try:
            return self._files[path]
        except KeyError:
            raise MissingArtifact(path, self.name) from None

    def exists(self, path: str) -> bool:
        return path in self._files

    def put(self, path: str, data: bytes) -> None:
        self._files[path] = data


class HttpStore:
    """A bundle served over HTTP(S) — the "publicly retrievable" case.

    Content is not trusted: every file the verifier uses is hashed against the
    manifest anyway, so serving tampered bytes produces ``HASH_MISMATCH`` rather
    than a wrong verdict.
    """

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.name = f"http:{self.base_url}"
        self._client = client or httpx.Client(timeout=timeout)
        self._cache: dict[str, bytes] = {}

    def read(self, path: str) -> bytes:
        if path in self._cache:
            return self._cache[path]
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            response = self._client.get(url)
        except httpx.HTTPError as exc:
            raise MissingArtifact(path, url) from exc
        if response.status_code == 404:
            raise MissingArtifact(path, url)
        if response.status_code >= 400:
            raise MissingArtifact(path, f"{url} (HTTP {response.status_code})")
        self._cache[path] = response.content
        return response.content

    def exists(self, path: str) -> bool:
        try:
            self.read(path)
        except MissingArtifact:
            return False
        return True


class Bundle:
    """The fixed layout above, opened from a directory or a URI."""

    def __init__(self, store: ArtifactStore, *, manifest_path: str = _MANIFEST) -> None:
        self.store = store
        self.manifest_path = manifest_path

    # --------------------------------------------------------------- open
    @classmethod
    def open(cls, location: str | Path) -> Bundle:
        text = str(location)
        if text.startswith(("http://", "https://")):
            if text.endswith(".json"):
                base, _, name = text.rpartition("/")
                return cls(HttpStore(base), manifest_path=name)
            return cls(HttpStore(text))
        if text.startswith("file://"):
            text = text[len("file://") :]
        path = Path(text)
        if path.is_file():
            return cls(DirectoryStore(path.parent), manifest_path=path.name)
        return cls(DirectoryStore(path))

    # ------------------------------------------------------------- access
    @property
    def plan_path(self) -> str:
        return "artifacts/plan.json"

    @property
    def signal_path(self) -> str:
        return "artifacts/signal.json"

    @property
    def table_path(self) -> str:
        return "artifacts/metrics_table.json"

    def read(self, path: str) -> bytes:
        return self.store.read(path)

    def read_json(self, path: str) -> Any:
        return json.loads(self.read(path).decode("utf-8"))

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Bundle({self.store.name})"


def open_bundle(location: str | Path) -> Bundle:
    return Bundle.open(location)
