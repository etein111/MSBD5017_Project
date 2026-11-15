"""Export JSON Schemas for vLLM guided decoding and for cross-language ports.

    python -m schemas.export [outdir]

Writes one ``<name>.schema.json`` per frozen schema. ``SignalPlan`` is the one
that matters: it is passed to vLLM as ``guided_json`` so the 7B model cannot
emit a structurally invalid plan (xgrammar compiles the schema into a grammar;
invalid JSON is not merely retried, it is unrepresentable).

Note for A4: ``model_json_schema()`` emits ``$defs`` + ``$ref``. xgrammar
resolves refs, but if the backend complains, flatten with the ``_inline_refs``
helper below rather than hand-editing the schema — the schemas must stay the
single source of truth.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .envelope import DataEnvelope
from .manifest import DatasetManifest
from .plan import SignalPlan
from .signal import SignalRecord

EXPORTS: dict[str, type[BaseModel]] = {
    "data-envelope": DataEnvelope,
    "dataset-manifest": DatasetManifest,
    "signal-plan": SignalPlan,
    "signal": SignalRecord,
}


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Replace ``{"$ref": "#/$defs/X"}`` with the definition (one level, recursive)."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                name = ref[len("#/$defs/"):]
                merged = dict(defs[name])
                merged.update({k: v for k, v in node.items() if k != "$ref"})
                return walk(merged)
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(item) for item in node]
        return node

    return walk(schema)


def export(outdir: Path, *, inline: bool = False) -> list[Path]:
    outdir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, model in EXPORTS.items():
        schema = model.model_json_schema(mode="serialization")
        if inline:
            schema = _inline_refs(schema)
        path = outdir / f"{name}.schema.json"
        # newline="\n" keeps the digest of the exported file independent of the
        # platform: the test suite compares these bytes on Windows too, and CRLF
        # would make a correct export look stale.
        path.write_text(
            json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
        written.append(path)
    return written


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    outdir = Path(args[0]) if args else Path(__file__).resolve().parent / "json"
    for path in export(outdir):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
