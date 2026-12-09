"""Live adapter: SDK response -> loop contract, offline through a stub client."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import pytest

from agent import agent as config
from agent.live import STAGE_FORMATS, cost_from_usage, make_live_transport
from agent.loop import run_agent
from strict_client import check_messages, strict_client

HYPOTHESIS_MESSAGES = [
    {"role": "system", "content": "instructions\n\nStage: hypothesis"},
    {"role": "user", "content": "q"},
]
CRITIQUE_MESSAGES = [
    {"role": "system", "content": "instructions\n\nStage: critique"},
    {"role": "user", "content": "q"},
]


@dataclass
class StubUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class StubMessage:
    content: str = ""


@dataclass
class StubChoice:
    message: StubMessage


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


def _client(content: str, prompt: int = 1000, completion: int = 500) -> StubClient:
    response = StubResponse(choices=[StubChoice(StubMessage(content))],
                            usage=StubUsage(prompt, completion))
    return StubClient(StubChat(StubCompletions(response)))


def _hypothesis_text(**over) -> str:
    payload = {"thought": "t", "category": "billing", "priority": "normal",
               "route": "billing_team", "confidence": 0.9}
    payload.update(over)
    return json.dumps(payload)


def _critique_text(**over) -> str:
    payload = {"thought": "t", "passed": True, "feedback": "ok"}
    payload.update(over)
    return json.dumps(payload)


def test_hypothesis_maps_to_the_loop_contract():
    transport = make_live_transport(client=_client(_hypothesis_text()))
    mapped = transport(HYPOTHESIS_MESSAGES)
    # 1000 prompt * 0.10/1M + 500 completion * 0.50/1M = 0.0001 + 0.00025
    assert mapped["cost"] == pytest.approx(0.00035)
    assert {k: v for k, v in mapped.items() if k != "cost"} == {
        "thought": "t", "type": "hypothesis",
        "hypothesis": {"category": "billing", "priority": "normal",
                       "route": "billing_team", "confidence": 0.9}}


def test_critique_maps_to_the_loop_contract():
    transport = make_live_transport(
        client=_client(_critique_text(passed=False, feedback="wrong team")))
    mapped = transport(CRITIQUE_MESSAGES)
    assert {k: v for k, v in mapped.items() if k != "cost"} == {
        "thought": "t", "type": "critique", "passed": False, "feedback": "wrong team"}


def test_a_critique_passed_only_when_true():
    transport = make_live_transport(client=_client(_critique_text(passed="yes")))
    assert transport(CRITIQUE_MESSAGES)["passed"] is False


def _walk_objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for value in node.values():
            yield from _walk_objects(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk_objects(value)


def test_stage_schemas_are_closed_objects_with_described_properties():
    # Structured Outputs needs every object closed (additionalProperties:
    # false) with every property listed in required
    assert set(STAGE_FORMATS) == {"hypothesis", "critique"}
    for stage, fmt in STAGE_FORMATS.items():
        assert fmt["type"] == "json_schema"
        assert fmt["json_schema"]["strict"] is True
        schema = fmt["json_schema"]["schema"]
        objects = list(_walk_objects(schema))
        assert objects, stage
        for obj in objects:
            assert obj.get("additionalProperties") is False
            assert set(obj.get("properties", {})) == set(obj.get("required", []))
        for name, prop in schema["properties"].items():
            assert prop.get("description"), f"{stage}.{name} carries no description"


def test_stage_schemas_name_exactly_the_stage_fields():
    hypothesis = STAGE_FORMATS["hypothesis"]["json_schema"]["schema"]["properties"]
    critique = STAGE_FORMATS["critique"]["json_schema"]["schema"]["properties"]
    assert set(hypothesis) == {"thought", "category", "priority", "route", "confidence"}
    assert set(critique) == {"thought", "passed", "feedback"}


def test_unpriced_model_fails_before_any_call():
    stub = _client(_hypothesis_text())
    # the price is validated while building the transport: no client use, no call
    with pytest.raises(ValueError, match="no price configured for model 'future-model'"):
        make_live_transport(client=stub, model="future-model")
    assert stub.chat.completions.calls == []  # the stub was never touched


def test_cost_from_usage_still_fails_for_unpriced_model():
    with pytest.raises(ValueError, match="future-model"):
        cost_from_usage(StubUsage(10, 10), "future-model")


def test_malformed_response_fails_loudly():
    transport = make_live_transport(client=_client("not json at all"))
    with pytest.raises(ValueError, match="non-JSON decision"):
        transport(HYPOTHESIS_MESSAGES)


def test_a_message_list_without_a_stage_marker_raises():
    stub = _client(_hypothesis_text())
    transport = make_live_transport(client=stub)
    with pytest.raises(ValueError, match="no stage marker"):
        transport([{"role": "system", "content": "instructions"},
                   {"role": "user", "content": "q"}])
    assert stub.chat.completions.calls == []  # refused before any request


def test_each_stage_sends_its_own_strict_schema():
    for messages, content, stage in (
        (HYPOTHESIS_MESSAGES, _hypothesis_text(), "hypothesis"),
        (CRITIQUE_MESSAGES, _critique_text(), "critique"),
    ):
        stub = _client(content)
        make_live_transport(client=stub)(messages)
        kwargs = stub.chat.completions.calls[0]
        assert kwargs["response_format"] == STAGE_FORMATS[stage]
        assert kwargs["messages"] == messages  # sent as is
        assert kwargs["model"] == config.MODEL
        assert kwargs["reasoning_effort"] == config.REASONING_EFFORT


def test_request_carries_the_output_token_cap():
    stub = _client(_hypothesis_text())
    make_live_transport(client=stub)(HYPOTHESIS_MESSAGES)
    assert stub.chat.completions.calls[0]["max_completion_tokens"] == config.MAX_OUTPUT_TOKENS


def test_reasoning_effort_sent_when_set(monkeypatch):
    monkeypatch.setattr(config, "REASONING_EFFORT", "low")
    stub = _client(_hypothesis_text())
    make_live_transport(client=stub)(HYPOTHESIS_MESSAGES)
    assert stub.chat.completions.calls[0]["reasoning_effort"] == "low"


def test_reasoning_effort_omitted_when_none(monkeypatch):
    monkeypatch.setattr(config, "REASONING_EFFORT", None)
    stub = _client(_hypothesis_text())
    make_live_transport(client=stub)(HYPOTHESIS_MESSAGES)
    assert "reasoning_effort" not in stub.chat.completions.calls[0]


def test_none_client_falls_back_to_the_lazy_config_client(monkeypatch):
    stub = _client(_hypothesis_text(category="general", route="general_queue"))
    monkeypatch.setattr(config, "_client", stub)
    transport = make_live_transport()
    assert transport(HYPOTHESIS_MESSAGES)["hypothesis"]["category"] == "general"


def test_live_transport_drives_the_real_loop():
    client = strict_client([
        _hypothesis_text(category="general", priority="low", route="general_queue"),
        _critique_text(),
    ])
    result = run_agent(
        "q", transport=make_live_transport(client=client),
        tool_runner=lambda name, args: {"ok": True},
    )
    assert result.stop_reason == "completed"
    assert "general_queue" in result.final_answer
    assert result.spend == pytest.approx(0.0007)


def test_the_loops_requests_pass_the_strict_chat_history_rules():
    # a hypothesis and then a critique through the full live transport:
    # every request must pass the four history rules in tests/strict_client.py
    client = strict_client([_hypothesis_text(), _critique_text()])
    result = run_agent(
        "q",
        transport=make_live_transport(client=client),
        tool_runner=lambda name, args: "Billing policy: refunds 9-5",
    )
    assert result.stop_reason == "completed"
    assert "billing_team" in result.final_answer
    assert len(client.chat.completions.calls) == 2
    second = client.chat.completions.calls[1]["messages"]
    assert any(m["content"].startswith("Tool result: ") and "Billing policy" in m["content"]
               for m in second)


def test_strict_stub_rejects_a_tool_message_without_tool_calls():
    with pytest.raises(ValueError, match="tool message must follow"):
        check_messages([
            {"role": "system", "content": "instructions"},
            {"role": "user", "content": "q"},
            {"role": "tool", "content": "the result"},
        ])
