"""Loading the published artifacts without trusting them.

Every loader here validates *shape* only. Content integrity (does the file's
digest match the manifest) and semantic binding (does the plan's cutoff equal the
committed cutoff) are checked in ``levels`` — keeping those separate is what lets
the report say *which* kind of check failed instead of collapsing both into
"invalid artifact".

The metrics table deserves one note. ``MetricsTable`` lives in Track A and its
``payload()`` is the serialised form; ``table_from_payload`` is the inverse and
asserts that re-serialising reproduces the same digest. That round-trip is the
verifier's own guard against a storage format that silently drops a column — if
``table_hash()`` did not survive the round trip, L2 replay would be checking a
different table than the one that was committed.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from agent.metrics.definitions import METRICS_VERSION
from agent.metrics.table import SCHEMA_VERSION as TABLE_SCHEMA_VERSION
from agent.metrics.table import MetricsTable
from schemas import DataEnvelope, DatasetManifest, SignalPlan, SignalRecord
from schemas.canon import sha256_payload

from .errors import VerifierError
from .store import Bundle

__all__ = [
    "InvalidArtifact",
    "load_envelope",
    "load_manifest",
    "load_plan",
    "load_signal",
    "load_table",
    "table_from_payload",
    "validate_envelope",
]


class InvalidArtifact(VerifierError):
    """The bytes are present but cannot be used. Treated as MISSING_MANIFEST."""


def _validated(model: type, payload: Any, *, what: str) -> Any:
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise InvalidArtifact(
            f"{what} does not validate: {first['loc']} {first['msg']}"
        ) from exc


def load_manifest(bundle: Bundle) -> DatasetManifest:
    payload = bundle.read_json(bundle.manifest_path)
    return _validated(DatasetManifest, payload, what="manifest")


def load_envelope(bundle: Bundle, path: str) -> DataEnvelope:
    payload = bundle.read_json(path)
    return _validated(DataEnvelope, payload, what=f"envelope {path}")


def validate_envelope(payload: Any, *, where: str = "envelope") -> DataEnvelope:
    """Validate an already-parsed payload, for callers that read bytes themselves."""
    return _validated(DataEnvelope, payload, what=where)


def load_plan(bundle: Bundle) -> SignalPlan:
    payload = bundle.read_json(bundle.plan_path)
    return _validated(SignalPlan, payload, what="plan")


def load_signal(bundle: Bundle) -> SignalRecord:
    payload = bundle.read_json(bundle.signal_path)
    return _validated(SignalRecord, payload, what="signal")


def load_table(bundle: Bundle) -> MetricsTable:
    payload = bundle.read_json(bundle.table_path)
    return table_from_payload(payload)


def table_from_payload(payload: dict[str, Any]) -> MetricsTable:
    """Rebuild a frozen ``MetricsTable`` from its serialised payload.

    Raises ``InvalidArtifact`` if the round-trip digest changes, which would mean
    the stored form is lossy and replay is no longer anchored to the committed
    bytes.
    """
    if not isinstance(payload, dict):
        raise InvalidArtifact("metrics table payload is not an object")
    if payload.get("schema_version") != TABLE_SCHEMA_VERSION:
        raise InvalidArtifact(
            f"unknown metrics-table schema {payload.get('schema_version')!r}; "
            f"this verifier understands {TABLE_SCHEMA_VERSION!r}"
        )
    if payload.get("metrics_version") != METRICS_VERSION:
        raise InvalidArtifact(
            f"unknown metrics version {payload.get('metrics_version')!r}; "
            f"this verifier understands {METRICS_VERSION!r}"
        )
    values: dict[tuple[str, int], tuple[int, ...]] = {}
    try:
        for key, series in dict(payload["series"]).items():
            metric, _, window = str(key).partition("|")
            if not _:
                raise InvalidArtifact(f"series key without a window: {key!r}")
            values[(metric, int(window))] = tuple(int(value) for value in series)
        table = MetricsTable(
            asset=str(payload["asset"]),
            as_of_block=int(payload["as_of_block"]),
            sample_blocks=tuple(int(block) for block in payload["sample_blocks"]),
            interval=int(payload["sample_interval_blocks"]),
            values=values,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidArtifact(f"metrics table payload is malformed: {exc}") from exc

    if table.table_hash() != sha256_payload(payload):
        raise InvalidArtifact(
            "metrics table does not round-trip: re-serialising changes its digest, "
            "so replay would not be anchored to the committed bytes"
        )
    return table
