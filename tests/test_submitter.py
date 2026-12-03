"""``CastSubmitter`` end to end against a local anvil chain.

The test deploys the real ``SignalLedger`` bytecode (built by ``forge build``) to
an anvil node that pretends to be Sepolia, commits the demo scenario's signal
with ``cast send`` exactly as the live path does, and checks the receipt against
the chain. It is skipped when Foundry or the build output is missing.

The unit tests below it use a fake ``cast`` and cover the refusals: wrong
ledger mode, entry already reached, duplicate signal, wrong event, and that the
private key never appears in an error.
"""

from __future__ import annotations

import json
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest
from eth_utils import keccak

from agent.executor import compute_code_hash
from schemas.manifest import DatasetManifest
from verifier.chain import JsonRpcChain
from verifier.demo import build
from verifier.ledger import build_chain_commit
from verifier.submitter import CastSubmitter, SubmitError, check_entry_pending

ROOT = Path(__file__).resolve().parents[1]
FOUNDRY = ROOT / ".venv" / "foundry" / "bin"
ARTIFACT = ROOT / "contracts" / "out" / "SignalLedger.sol" / "SignalLedger.json"
# anvil's first default account; public test key, never funded anywhere real.
ANVIL_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"
ANVIL_ADDR = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"


@pytest.fixture(scope="module")
def commit(tmp_path_factory):
    scenario = build(tmp_path_factory.mktemp("submit"))
    record = scenario.signal
    manifest = DatasetManifest.model_validate(scenario.bundle.read_json("manifest.json"))
    return build_chain_commit(
        record,
        manifest=manifest,
        code_hash=compute_code_hash(),
        horizon_end_block=record.entry_block + record.horizon_blocks,
        manifest_uri="https://example.org/manifest.json",
    )


# ------------------------------------------------------------------- anvil


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def anvil():
    if not (FOUNDRY / "anvil").exists() or not ARTIFACT.exists():
        pytest.skip("needs .venv/foundry and contracts/out (run forge build)")
    port = _free_port()
    proc = subprocess.Popen(
        [str(FOUNDRY / "anvil"), "--port", str(port), "--chain-id", "11155111", "--silent"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                JsonRpcChain(url, chain_id=11155111, retries=1)._rpc("eth_chainId", [])
                break
            except Exception:
                time.sleep(0.1)
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def _deploy(url: str, live: bool) -> str:
    bytecode = json.loads(ARTIFACT.read_text())["bytecode"]["object"]
    args = subprocess.run(
        [str(FOUNDRY / "cast"), "abi-encode", "f(uint64,uint64,bool)", "100", "216000",
         "true" if live else "false"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    out = subprocess.run(
        [str(FOUNDRY / "cast"), "send", "--rpc-url", url, "--private-key", ANVIL_KEY,
         "--json", "--create", bytecode + args[2:]],
        capture_output=True, text=True, check=True,
    ).stdout
    return json.loads(out)["contractAddress"]


class _FakeMainnet:
    """Only ``eth_blockNumber`` is used; answer a height before the entry block."""

    def __init__(self, head: int) -> None:
        self.head = head

    def _rpc(self, method, params):
        assert method == "eth_blockNumber"
        return hex(self.head)


def test_commits_on_anvil_and_reads_trial_from_event(anvil, commit):
    ledger = _deploy(anvil, live=True)
    submitter = CastSubmitter(
        ledger=ledger, rpc_url=anvil, private_key=ANVIL_KEY, expect_live=True,
        cast=str(FOUNDRY / "cast"), mainnet=_FakeMainnet(commit.entry_block - 100),
    )
    assert submitter.agent == ANVIL_ADDR

    receipt = submitter.submit(commit)

    assert receipt["mode"] == "chain"
    assert receipt["agent"] == ANVIL_ADDR
    assert receipt["trial_index"] == 1
    assert receipt["mainnet_head_before_send"] == commit.entry_block - 100
    assert submitter.is_signal_id_used(commit.signal_id)
    # Sending the same signal again is refused before any transaction.
    with pytest.raises(SubmitError, match="already committed"):
        submitter.submit(commit)


def test_refuses_the_wrong_ledger_mode(anvil):
    replay = _deploy(anvil, live=False)
    with pytest.raises(SubmitError, match="requireCommitBeforeEntry=False"):
        CastSubmitter(ledger=replay, rpc_url=anvil, private_key=ANVIL_KEY, expect_live=True,
                      cast=str(FOUNDRY / "cast"))


# -------------------------------------------------------------- fake cast


class _FakeSettlement:
    def __init__(self, live=True, used=False):
        self.live, self.used = live, used

    def _rpc(self, method, params):
        if method == "eth_chainId":
            return hex(11155111)
        data = params[0]["data"]
        if data == "0x" + keccak(text="requireCommitBeforeEntry()")[:4].hex():
            return "0x" + f"{int(self.live):064x}"
        assert data.startswith("0x" + keccak(text="isSignalIdUsed(bytes32)")[:4].hex())
        return "0x" + f"{int(self.used):064x}"

    def header(self, number):
        from verifier.types import BlockHeader
        return BlockHeader(chain_id=11155111, number=number, hash="0x" + "ab" * 32, timestamp=7)


def _fake_runner(stdout="", returncode=0, stderr=""):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[1:3] == ["wallet", "address"]:
            return subprocess.CompletedProcess(cmd, 0, ANVIL_ADDR + "\n", "")
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    run.calls = calls
    return run


def _submitter(runner, **kw):
    return CastSubmitter(
        ledger="0x" + "11" * 20, rpc_url="http://x", private_key=ANVIL_KEY,
        expect_live=kw.pop("expect_live", True), runner=runner,
        settlement=kw.pop("settlement", _FakeSettlement()), **kw,
    )


def test_entry_already_reached_sends_nothing(commit):
    runner = _fake_runner()
    sub = _submitter(runner, mainnet=_FakeMainnet(commit.entry_block))
    with pytest.raises(SubmitError, match="has reached entry block"):
        sub.submit(commit)
    assert not any(c[1] == "send" for c in runner.calls)


def test_entry_margin(commit):
    assert check_entry_pending(_FakeMainnet(commit.entry_block - 11), commit.entry_block,
                               margin=10) == commit.entry_block - 11
    with pytest.raises(SubmitError):
        check_entry_pending(_FakeMainnet(commit.entry_block - 10), commit.entry_block, margin=10)


def test_live_ledger_requires_a_mainnet_reader(commit):
    with pytest.raises(SubmitError, match="mainnet reader"):
        _submitter(_fake_runner()).submit(commit)


def test_reverted_transaction_is_an_error(commit):
    runner = _fake_runner(stdout=json.dumps({"status": "0x0", "transactionHash": "0xdead"}))
    sub = _submitter(runner, mainnet=_FakeMainnet(0))
    with pytest.raises(SubmitError, match="reverted"):
        sub.submit(commit)


def test_receipt_without_the_event_is_an_error(commit):
    runner = _fake_runner(stdout=json.dumps(
        {"status": "0x1", "transactionHash": "0xbeef", "blockNumber": "0x5", "logs": []}
    ))
    sub = _submitter(runner, mainnet=_FakeMainnet(0))
    with pytest.raises(SubmitError, match="emitted 0 SignalCommitted"):
        sub.submit(commit)


def test_header_lag_after_receipt_is_retried():
    """2026-11-26: the RPC returned the receipt, then ``null`` for its block."""
    from verifier.chain import DataUnavailable

    class Lagging(_FakeSettlement):
        misses = 2

        def header(self, number):
            if self.misses:
                self.misses -= 1
                raise DataUnavailable("no header")
            return super().header(number)

    waits = []
    settlement = Lagging()
    sub = _submitter(_fake_runner(), settlement=settlement, sleep=waits.append)
    assert sub._header_after_receipt(5).number == 5
    assert len(waits) == 2

    never = Lagging()
    never.misses = 99
    sub = _submitter(_fake_runner(), settlement=never, sleep=waits.append)
    with pytest.raises(DataUnavailable):
        sub._header_after_receipt(5, attempts=3)


def test_private_key_never_leaks_into_errors(commit):
    runner = _fake_runner(returncode=1, stderr=f"bad key {ANVIL_KEY} rejected")
    sub = _submitter(runner, mainnet=_FakeMainnet(0))
    with pytest.raises(SubmitError) as info:
        sub.submit(commit)
    assert ANVIL_KEY not in str(info.value)
    assert "<redacted>" in str(info.value)


def test_cast_is_given_the_exact_calldata(commit):
    runner = _fake_runner(returncode=1, stderr="stop here")
    sub = _submitter(runner, mainnet=_FakeMainnet(0))
    with pytest.raises(SubmitError):
        sub.submit(commit)
    send = next(c for c in runner.calls if c[1] == "send")
    assert send[send.index("--data") + 1] == "0x" + commit.calldata().hex()


@pytest.mark.skipif(shutil.which("true") is None, reason="posix only")
def test_rejects_non_address():
    with pytest.raises(ValueError):
        CastSubmitter(ledger="0x12", rpc_url="http://x", private_key="k", expect_live=True,
                      runner=_fake_runner(), settlement=_FakeSettlement())


# ------------------------------------------------- live_daily -> commit_live


def test_live_daily_output_commits_end_to_end(anvil, monkeypatch, tmp_path):
    """A real ``live_daily`` run directory, committed by ``commit_live`` to anvil."""
    from data import fetcher
    from scripts.live import commit_live, live_daily
    from tests.test_live_daily import LATEST, FakeChain

    monkeypatch.setattr(fetcher, "urlopen", FakeChain())
    monkeypatch.setattr(fetcher.time, "sleep", lambda _: None)
    provider = live_daily.LiveProvider("https://example.invalid", name="fake", rps=1e9)
    summary = live_daily.run(provider, output=tmp_path, cache=tmp_path / "c.sqlite",
                             storage="file:test")
    day = tmp_path / summary["day"]

    ledger = _deploy(anvil, live=True)
    submitter = CastSubmitter(
        ledger=ledger, rpc_url=anvil, private_key=ANVIL_KEY, expect_live=True,
        cast=str(FOUNDRY / "cast"), mainnet=_FakeMainnet(LATEST), entry_margin=10,
    )
    first = commit_live.commit_day(day, submitter, manifest_uri_base="https://example.org/i3")
    assert [r["status"] for r in first] == ["committed"] * len(summary["signals"])
    assert [r["trial_index"] for r in first] == list(range(1, len(first) + 1))

    stored = json.loads((day / "signals.json").read_text())
    for signal, result in zip(stored["signals"], first, strict=True):
        assert signal["commitment"]["tx_hash"] == result["tx_hash"]
        assert signal["commitment"]["args"]["manifest_uri"].startswith("https://example.org/i3/")
    assert (day / "signals.uncommitted.json").exists()

    # Re-running after success sends nothing.
    again = commit_live.commit_day(day, submitter, manifest_uri_base="https://example.org/i3")
    assert {r["status"] for r in again} == {"already committed"}
