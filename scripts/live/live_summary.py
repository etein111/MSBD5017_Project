"""I3 live summary: every real commitment so far, in one table the report can cite.

    python -m scripts.live_summary --fetch-prices   # add prices for newly matured horizons
    python -m scripts.live_summary                  # rebuild from runs/ + prices.json only

Reads, for each ``runs/i3/<day>/``:

* ``signals.json``          the plan, decision and ``SignalRecord`` (``live_daily``)
* ``commit_live.out.json``  the Sepolia receipt per signal (``commit_live``)
* ``verify/*.log``          the verifier's console report per attempt

and writes

    eval/results/live/prices.json    price-oracle/1.0: pool spot price at entry and horizon end
    eval/results/live/summary.json   one row per signal plus the aggregates
    eval/results/live/table.md       the same, rendered

**Why not ``eval.replay``.** Its E1/E3 code compares ``committed_at_block`` with
mainnet heights (``entry_block``, ``cutoff_block``). Live commitments sit on Sepolia,
so that subtraction mixes two chains' clocks. Here the commit-before-entry margin is
measured the way the submitter enforced it (mainnet head just before the send), and
latency in seconds (Sepolia commit timestamp minus mainnet cutoff timestamp).

**Outcomes.** The forward return is ``price(entry + horizon) / price(entry) - 1`` from
the pool's ``slot0`` at those exact mainnet heights, fetched only once the horizon end
is finalized and stored in ``prices.json`` (``eval/outcomes.py``: outcomes never come
from the committed dataset). Gross, paper-trading only. A signal whose horizon has
not ended is listed with ``forward_return = null`` and counted as pending.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Any

from agent.metrics import PoolSnapshot, spot_price
from data.fetcher import SLOT0
from data.quality import POOLS
from eval.outcomes import SCHEMA_VERSION as PRICE_SCHEMA
from eval.outcomes import JsonOracle, forward_return
from scripts.live.live_daily import LiveProvider

__all__ = ["build_rows", "fetch_prices", "main", "parse_verify_log", "render_table", "summarise"]

SCHEMA_VERSION = "live-summary/1.0"
HORIZON_BLOCKS = 7200
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# A rerun keeps the failed attempt as <name>.try1.log / .retry1.log / .parallel1.log;
# the plain <name>.log is the final attempt.
ATTEMPT = re.compile(r"\.(try|retry|parallel)\d+\.log$")


# ---------------------------------------------------------------- inputs
def parse_verify_log(text: str) -> tuple[str, str, str]:
    """``(signal_id, verdict, failure_code)`` from one ``verifier.cli verify`` report."""
    signal = re.search(r"^signal (0x[0-9a-f]{64})$", text, re.MULTILINE)
    verdict = re.search(r"^\s+verdict\s+(\w+)(?:\s+\((\w+)\))?", text, re.MULTILINE)
    if not signal or not verdict:
        raise ValueError("not a verifier report")
    return signal.group(1), verdict.group(1).lower(), verdict.group(2) or ""


def read_verdicts(verify_dir: Path) -> dict[str, dict[str, Any]]:
    """Final verdict and attempt count per signal id."""
    out: dict[str, dict[str, Any]] = {}
    if not verify_dir.is_dir():
        return out
    for path in sorted(verify_dir.glob("*.log")):
        try:
            signal_id, verdict, code = parse_verify_log(path.read_text("utf-8"))
        except ValueError:
            continue  # empty log of a run that is still going, or not a report
        entry = out.setdefault(signal_id, {"verdict": "", "failure_code": "", "attempts": 0})
        entry["attempts"] += 1
        if not ATTEMPT.search(path.name):
            entry["verdict"], entry["failure_code"] = verdict, code
    return out


def build_rows(runs: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for day_dir in sorted(p for p in runs.iterdir() if p.is_dir() and DAY.fullmatch(p.name)):
        signals_path = day_dir / "signals.json"
        receipts_path = day_dir / "commit_live.out.json"
        if not signals_path.is_file() or not receipts_path.is_file():
            continue  # a day that never reached the chain is not a live commitment
        day = json.loads(signals_path.read_text("utf-8"))
        receipts = {
            r["signal_id"]: r
            for r in json.loads(receipts_path.read_text("utf-8"))["results"]
            if r.get("status") == "committed"
        }
        verdicts = read_verdicts(day_dir / "verify")
        for signal in day["signals"]:
            record = signal["record"]
            receipt = receipts.get(record["signal_id"])
            if receipt is None:
                continue
            check = verdicts.get(record["signal_id"], {})
            evidence = signal["result"]["evidence"]
            rows.append({
                "day": day["day"],
                "asset": record["asset"],
                "rule": f"{signal['rule']['template_id']} {signal['rule']['direction']} "
                f"θ={signal['rule']['theta']}",
                "decision": record["direction"],
                "momentum_12h": str(evidence[0]["value"]) if evidence else None,
                "signal_id": record["signal_id"],
                "plan_hash": record["plan_hash"],
                "cutoff_block": record["cutoff_block"],
                "cutoff_timestamp": day["cutoff_timestamp"],
                "entry_block": record["entry_block"],
                "horizon_end_block": record["entry_block"] + record["horizon_blocks"],
                "tx_hash": receipt["tx_hash"],
                "sepolia_block": receipt["block"],
                "trial_index": receipt["trial_index"],
                "gas_used": receipt["gas_used"],
                "mainnet_head_before_send": receipt["mainnet_head_before_send"],
                "lead_blocks": record["entry_block"] - receipt["mainnet_head_before_send"],
                "latency_seconds": receipt["timestamp"] - day["cutoff_timestamp"],
                "verdict": check.get("verdict", ""),
                "failure_code": check.get("failure_code", ""),
                "verify_attempts": check.get("attempts", 0),
            })
    return rows


# --------------------------------------------------------------- outcomes
def slot0_price(provider: Any, asset: str, height: int) -> Decimal:
    """Pool spot price (USDC per base token) at one mainnet height."""
    pool = POOLS[asset]
    response = provider.call(
        "eth_call", {"to": pool.address, "data": SLOT0, "tag": hex(height)}, height
    ).result
    if not isinstance(response, str) or len(response) != 2 + 64 * 7:
        raise ValueError(f"unexpected slot0 response at {height}")
    sqrt_price = int(response[2:66], 16)
    (_, decimals0), (_, decimals1) = pool.tokens
    snapshot = PoolSnapshot(height, sqrt_price, 0, decimals0, decimals1, pool.base_is_token0)
    return spot_price(snapshot)


def load_prices(path: Path) -> dict[str, dict[str, str]]:
    """``{asset: {block: price}}``; empty if the file does not exist yet."""
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text("utf-8"))
    if payload.get("schema_version") != PRICE_SCHEMA:
        raise ValueError(f"{path}: expected {PRICE_SCHEMA}")
    return payload["assets"]


def fetch_prices(
    rows: list[dict[str, Any]], prices: dict[str, dict[str, str]], provider: Any, finalized: int
) -> int:
    """Add the missing entry / horizon-end prices for horizons that are finalized."""
    added = 0
    for row in rows:
        if row["horizon_end_block"] > finalized:
            continue
        series = prices.setdefault(row["asset"], {})
        for height in (row["entry_block"], row["horizon_end_block"]):
            if str(height) not in series:
                series[str(height)] = str(slot0_price(provider, row["asset"], height))
                added += 1
    return added


def write_prices(path: Path, prices: dict[str, dict[str, str]], provider_name: str) -> None:
    payload = {
        "schema_version": PRICE_SCHEMA,
        "note": "Uniswap v3 slot0 spot price (USDC per base token) at exact mainnet heights, "
        "fetched after each horizon end was finalized; outcomes only, never part of a bundle",
        "provider": provider_name,
        "updated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "assets": {
            asset: dict(sorted(series.items(), key=lambda kv: int(kv[0])))
            for asset, series in sorted(prices.items())
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", "utf-8")


def attach_outcomes(rows: list[dict[str, Any]], prices: dict[str, dict[str, str]]) -> None:
    for row in rows:
        oracle = JsonOracle(prices.get(row["asset"], {}))
        try:
            value = forward_return(
                oracle, entry_block=row["entry_block"], horizon_end_block=row["horizon_end_block"]
            )
        except KeyError:
            row["forward_return"], row["hit"] = None, None
            continue
        row["forward_return"] = str(value)
        if row["decision"] == "BUY":
            row["hit"] = value > 0
        elif row["decision"] == "SELL":
            row["hit"] = value < 0
        else:
            row["hit"] = None  # HOLD is an abstention, not a miss (eval.records)


# -------------------------------------------------------------- aggregate
def summarise(rows: list[dict[str, Any]], *, source: str) -> dict[str, Any]:
    gas = [row["gas_used"] for row in rows]
    lead = [row["lead_blocks"] for row in rows]
    latency = [row["latency_seconds"] for row in rows]
    matured = [row for row in rows if row["forward_return"] is not None]
    directional = [row for row in matured if row["hit"] is not None]
    side = {"BUY": 1, "SELL": -1}
    directional_returns = [
        Decimal(row["forward_return"]) * side[row["decision"]] for row in directional
    ]
    verdicts = Counter(row["verdict"] or "unverified" for row in rows)
    return {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "synthetic": False,
        "plan_source": "rule (trend_follow BUY/SELL, θ=0.01); not evidence about an LLM agent",
        "days": sorted({row["day"] for row in rows}),
        "signals": len(rows),
        "by_decision": dict(sorted(Counter(row["decision"] for row in rows).items())),
        "verdicts": dict(sorted(verdicts.items())),
        "v_complete": verdicts.get("complete", 0) / len(rows) if rows else 0.0,
        "verify_reruns": sum(max(row["verify_attempts"] - 1, 0) for row in rows),
        "gas": {
            "total": sum(gas),
            "per_signal_median": median(gas) if gas else None,
            "per_signal_min": min(gas) if gas else None,
            "per_signal_max": max(gas) if gas else None,
            "note": "Sepolia gas; a proxy for mainnet cost, not a cash figure",
        },
        "commit_before_entry": {
            "all_before_entry": all(value > 0 for value in lead),
            "lead_blocks_min": min(lead) if lead else None,
            "lead_blocks_median": median(lead) if lead else None,
            "note": "entry_block minus the mainnet head read just before the send",
        },
        "latency_seconds": {
            "min": min(latency) if latency else None,
            "median": median(latency) if latency else None,
            "max": max(latency) if latency else None,
            "note": "Sepolia commit timestamp minus mainnet cutoff timestamp; L0 needs ≥ 768 s",
        },
        "outcomes": {
            "matured": len(matured),
            "pending": len(rows) - len(matured),
            "directional_matured": len(directional),
            "hits": sum(1 for row in directional if row["hit"]),
            "hit_rate": (
                sum(1 for row in directional if row["hit"]) / len(directional)
                if directional else None
            ),
            "mean_directional_return": (
                str(sum(directional_returns, Decimal(0)) / len(directional_returns))
                if directional_returns else None
            ),
            "note": "gross, paper-trading only; tiny and correlated sample (same-day WETH/WBTC "
            "move together, the BUY and SELL rules mirror each other): descriptive, no "
            "significance claim",
        },
        "rows": rows,
    }


def _pct(value: str | None, digits: int = 2) -> str:
    return "—" if value is None else f"{Decimal(value) * 100:+.{digits}f}%"


def render_table(summary: dict[str, Any]) -> str:
    out = summary["outcomes"]
    gas = summary["gas"]
    lead = summary["commit_before_entry"]
    lat = summary["latency_seconds"]
    hit = "—" if out["hit_rate"] is None else f"{out['hits']}/{out['directional_matured']}"
    lines = [
        f"# I3 live commitments ({summary['days'][0]} – {summary['days'][-1]})",
        "",
        f"Generated by `python -m scripts.live_summary` from `{summary['source']}`; "
        "do not edit by hand. Rule-plan signals only (trend_follow BUY/SELL, θ=0.01).",
        "",
        "| signals | BUY / SELL / HOLD | `complete` | gas/signal (median) | "
        "lead before entry (blocks, min / median) | cutoff → commit (s, median) | "
        "matured | directional hits |",
        "|---|---|---|---|---|---|---|---|",
        "| {n} | {b} / {s} / {h} | {c}/{n} | {gas:,} | {lmin} / {lmed} | {lat} | {m}/{n} | {hit} |"
        .format(
            n=summary["signals"],
            b=summary["by_decision"].get("BUY", 0),
            s=summary["by_decision"].get("SELL", 0),
            h=summary["by_decision"].get("HOLD", 0),
            c=summary["verdicts"].get("complete", 0),
            gas=int(gas["per_signal_median"]),
            lmin=lead["lead_blocks_min"],
            lmed=int(lead["lead_blocks_median"]),
            lat=int(lat["median"]),
            m=out["matured"],
            hit=hit,
        ),
        "",
        "| day | asset | rule | decision (12h momentum) | trial | Sepolia block | gas | "
        "lead (blocks) | verdict | forward return | hit |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in summary["rows"]:
        attempts = row["verify_attempts"]
        verdict = row["verdict"] or "unverified"
        if attempts > 1:
            verdict += f" ({attempts} runs)"
        hit_cell = "—" if row["hit"] is None else ("✓" if row["hit"] else "✗")
        lines.append(
            f"| {row['day']} | {row['asset']} | {row['rule'].split()[1]} | "
            f"{row['decision']} ({_pct(row['momentum_12h'])}) | {row['trial_index']} | "
            f"{row['sepolia_block']} | {row['gas_used']:,} | {row['lead_blocks']} | "
            f"`{verdict}` | {_pct(row['forward_return'])} | {hit_cell} |"
        )
    lines += [
        "",
        f"Mean directional return over the matured BUY/SELL calls: "
        f"{_pct(out['mean_directional_return'])} (gross). {out['pending']} signal(s) pending: "
        "their horizon has not been finalized yet. "
        "The sample is small and correlated, so these numbers are descriptive only.",
    ]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=Path, default=Path("runs/i3"))
    parser.add_argument("--out", type=Path, default=Path("eval/results/live"))
    parser.add_argument(
        "--fetch-prices", action="store_true",
        help="fetch slot0 prices for finalized horizons (ETH_RPC_URL, default public dRPC)",
    )
    parser.add_argument("--provider", default="drpc", help="public label for the RPC")
    args = parser.parse_args(argv)

    rows = build_rows(args.runs)
    if not rows:
        parser.error(f"no committed live signals under {args.runs}")
    prices_path = args.out / "prices.json"
    prices = load_prices(prices_path)
    if args.fetch_prices:
        provider = LiveProvider(
            os.environ.get("ETH_RPC_URL", "https://eth.drpc.org"), name=args.provider, rps=4
        )
        finalized = provider.tip("finalized")
        added = fetch_prices(rows, prices, provider, finalized)
        if added or not prices_path.exists():
            write_prices(prices_path, prices, args.provider)
        print(json.dumps({"finalized": finalized, "prices_added": added}))

    attach_outcomes(rows, prices)
    summary = summarise(rows, source=str(args.runs))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", "utf-8"
    )
    (args.out / "table.md").write_text(render_table(summary), "utf-8")
    print(json.dumps({
        "signals": summary["signals"],
        "verdicts": summary["verdicts"],
        "matured": summary["outcomes"]["matured"],
        "hits": f"{summary['outcomes']['hits']}/{summary['outcomes']['directional_matured']}",
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
