"""The three commands an operator or an examiner actually types.

The CLI is the deliverable's public interface (plan.md §E.5: "CLI 验证报告"), so it
is tested through ``main(argv)`` rather than by calling the internals — a broken
argument name is a broken deliverable even when every module works.
"""

from __future__ import annotations

import json

from verifier import cli
from verifier.demo import DATA_CHAIN_ID, SETTLEMENT_CHAIN_ID, build

CONTRACT = "0x" + "5e" * 20


def test_demo_runs_end_to_end_and_writes_a_report(tmp_path) -> None:
    out = tmp_path / "demo"
    assert cli.main(["demo", "--out", str(out), "--quiet"]) == 0

    report = json.loads((out / "report.json").read_text("utf-8"))
    assert report["verdict"] == "complete"
    assert report["failure_code"] is None
    summary = json.loads((out / "summary.json").read_text("utf-8"))
    assert summary["v_complete"] == 1.0


def test_index_then_verify(tmp_path, capsys) -> None:
    scenario = build(tmp_path / "scenario")
    events = tmp_path / "events.jsonl"
    deploy = scenario.commitment.committed_at_block

    # `index --to-block` must cover the commit block; the verifier still checks the
    # data chain independently, so an off-by-one here shows up as "no events".
    assert (
        cli.main(
            [
                "index",
                "--recording",
                str(tmp_path / "scenario" / "chain-recording.json"),
                "--address",
                CONTRACT,
                "--deploy-block",
                str(deploy),
                "--to-block",
                str(deploy),
                "--out",
                str(events),
            ]
        )
        == 0
    )
    assert events.read_text("utf-8").count("\n") == 1

    summary = tmp_path / "summary.json"
    code = cli.main(
        [
            "verify",
            "--bundle",
            str(tmp_path / "scenario" / "bundle"),
            "--recording",
            str(tmp_path / "scenario" / "chain-recording.json"),
            "--events",
            str(events),
            "--summary",
            str(summary),
            "--quiet",
        ]
    )
    assert code == 0
    assert json.loads(summary.read_text("utf-8"))["complete"] == 1
    capsys.readouterr()


def test_reproduce_indexes_from_the_deploy_block(tmp_path) -> None:
    scenario = build(tmp_path / "scenario")
    deploy = scenario.commitment.committed_at_block
    out = tmp_path / "reproduction.json"

    code = cli.main(
        [
            "reproduce",
            "--bundle",
            str(tmp_path / "scenario" / "bundle"),
            "--recording",
            str(tmp_path / "scenario" / "chain-recording.json"),
            "--address",
            CONTRACT,
            "--deploy-block",
            str(deploy),
            "--to-block",
            str(deploy),
            "--out",
            str(out),
            "--quiet",
        ]
    )
    assert code == 0
    payload = json.loads(out.read_text("utf-8"))
    assert payload["scanned"]["commitments"] == 1
    assert payload["complete"] == 1
    assert payload["chain_source"]


def test_verify_reports_a_nonzero_exit_when_a_signal_fails(tmp_path) -> None:
    scenario = build(tmp_path / "scenario")
    signal_path = tmp_path / "scenario" / "bundle" / "artifacts" / "signal.json"
    payload = json.loads(signal_path.read_text("utf-8"))
    payload["confidence"] = round(payload["confidence"] + 0.2, 6)
    signal_path.write_text(json.dumps(payload), encoding="utf-8")

    events = tmp_path / "events.jsonl"
    events.write_text(
        json.dumps(scenario.commitment.to_dict()) + "\n", encoding="utf-8"
    )
    assert (
        cli.main(
            [
                "verify",
                "--bundle",
                str(tmp_path / "scenario" / "bundle"),
                "--recording",
                str(tmp_path / "scenario" / "chain-recording.json"),
                "--events",
                str(events),
                "--quiet",
            ]
        )
        == 1
    )


def test_verify_without_a_chain_source_fails_cleanly(tmp_path, capsys) -> None:
    events = tmp_path / "events.jsonl"
    events.write_text("", encoding="utf-8")
    code = cli.main(["verify", "--bundle", str(tmp_path), "--events", str(events)])
    assert code == 2
    assert "chain source" in capsys.readouterr().err


def test_recording_carries_both_chains(tmp_path) -> None:
    build(tmp_path / "scenario")
    payload = json.loads((tmp_path / "scenario" / "chain-recording.json").read_text("utf-8"))
    assert set(payload["chains"]) == {str(DATA_CHAIN_ID), str(SETTLEMENT_CHAIN_ID)}


def test_verify_keeps_an_https_bundle_url_intact(tmp_path, monkeypatch) -> None:
    """``--bundle https://...`` must reach ``open_bundle`` unchanged.

    It used to be parsed as a ``Path``, which collapses ``https://`` to
    ``https:/``; ``Bundle.open`` then looked for a local directory and every
    published (live) bundle failed with "missing bundle directory".
    """
    url = "https://example.invalid/live/2026-11-18/bundles/X/manifest.json"
    seen: list = []

    def fake_open(location):
        seen.append(location)
        raise cli.MissingArtifact("stop here")

    monkeypatch.setattr(cli, "open_bundle", fake_open)
    scenario = build(tmp_path / "scenario")
    recording = str(tmp_path / "scenario" / "chain-recording.json")
    deploy = str(scenario.commitment.committed_at_block)
    events = tmp_path / "events.jsonl"
    assert (
        cli.main(["index", "--recording", recording, "--address", CONTRACT,
                  "--deploy-block", deploy, "--to-block", deploy, "--out", str(events)])
        == 0
    )
    cli.main(["verify", "--bundle", url, "--events", str(events),
              "--recording", recording, "--quiet"])
    assert seen == [url]
