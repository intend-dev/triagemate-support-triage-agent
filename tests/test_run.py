"""agent.run: --live records a run on a given request (stub client);
--replay replays a recording through the real tools and guards."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from agent import live as live_mod
from agent import replay as replay_mod
from agent.run import main as run_main
from strict_client import strict_client


@dataclass
class StubMessage:
    content: str


@dataclass
class StubChoice:
    message: StubMessage


@dataclass
class StubUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class StubResponse:
    choices: list
    usage: StubUsage = field(default_factory=StubUsage)


@dataclass
class StubCompletions:
    response: StubResponse
    calls: list = field(default_factory=list)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


@dataclass
class StubChat:
    completions: StubCompletions


@dataclass
class StubClient:
    chat: StubChat


def _stub() -> StubClient:
    payload = json.dumps({"thought": "t", "category": "billing", "priority": "normal",
                          "route": "billing_team", "confidence": 0.9})
    response = StubResponse(choices=[StubChoice(StubMessage(payload))],
                            usage=StubUsage(1000, 500))
    return StubClient(StubChat(StubCompletions(response)))


@pytest.fixture()
def offline_stub(monkeypatch, tmp_path: Path):
    """No key, no network: stub client injected, recordings under tmp_path."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(live_mod.config, "_client", _stub())
    monkeypatch.setattr(replay_mod, "RUNS_DIR", tmp_path)
    return tmp_path


def test_live_records_a_run(offline_stub, capsys, monkeypatch):
    client = strict_client([
        json.dumps({"thought": "t", "category": "billing", "priority": "normal",
                    "route": "billing_team", "confidence": 0.9}),
        json.dumps({"thought": "t", "passed": True, "feedback": "ok"}),
    ])
    monkeypatch.setattr(live_mod.config, "_client", client)
    rc = run_main(["--live", "stubrun",
                   "--request", "My invoice shows a charge I do not recognise."])
    assert rc == 0
    recording = offline_stub / "stubrun.jsonl"
    assert recording.exists()
    lines = [json.loads(l) for l in recording.read_text(encoding="utf-8").splitlines() if l]
    assert len(lines) == 2  # hypothesis, then critique
    assert lines[0]["response"]["type"] == "hypothesis"
    user = [m for m in lines[0]["request"] if m["role"] == "user"]
    assert user == [{"role": "user",
                     "content": "<untrusted>My invoice shows a charge I do not "
                                "recognise.</untrusted>"}]
    # 1000 prompt * 0.10/1M + 500 completion * 0.50/1M = 0.00035
    assert lines[0]["cost"] == pytest.approx(0.00035)
    out = capsys.readouterr().out
    assert "billing_team" in out
    assert "recorded" in out


def test_live_failure_after_a_call_sets_the_partial_aside(offline_stub, capsys, monkeypatch):
    client = strict_client([
        json.dumps({"thought": "t", "category": "billing", "priority": "normal",
                    "route": "billing_team", "confidence": 0.9}),
        "not json",
    ])
    monkeypatch.setattr(live_mod.config, "_client", client)
    rc = run_main(["--live", "partial",
                   "--request", "My invoice shows a charge I do not recognise."])
    assert rc == 2
    assert "non-JSON" in capsys.readouterr().err
    assert not (offline_stub / "partial.jsonl").exists()
    failed = offline_stub / "partial.jsonl.failed"
    assert failed.exists()
    lines = [json.loads(line) for line in failed.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1
    assert lines[0]["response"]["type"] == "hypothesis"
    # the name is free again
    retry = strict_client([
        json.dumps({"thought": "t", "category": "billing", "priority": "normal",
                    "route": "billing_team", "confidence": 0.9}),
        json.dumps({"thought": "t", "passed": True, "feedback": "ok"}),
    ])
    monkeypatch.setattr(live_mod.config, "_client", retry)
    rc = run_main(["--live", "partial",
                   "--request", "My invoice shows a charge I do not recognise."])
    assert rc == 0
    assert (offline_stub / "partial.jsonl").exists()


def test_live_refuses_an_existing_name_before_any_call(offline_stub, capsys):
    recording = offline_stub / "taken.jsonl"
    recording.write_text('{"existing": true}\n', encoding="utf-8")
    stub = live_mod.config._client

    rc = run_main(["--live", "taken",
                   "--request", "My invoice shows a charge I do not recognise."])

    assert rc != 0
    assert "never appended" in capsys.readouterr().err
    assert stub.chat.completions.calls == []  # no call was made
    assert recording.read_text(encoding="utf-8") == '{"existing": true}\n'  # untouched


def test_live_without_request_is_refused(offline_stub):
    stub = live_mod.config._client

    with pytest.raises(SystemExit):
        run_main(["--live", "norquest"])

    assert stub.chat.completions.calls == []  # no call was made


def test_replay_runs_the_recorded_request_through_tools_and_validates(
        tmp_path, monkeypatch, capsys):
    runs = tmp_path / "runs" / "set"
    runs.mkdir(parents=True)
    (runs / "r1.jsonl").write_text(
        "\n".join([
            json.dumps({
                "request": [{"role": "system", "content": "s"},
                            {"role": "user",
                             "content": "<untrusted>Is ACC-1007 locked?</untrusted>"}],
                "response": {
                    "type": "hypothesis", "thought": "account lock", "cost": 0.0,
                    "hypothesis": {"category": "account", "priority": "urgent",
                                   "route": "account_ops", "confidence": 0.9},
                },
                "cost": 0.0,
            }),
            json.dumps({
                "request": [],
                "response": {"type": "critique", "thought": "the tool says locked",
                             "passed": True, "feedback": "ok", "cost": 0.0},
                "cost": 0.0,
            }),
        ]) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(replay_mod, "RUNS_DIR", tmp_path / "runs")
    rc = run_main(["--replay", "set/r1"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "request: Is ACC-1007 locked?" in out
    assert "'status': 'locked'" in out  # the real tool ran
    assert '"route":"account_ops"' in out  # the decision validated


def test_replay_of_a_missing_recording_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(replay_mod, "RUNS_DIR", tmp_path)
    rc = run_main(["--replay", "nope"])
    assert rc == 2
    assert "no recording named" in capsys.readouterr().err


def test_live_critique_request_carries_the_dispatched_tool_results(offline_stub, monkeypatch, capsys):
    # the strict stub client checks the four history rules in
    # tests/strict_client.py on every request the live transport sends
    client = strict_client([
        json.dumps({"thought": "t", "category": "billing", "priority": "normal",
                    "route": "billing_team", "confidence": 0.9}),
        json.dumps({"thought": "t", "passed": True, "feedback": "ok"}),
    ])
    monkeypatch.setattr(live_mod.config, "_client", client)

    rc = run_main(["--live", "toolrun",
                   "--request", "My invoice shows a charge I do not recognise."])

    assert rc == 0
    out = capsys.readouterr().out
    assert "state=tools" in out
    assert "billing_team" in out
    assert "recorded" in out
    records = [json.loads(line) for line
               in (offline_stub / "toolrun.jsonl").read_text(
                   encoding="utf-8").splitlines() if line]
    assert len(records) == 2  # hypothesis, then critique
    assert records[0]["response"]["type"] == "hypothesis"
    tool_msg = records[1]["request"][-1]
    assert tool_msg["role"] == "user"
    assert "Billing policy" in tool_msg["content"]
    assert records[1]["cost"] == pytest.approx(0.00035)
    sent = client.chat.completions.calls[1]["messages"]
    assert all(m["role"] != "tool" for m in sent)
    assert any("Billing policy" in m["content"] for m in sent)
