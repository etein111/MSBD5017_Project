"""Run the existing dRPC backfill with longer retries across process exits."""

from __future__ import annotations

import fcntl
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

RUN_DIR = Path("runs/b1")
RETRY_DELAYS = (60, 120, 240, 300, 300, 300)


def saved_count(path: Path) -> int:
    if not path.exists():
        return 0
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='envelopes'"
        ).fetchone()
        return db.execute("SELECT COUNT(*) FROM envelopes").fetchone()[0] if table else 0


def run_window(window: str) -> int:
    database = RUN_DIR / f"{window}.sqlite"
    command = [
        sys.executable, "-m", "scripts.backfill", window,
        "--provider", "drpc", "--page-size", "100", "--rps", "4",
        "--output", str(database),
    ]
    failures = 0
    while True:
        before = saved_count(database)
        print(f"{window}: starting from {before} saved queries", flush=True)
        status = subprocess.run(command, check=False).returncode
        if status != os.EX_TEMPFAIL:
            return status
        if saved_count(database) > before:
            failures = 0
        if failures == len(RETRY_DELAYS):
            print(f"{window}: no progress after all delayed retries", flush=True)
            return status
        delay = RETRY_DELAYS[failures]
        failures += 1
        print(f"{window}: temporary RPC failure; resuming in {delay} seconds", flush=True)
        time.sleep(delay)


def main() -> int:
    os.environ["ETH_RPC_URL"] = "https://eth.drpc.org"
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    with (RUN_DIR / "resume.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("A backfill supervisor is already running.", file=sys.stderr)
            return 1
        try:
            return run_window("is") or run_window("oos")
        except KeyboardInterrupt:
            return 130


if __name__ == "__main__":
    raise SystemExit(main())
