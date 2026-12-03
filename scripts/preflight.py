"""Pre-flight gate — run this on CPU before every ``sbatch``.

Why this exists: two A0 attempts cost ~60 GPU·min, and **both failures were
detectable without a GPU** (a request field vLLM rejects, and a schema that let
the model express an invalid transform). GPU minutes are a hard, cumulative
budget on this account; a check that takes 5 seconds on a login node is always
cheaper than a job that dies at minute 4.

    python scripts/preflight.py                      # local / login node
    python scripts/preflight.py --slurm scripts/a0.slurm   # also budget check

Exit code 0 = safe to submit. Any FAIL blocks the run.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

SCHEMA_DIR = REPO / "schemas" / "json"
EXPECTED_SCHEMAS = {"data-envelope", "dataset-manifest", "planner-choice", "signal-plan", "signal"}

ACCOUNT = "mscbdtspod2026"

#: The account's cumulative GPU-minute grant. ``sacctmgr show assoc`` is
#: permission-gated for this account, so the value can also come from
#: ``GPU_LIMIT_MIN`` or this default; the check says which one it used.
DEFAULT_GPU_LIMIT_MIN = 19_200

results: list[tuple[str, str, str]] = []  # (status, name, detail)


def record(status: str, name: str, detail: str = "") -> None:
    results.append((status, name, detail))


def check(name: str):
    def wrap(fn):
        def run(*args, **kwargs):
            try:
                detail = fn(*args, **kwargs)
                record("PASS", name, detail or "")
            except SkipCheck as exc:
                record("SKIP", name, str(exc))
            except AssertionError as exc:
                record("FAIL", name, str(exc))
            except Exception as exc:  # noqa: BLE001 - a broken check is a failure
                record("FAIL", name, f"{type(exc).__name__}: {exc}")
            return fn

        return run

    return wrap


class SkipCheck(Exception):
    pass


# --------------------------------------------------------------------- checks


@check("schemas exported and current")
def _schemas_fresh() -> str:
    import tempfile

    from agent.planner import export as export_choice
    from schemas.export import export

    missing = EXPECTED_SCHEMAS - {p.stem.replace(".schema", "") for p in SCHEMA_DIR.glob("*.json")}
    assert not missing, f"missing exported schemas: {sorted(missing)}"
    with tempfile.TemporaryDirectory() as tmp:
        for path in export(Path(tmp)):
            live = SCHEMA_DIR / path.name
            assert live.exists(), f"{path.name} not exported"
            assert path.read_bytes() == live.read_bytes(), (
                f"{path.name} is stale — run `make schemas`"
            )
        choice = export_choice(Path(tmp))
        live = SCHEMA_DIR / choice.name
        assert live.exists(), f"{choice.name} not exported"
        assert choice.read_bytes() == live.read_bytes(), (
            f"{choice.name} is stale — run `make schemas`"
        )
    return f"{len(list(SCHEMA_DIR.glob('*.json')))} schemas"


@check("golden SignalPlan validates")
def _golden_plan() -> str:
    from schemas.plan import SignalPlan

    golden = json.loads((REPO / "tests" / "golden_plan.json").read_text("utf-8"))
    plan = SignalPlan.model_validate(golden)
    h1, h2 = plan.plan_hash(), SignalPlan.model_validate(plan.model_dump(mode="json")).plan_hash()
    assert h1 == h2, "plan_hash is not stable across a round trip"
    assert len(plan.transforms) == len(golden["transforms"])
    return f"{len(plan.features)}f/{len(plan.transforms)}t/{len(plan.rule.conditions)}c"


@check("grammar compiles under xgrammar")
def _xgrammar_compiles() -> str:
    try:
        import xgrammar as xgr
    except ImportError:
        raise SkipCheck("xgrammar not installed (expected off-cluster)") from None
    for name in ("signal-plan", "planner-choice", "data-envelope", "dataset-manifest", "signal"):
        schema = json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text("utf-8"))
        xgr.Grammar.from_json_schema(schema)
    return "5/5"


@check("grammar compiles with the model tokenizer")
def _xgrammar_tokenizer() -> str:
    try:
        import xgrammar as xgr
        from transformers import AutoTokenizer
    except ImportError:
        raise SkipCheck("xgrammar/transformers not installed") from None
    model_dir = Path("/scratch/mscbdtspod2026/cyeah/m5017/models/Qwen2.5-7B-Instruct")
    if not model_dir.exists():
        raise SkipCheck(f"model dir absent: {model_dir}")
    tokenizer = AutoTokenizer.from_pretrained(str(model_dir))
    info = xgr.TokenizerInfo.from_huggingface(tokenizer, vocab_size=tokenizer.vocab_size)
    compiler = xgr.GrammarCompiler(info)
    schema = json.loads((SCHEMA_DIR / "signal-plan.schema.json").read_text("utf-8"))
    compiler.compile_json_schema(json.dumps(schema))
    planner = json.loads((SCHEMA_DIR / "planner-choice.schema.json").read_text("utf-8"))
    compiler.compile_json_schema(json.dumps(planner))
    return f"vocab={tokenizer.vocab_size}"


@check("vLLM request shape")
def _request_shape() -> str:
    schema = json.loads((SCHEMA_DIR / "signal-plan.schema.json").read_text("utf-8"))
    sys.path.insert(0, str(REPO / "scripts" / "experiments"))
    import a0_probe  # noqa: PLC0415

    body = a0_probe.build_request_body([{"role": "user", "content": "x"}], schema)
    assert "guided_decoding_backend" not in body, (
        "request-level backend is rejected by vLLM >=0.10 (finding F4)"
    )
    assert body.get("guided_json") == schema
    assert body["temperature"] == 0
    return "guided_json only"


@check("A4 probe dry-run")
def _a4_probe_dry_run() -> str:
    sys.path.insert(0, str(REPO / "scripts" / "experiments"))
    import a4_probe  # noqa: PLC0415

    assert a4_probe.dry_run() == 0
    return f"{len(a4_probe.TABLES)} tables, N={a4_probe.N}"


@check("A6 ablation dry-run")
def _a6_ablation_dry_run() -> str:
    sys.path.insert(0, str(REPO / "scripts" / "experiments"))
    import a6_ablation  # noqa: PLC0415

    assert a6_ablation.dry_run() == 0
    return f"{len(a6_ablation.VARIANTS)} variants x N={a6_ablation.N}"


@check("A6 profiles registered")
def _a6_profiles() -> str:
    from agent.profiles import PROFILES  # noqa: PLC0415

    assert set(PROFILES) == {"A", "B", "C", "L"}, (
        f"unexpected profiles: {sorted(PROFILES)}"
    )
    assert PROFILES["C"].reuses == "B"
    assert PROFILES["C"].production_knobs == PROFILES["B"].production_knobs, (
        "C must run B's (pit, output) to reuse its artifacts"
    )
    return ", ".join(
        f"{pid}:{p.pit.value}/{p.output.value}/{p.anchor.value}"
        for pid, p in sorted(PROFILES.items())
    )


@check("I1 orchestrator wiring")
def _i1_wiring() -> str:
    from agent.llm import build_body  # noqa: PLC0415
    from agent.orchestrator import CONFIGS, RecordingSubmitter, RuleSource  # noqa: PLC0415

    body = build_body(
        [{"role": "user", "content": "x"}], {"type": "object"}, model="m", max_tokens=8
    )
    assert "guided_decoding_backend" not in body, "F4: backend is server-side"
    assert body["guided_json"] == {"type": "object"}
    assert body["temperature"] == 0
    assert set(CONFIGS) == {"A", "B", "C", "L"}
    assert callable(RuleSource) and callable(RecordingSubmitter)
    return f"{len(CONFIGS)} configs, model body ok"


@check("model weights present and complete")
def _model_present() -> str:
    model_dir = Path("/scratch/mscbdtspod2026/cyeah/m5017/models/Qwen2.5-7B-Instruct")
    if not model_dir.exists():
        raise SkipCheck(f"no local model dir ({model_dir}) — fine before first download")
    required = ["config.json", "tokenizer.json", "tokenizer_config.json"]
    missing = [f for f in required if not (model_dir / f).exists()]
    assert not missing, f"missing {missing}"
    shards = list(model_dir.glob("*.safetensors"))
    index_path = model_dir / "model.safetensors.index.json"
    if index_path.exists():
        expected = set(json.loads(index_path.read_text("utf-8"))["weight_map"].values())
        found = {p.name for p in shards}
        assert expected <= found, f"missing shards: {sorted(expected - found)}"
    size_gb = sum(p.stat().st_size for p in shards) / 1e9
    assert size_gb > 10, f"weights look truncated ({size_gb:.1f} GB)"
    return f"{len(shards)} shards, {size_gb:.1f} GB"


@check("slurm script headers")
def _slurm_headers(slurm_path: Path | None = None) -> str:
    if slurm_path is None:
        raise SkipCheck("no --slurm given")
    text = slurm_path.read_text("utf-8")
    assert f"--account={ACCOUNT}" in text, f"missing --account={ACCOUNT}"
    assert "--partition=normal" in text, "missing --partition=normal"
    for key in ("--gpus", "--time", "--output"):
        assert key in text, f"missing {key}"
    assert "--output=/scratch/" in text, "--output must land on /scratch, not home"
    assert "PYTHONNOUSERSITE=1" in text, "missing PYTHONNOUSERSITE=1 (skill §2 rule 4)"
    assert "conda.sh" in text, (
        "must `source .../conda.sh` rather than call `conda activate` directly"
    )
    return slurm_path.name


@check("GPU-minutes budget fits")
def _gpu_budget(slurm_path: Path | None = None) -> str:
    if slurm_path is None:
        raise SkipCheck("no --slurm given")
    if shutil.which("sacct") is None:
        raise SkipCheck("slurm not loaded (source /etc/profile.d/modules.sh; module load slurm)")

    text = slurm_path.read_text("utf-8")
    time_match = re.search(r"#SBATCH --time=(\d+):(\d+):(\d+)", text)
    gpus_match = re.search(r"#SBATCH --gpus(?:=\S*)*?(\d+)", text)
    assert time_match and gpus_match, "cannot parse --time/--gpus"
    hours, minutes, seconds = (int(x) for x in time_match.groups())
    requested = ((hours * 60 + minutes) + seconds / 60) * int(gpus_match.group(1))

    limit, source = _gpu_limit()
    used = _gpu_used()
    if used is None:
        raise SkipCheck(
            "cannot read GPU usage (sacct unavailable or permission denied) — "
            "check the cumulative grant by hand"
        )

    remaining = limit - used
    assert requested <= remaining, (
        f"job needs {requested:.0f} GPU·min but only {remaining:.0f} remain "
        f"(limit {limit} from {source}, used {used:.0f})"
    )
    return f"need {requested:.0f}, remaining {remaining:.0f} / {limit} ({source})"


def _gpu_limit() -> tuple[int, str]:
    configured = os.environ.get("GPU_LIMIT_MIN")
    if configured:
        return int(configured), "GPU_LIMIT_MIN"
    try:
        out = subprocess.run(
            ["sacctmgr", "show", "assoc", f"account={ACCOUNT}",
             "format=GrpTRESMins", "-n", "-P"],
            capture_output=True, text=True, timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        out = ""
    match = re.search(r"gres/gpu=(\d+)", out)
    if match:
        return int(match.group(1)), "sacctmgr"
    return DEFAULT_GPU_LIMIT_MIN, "default (sacctmgr unavailable)"


def _gpu_used() -> float | None:
    """Used GPU-minutes, or ``None`` when usage cannot be read.

    ``None`` must not become ``0.0``: a permission denial would then look like a
    fresh account and the gate would pass with the full grant "remaining".
    """
    try:
        out = subprocess.run(
            ["sacct", "-A", ACCOUNT, "-X", "--format=Elapsed,AllocTRES", "-n", "-P"],
            capture_output=True, text=True, timeout=60,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    if not out.strip():
        return None
    used = 0.0
    for line in out.splitlines():
        parts = line.split("|")
        if len(parts) < 2:
            continue
        elapsed = parts[0]
        gpu_match = re.search(r"gres/gpu=(\d+)", parts[1])
        if not gpu_match:
            continue
        chunks = [int(c) for c in re.findall(r"\d+", elapsed)]
        while len(chunks) < 4:
            chunks.insert(0, 0)
        days, hh, mm, ss = chunks[-4:]
        used += ((days * 24 + hh) * 60 + mm + ss / 60) * int(gpu_match.group(1))
    return used


# ----------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slurm", type=Path, help="slurm script to validate and budget")
    args = parser.parse_args(argv)

    _schemas_fresh()
    _golden_plan()
    _xgrammar_compiles()
    _xgrammar_tokenizer()
    _request_shape()
    _a4_probe_dry_run()
    _a6_ablation_dry_run()
    _a6_profiles()
    _i1_wiring()
    _model_present()
    _slurm_headers(args.slurm)
    _gpu_budget(args.slurm)

    width = max(len(name) for _, name, _ in results)
    for status, name, detail in results:
        marker = {"PASS": "ok  ", "SKIP": "skip", "FAIL": "FAIL"}[status]
        print(f"[{marker}] {name:<{width}}  {detail}")

    failed = [name for status, name, _ in results if status == "FAIL"]
    if failed:
        print(f"\n{len(failed)} check(s) failed — do NOT submit: {', '.join(failed)}")
        return 1
    print("\npreflight clean — safe to sbatch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
