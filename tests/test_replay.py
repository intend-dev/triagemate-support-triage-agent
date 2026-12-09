"""Record/replay: writer shape, name resolution, offline reproduction."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent import replay as replay_mod
from agent.loop import run_agent


def test_recording_writer_appends_one_record_per_call(tmp_path: Path):
    calls = iter([
        {"type": "critique", "passed": True, "feedback": "a", "thought": "t", "cost": 0.01},
    ])

    def live(messages):
        return next(calls)

    wrapped = replay_mod.record("tmp_run", live, runs_dir=tmp_path)
    assert wrapped([{"role": "user", "content": "q"}])["feedback"] == "a"
    path = tmp_path / "tmp_run.jsonl"
    lines = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l]
    assert len(lines) == 1
    assert lines[0]["request"] == [{"role": "user", "content": "q"}]
    assert lines[0]["response"]["feedback"] == "a"
    assert lines[0]["cost"] == 0.01


def test_recording_to_an_existing_name_is_refused(tmp_path: Path):
    path = tmp_path / "taken.jsonl"
    path.write_text('{"existing": true}\n', encoding="utf-8")

    def live(messages):
        return {"type": "critique", "passed": True, "feedback": "a", "thought": "t", "cost": 0.0}

    with pytest.raises(FileExistsError, match="never appended"):
        replay_mod.record("taken", live, runs_dir=tmp_path)
    # no record was appended: the file is untouched
    assert path.read_text(encoding="utf-8") == '{"existing": true}\n'


def test_raising_transport_leaves_no_file_and_frees_the_name(tmp_path: Path):
    def broken(messages):
        raise RuntimeError("proxy rejected the request")

    wrapped = replay_mod.record("failed", broken, runs_dir=tmp_path)
    with pytest.raises(RuntimeError):
        wrapped([{"role": "user", "content": "q"}])
    assert not (tmp_path / "failed.jsonl").exists()  # no stray 0-byte file

    # the name can be recorded again afterwards
    calls = iter([{"type": "critique", "passed": True, "feedback": "a", "thought": "t", "cost": 0.01}])
    again = replay_mod.record("failed", lambda m: next(calls), runs_dir=tmp_path)
    assert again([])["feedback"] == "a"
    lines = (tmp_path / "failed.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


def test_replay_serves_recorded_responses_in_order(tmp_path: Path, monkeypatch):
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "multi.jsonl").write_text(
        "\n".join([
            json.dumps({"response": {"type": "hypothesis", "hypothesis": {"category": "general"}, "thought": "t1", "cost": 0.01}, "cost": 0.01}),
            json.dumps({"response": {"type": "critique", "passed": True, "feedback": "done", "thought": "t2", "cost": 0.02}, "cost": 0.02}),
        ]) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(replay_mod, "RUNS_DIR", runs)
    transport = replay_mod.replay("multi")
    assert transport([])["type"] == "hypothesis"
    assert transport([])["feedback"] == "done"
    with pytest.raises(replay_mod.ReplayExhausted):
        transport([])


def test_replayed_run_reproduces_the_recorded_run_offline(tmp_path: Path, monkeypatch):
    # no key, no network: write a scripted recording, replay it through the
    # real loop, and check the answer, the first thought and the spend
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    recorded = tmp_path / "demo_run.jsonl"
    live = iter([
        {"type": "hypothesis", "thought": "same thought", "cost": 0.0042,
         "hypothesis": {"category": "general", "priority": "low",
                        "route": "general_queue", "confidence": 0.9}},
        {"type": "critique", "thought": "checked", "passed": True,
         "feedback": "ok", "cost": 0.0},
    ])

    def live_transport(messages):
        return next(live)

    with recorded.open("w", encoding="utf-8") as stream:
        for _ in range(2):
            response = live_transport([])
            stream.write(json.dumps({
                "request": messages_of(response), "response": response,
                "cost": response["cost"],
            }) + "\n")

    monkeypatch.setattr(replay_mod, "RUNS_DIR", tmp_path)
    replayed = replay_mod.replay("demo_run")
    result = run_agent(
        "q", transport=replayed, tool_runner=lambda name, args: {"ok": True},
    )
    assert result.final_answer is not None and "general_queue" in result.final_answer
    assert result.steps[0].thought == "same thought"
    assert result.spend == pytest.approx(0.0042)


def messages_of(response):  # helper for the shape the writer would store
    return [{"role": "user", "content": "q"}]
