"""Rendering and aggregating verdicts.

Two audiences, two formats:

* a **human** reading a terminal or the one-page summary — ``render_text`` and
  ``render_summary``;
* the **evaluation harness** — ``aggregate``, which produces the funnel, the
  failure histogram and the three verifiability rates from E1, in plain JSON.

The rates are computed over *committed* signals, as plan.md §C.6 defines them, and
``checkable`` is reported next to them: a signal whose verification was blocked by
a missing RPC is not a verification failure, and the two must not be added
together.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from .errors import DESCRIPTION, LEVEL_OF, FailureCode
from .types import VerificationReport

__all__ = [
    "aggregate",
    "render_report",
    "render_summary",
    "summary_table",
    "write_json",
    "write_jsonl",
]

_LEVELS = ("L0", "L1", "L2", "L3")


def render_report(report: VerificationReport) -> str:
    """One signal, every check, in reading order."""
    lines = [
        "NOTE: this verdict attests byte integrity and replayability only; it is not "
        "evidence of strategy quality, profitability, or freedom from p-hacking.",
        f"signal {report.signal_id}",
        f"  chain            {report.chain_id}",
        f"  cutoff block     {report.commitment.data_cutoff_block}",
        f"  entry block      {report.commitment.entry_block}",
        f"  horizon end      {report.commitment.horizon_end_block}",
        f"  committed at     {report.commitment.committed_at_block}",
        f"  trial index      {report.commitment.trial_index}",
        f"  verdict          {report.verdict.upper()}"
        + (f"  ({report.failure_code.value})" if report.failure_code else ""),
    ]
    if report.envelopes_total:
        lines.append(
            f"  integrity        {report.files_checked} files, "
            f"{report.envelopes_checked}/{report.envelopes_total} envelopes re-fetched"
            + ("  (SAMPLED: L1 is probabilistic)" if report.sampled else "  (all)")
        )
    for name in _LEVELS:
        result = report.levels.get(name)
        if result is None:
            lines.append(f"  {name}  not reached")
            continue
        mark = "PASS" if result.ok else "FAIL"
        lines.append(f"  {name}  {mark}" + (f"  {result.code.value}" if result.code else ""))
        for check in result.checks:
            if check.ok:
                continue
            lines.append(f"      - {check.name}: {check.detail}")
    for note in report.notes:
        lines.append(f"  note  {note}")
    return "\n".join(lines)


def aggregate(reports: Sequence[VerificationReport]) -> dict[str, Any]:
    """The numbers E1 reports: funnel, failures, and the three rates."""
    total = len(reports)
    committed = total  # every report is about a committed signal
    checkable = sum(1 for report in reports if report.checkable)
    complete = sum(1 for report in reports if report.verdict == "complete")
    partial = sum(1 for report in reports if report.verdict == "partial")

    funnel = [{"stage": "committed", "count": committed}]
    for level in _LEVELS:
        reached = [report for report in reports if level in report.levels]
        passed = [report for report in reached if report.levels[level].ok]
        funnel.append(
            {
                "stage": level,
                "count": len(passed),
                "reached": len(reached),
            }
        )

    failures = Counter(
        report.failure_code.value for report in reports if report.failure_code is not None
    )
    by_level = Counter(
        LEVEL_OF[report.failure_code]
        for report in reports
        if report.failure_code is not None
    )

    return {
        "signals": total,
        "checkable": checkable,
        "uncheckable": total - checkable,
        "complete": complete,
        "partial": partial,
        "failed": total - complete - partial,
        "v_commit": _rate(committed, total),
        "v_partial": _rate(sum(1 for r in reports if r.passed("L0") and r.passed("L1")), committed),
        "v_complete": _rate(complete, committed),
        "funnel": funnel,
        "failures": dict(sorted(failures.items())),
        "failures_by_level": dict(sorted(by_level.items())),
        "failure_legend": {
            code.value: DESCRIPTION[code] for code in FailureCode if failures.get(code.value)
        },
    }


def summary_table(reports: Sequence[VerificationReport]) -> str:
    data = aggregate(reports)
    lines = [
        "signals        {signals}  (checkable {checkable}, "
        "uncheckable {uncheckable})".format(**data),
        "complete       {complete}".format(**data),
        "partial        {partial}".format(**data),
        "failed         {failed}".format(**data),
        "V_complete     {v_complete:.3f}".format(**data),
        "V_partial      {v_partial:.3f}".format(**data),
        "V_commit       {v_commit:.3f}".format(**data),
        "funnel",
    ]
    for stage in data["funnel"]:
        reached = stage.get("reached")
        suffix = "" if reached is None else f" of {reached} reached"
        lines.append(f"  {stage['stage']:<12} {stage['count']:>4}{suffix}")
    if data["failures"]:
        lines.append("failures")
        for code, count in data["failures"].items():
            lines.append(f"  {code:<26} {count:>4}  {DESCRIPTION[FailureCode(code)]}")
    return "\n".join(lines)


def render_summary(reports: Sequence[VerificationReport]) -> str:
    return summary_table(reports)


def _rate(numerator: int, denominator: int) -> float:
    return float(numerator) / float(denominator) if denominator else 0.0


def write_json(path: Path | str, payload: Any) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return target


def write_jsonl(path: Path | str, payloads: Iterable[dict[str, Any]]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as sink:
        for payload in payloads:
            sink.write(json.dumps(payload, sort_keys=True) + "\n")
    return target
