"""The real ``LedgerSubmitter``: sign and send ``commitSignal`` on Sepolia.

``verifier.ledger`` turns a signal into the eleven ledger arguments and their
calldata; ``RecordingSubmitter`` (``agent/orchestrator.py``) pretends to send them.
This module is the missing layer between the two: it signs, sends, waits for the
receipt and reads ``trialIndex`` back from the ``SignalCommitted`` event.

Why ``cast`` and not a Python signer. Foundry is already the project's contract
toolchain (it deployed the ledger), and the Python environment has no secp256k1
signer. Shelling out to ``cast send --data <calldata>`` keeps the bytes that are
sent identical to the bytes ``ChainCommit.calldata()`` produces and tests. The
private key is passed to ``cast`` and nowhere else: it never appears in a return
value, a log line or an exception message.

Why the receipt is re-checked. A transaction can succeed without doing what the
caller meant (wrong address, a proxy, a different contract at that address). The
submitter therefore insists on exactly one ``SignalCommitted`` log *from the
ledger address* whose ``signal_id`` is the one it sent, and returns the event's
``trialIndex`` rather than a locally counted one.

The two-chain caveat (live ledger). ``SignalLedger`` compares Sepolia's
``block.number`` with ``entryBlock``, which is a *mainnet* height. Mainnet is
far ahead of Sepolia, so on-chain ``COMMITTED_AFTER_ENTRY`` can never fire and
proves nothing here. ``check_entry_pending`` is the off-chain guard that does: it
refuses to send once the mainnet head has reached the entry block, and the
returned receipt records both heads so the ordering can be audited from
timestamps afterwards.
"""

from __future__ import annotations

import json
import subprocess
import time
from collections.abc import Callable, Sequence
from typing import Any, Final

from eth_utils import keccak

from .chain import DataUnavailable, JsonRpcChain
from .commitment import SIGNAL_COMMITTED_TOPIC0, decode_commit_signal_log
from .ledger import ChainCommit

__all__ = [
    "SEPOLIA_CHAIN_ID",
    "CastSubmitter",
    "SubmitError",
    "check_entry_pending",
]

SEPOLIA_CHAIN_ID: Final[int] = 11_155_111

Runner = Callable[..., subprocess.CompletedProcess]


class SubmitError(RuntimeError):
    """A commitment was not sent, or was sent and did not do what was intended."""


def check_entry_pending(mainnet: JsonRpcChain, entry_block: int, *, margin: int = 0) -> int:
    """Return the mainnet head; raise unless it is still before ``entry_block - margin``.

    This is the live claim ``commit <= entry`` checked where it can actually fail:
    on the data chain, before the transaction is sent.
    """
    head = int(mainnet._rpc("eth_blockNumber", []), 16)
    if head >= entry_block - margin:
        raise SubmitError(
            f"mainnet head {head} has reached entry block {entry_block} "
            f"(margin {margin}); committing now would not precede entry"
        )
    return head


class CastSubmitter:
    """Send ``commitSignal`` with ``cast send`` and return the on-chain receipt.

    ``expect_live`` pins which ledger this submitter may write to: the
    constructor reads ``requireCommitBeforeEntry()`` from the deployed contract
    and refuses to continue if it differs, because a replay signal on the live
    ledger (or the reverse) is the mistake ``docs/sepolia_deployment.md`` warns
    about.
    """

    def __init__(
        self,
        *,
        ledger: str,
        rpc_url: str,
        private_key: str,
        expect_live: bool,
        cast: str = "cast",
        chain_id: int = SEPOLIA_CHAIN_ID,
        timeout: float = 180.0,
        runner: Runner = subprocess.run,
        settlement: JsonRpcChain | None = None,
        mainnet: JsonRpcChain | None = None,
        entry_margin: int = 0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not (ledger.startswith("0x") and len(ledger) == 42):
            raise ValueError(f"not an address: {ledger!r}")
        if not private_key:
            raise ValueError("private_key is empty")
        self.ledger = ledger.lower()
        self.rpc_url = rpc_url
        self._key = private_key
        self.cast = cast
        self.chain_id = chain_id
        self.timeout = timeout
        self._run = runner
        self._sleep = sleep
        self.settlement = settlement or JsonRpcChain(rpc_url, chain_id=chain_id, name="settlement")
        self.mainnet = mainnet
        self.entry_margin = entry_margin

        actual = int(self.settlement._rpc("eth_chainId", []), 16)
        if actual != chain_id:
            raise SubmitError(f"settlement RPC serves chain {actual}, expected {chain_id}")
        live = self._call_bool("requireCommitBeforeEntry()")
        if live != expect_live:
            raise SubmitError(
                f"ledger {ledger} has requireCommitBeforeEntry={live}, expected {expect_live}"
            )
        self.live = live
        self.agent = self._cast(["wallet", "address", "--private-key", self._key]).strip().lower()

    # ------------------------------------------------------------- reading

    def _call_bool(self, signature: str) -> bool:
        data = "0x" + keccak(text=signature)[:4].hex()
        result = self.settlement._rpc("eth_call", [{"to": self.ledger, "data": data}, "latest"])
        if not isinstance(result, str) or len(result) != 66:
            raise SubmitError(f"{self.ledger} did not answer {signature}; is it the ledger?")
        return int(result, 16) != 0

    def is_signal_id_used(self, signal_id: str) -> bool:
        selector = keccak(text="isSignalIdUsed(bytes32)")[:4].hex()
        word = signal_id.removeprefix("0x").rjust(64, "0")
        result = self.settlement._rpc(
            "eth_call", [{"to": self.ledger, "data": "0x" + selector + word}, "latest"]
        )
        return int(result, 16) != 0

    # ------------------------------------------------------------- sending

    def _cast(self, args: Sequence[str]) -> str:
        """Run ``cast``; on failure report stderr only, never the argument list."""
        try:
            done = self._run(
                [self.cast, *args],
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise SubmitError(f"cast {args[0]} timed out after {self.timeout}s") from None
        except OSError as exc:
            raise SubmitError(f"cannot run cast: {exc.strerror}") from None
        if done.returncode != 0:
            message = (done.stderr or done.stdout or "").replace(self._key, "<redacted>")
            raise SubmitError(f"cast {args[0]} failed: {message.strip()[-2000:]}")
        return done.stdout

    def submit(self, commit: ChainCommit) -> dict[str, Any]:
        mainnet_head = None
        if self.live:
            if self.mainnet is None:
                raise SubmitError("the live ledger needs a mainnet reader to check entry timing")
            mainnet_head = check_entry_pending(
                self.mainnet, commit.entry_block, margin=self.entry_margin
            )
        if self.is_signal_id_used(commit.signal_id):
            raise SubmitError(f"signal {commit.signal_id} is already committed on {self.ledger}")

        out = self._cast(
            [
                "send",
                self.ledger,
                "--data",
                "0x" + commit.calldata().hex(),
                "--rpc-url",
                self.rpc_url,
                "--private-key",
                self._key,
                "--json",
            ]
        )
        try:
            receipt = json.loads(out)
        except json.JSONDecodeError:
            raise SubmitError(f"cast send printed no receipt: {out[:500]!r}") from None
        return self._read_receipt(receipt, commit, mainnet_head)

    def _header_after_receipt(self, block: int, attempts: int = 10, wait: float = 3.0):
        """The header of the block a receipt names. A load-balanced RPC can hand out
        the receipt before the node answering ``eth_getBlockByNumber`` has that block
        (2026-11-26: ``null`` for the block just mined), so retry for a while. The
        transaction is already on chain at this point; raising loses its record."""
        for attempt in range(attempts):
            try:
                return self.settlement.header(block)
            except DataUnavailable:
                if attempt == attempts - 1:
                    raise
                self._sleep(wait)
        raise AssertionError("unreachable")

    def _read_receipt(
        self, receipt: dict[str, Any], commit: ChainCommit, mainnet_head: int | None
    ) -> dict[str, Any]:
        tx_hash = receipt.get("transactionHash")
        if str(receipt.get("status")) not in ("0x1", "1"):
            raise SubmitError(f"transaction {tx_hash} reverted")
        events = [
            decode_commit_signal_log(log)
            for log in receipt.get("logs") or []
            if str(log.get("address", "")).lower() == self.ledger
            and (log.get("topics") or [""])[0].lower() == SIGNAL_COMMITTED_TOPIC0
        ]
        if len(events) != 1:
            raise SubmitError(f"transaction {tx_hash} emitted {len(events)} SignalCommitted logs")
        event = events[0]
        if event["signal_id"] != commit.signal_id.lower():
            raise SubmitError(
                f"event signal_id {event['signal_id']} != sent {commit.signal_id}"
            )
        if event["agent"] != self.agent:
            raise SubmitError(f"event agent {event['agent']} != signer {self.agent}")
        block = int(str(receipt["blockNumber"]), 0)
        header = self._header_after_receipt(block)
        return {
            "mode": "chain",
            "chain_id": self.chain_id,
            "ledger": self.ledger,
            "live": self.live,
            "agent": self.agent,
            "tx_hash": str(tx_hash).lower(),
            "block": block,
            "block_hash": header.hash,
            "timestamp": header.timestamp,
            "trial_index": event["trial_index"],
            "gas_used": int(str(receipt.get("gasUsed", "0x0")), 0),
            "mainnet_head_before_send": mainnet_head,
        }
