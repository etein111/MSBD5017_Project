"""B7: deterministic packaging and third-party verification by URI."""

import gzip
import io
import tarfile

import pytest

from data.cas import EnvelopeStore, IntegrityError
from data.manifest import build_manifest
from data.publish import fetch_and_verify, package
from schemas.canon import canonicalize


@pytest.fixture
def dataset(tmp_path, envelope):
    directory = tmp_path / "dataset"
    manifest = build_manifest(
        [envelope], EnvelopeStore(directory), dataset_id="test-v1", chain_id=1,
        assets=["WETH"], start_block=envelope.block_number, end_block=envelope.block_number,
        cutoff_block=envelope.block_number, cutoff_block_hash=envelope.block_hash,
        feature_defs_version="metrics/1.0", query_version="queries/test/1",
        processing_code_hash="0x" + "aa" * 32, storage="file:./dataset",
    )
    (directory / "manifest.json").write_bytes(canonicalize(manifest.model_dump(mode="json")))
    return directory, manifest


def test_package_is_deterministic_and_round_trips(tmp_path, dataset):
    directory, manifest = dataset
    first, second = tmp_path / "a.tar.gz", tmp_path / "b.tar.gz"
    published = package(directory, first, storage="https://example.org/a.tar.gz")
    package(directory, second, storage="https://example.org/a.tar.gz")
    assert first.read_bytes() == second.read_bytes()
    assert published.dataset_root == manifest.dataset_root
    assert published.storage == "https://example.org/a.tar.gz"

    result = fetch_and_verify(first.as_uri(), manifest.dataset_root)
    assert result.files == 1
    with pytest.raises(IntegrityError, match="differs from expected"):
        fetch_and_verify(first.as_uri(), "0x" + "00" * 32)


def _rewrite(archive, mutate):
    with tarfile.open(archive, "r:gz") as tar:
        members = {m.name: tar.extractfile(m).read() for m in tar}
    mutate(members)
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as z, tarfile.open(
        fileobj=z, mode="w"
    ) as tar:
        for name, payload in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    archive.write_bytes(buffer.getvalue())


def test_tampered_missing_or_extra_files_are_rejected(tmp_path, dataset):
    directory, manifest = dataset
    archive = tmp_path / "d.tar.gz"
    package(directory, archive, storage="https://example.org/d.tar.gz")
    path = manifest.files[0].path

    def tamper(members):
        members[path] = members[path].replace(b'"provider"', b'"provider"', 1).replace(
            b"0x", b"0X", 1
        )

    for mutate, message in (
        (tamper, "invalid envelope|digest mismatch"),
        (lambda m: m.pop(path), "differ from the manifest"),
        (lambda m: m.__setitem__("envelopes/extra.json", b"{}"), "differ from the manifest"),
        (lambda m: m.__setitem__("../escape", b"x"), "unsafe"),
    ):
        package(directory, archive, storage="https://example.org/d.tar.gz")
        _rewrite(archive, mutate)
        with pytest.raises(IntegrityError, match=message):
            fetch_and_verify(archive.as_uri())


def test_only_file_and_https_uris(tmp_path):
    with pytest.raises(ValueError, match="file:// or https://"):
        fetch_and_verify("http://example.org/x.tar.gz")
