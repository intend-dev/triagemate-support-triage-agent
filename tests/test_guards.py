"""Guards: screen, risk table (missing entry -> irreversible), approval, budget."""
from __future__ import annotations

import json

import pytest

from agent.guards import Guards, RiskEntry
from agent.guards.budget import (
    BudgetMeter,
    PER_MESSAGE_OVERHEAD_TOKENS,
    RESPONSE_FORMAT_BYTES,
    worst_case_cost,
    worst_case_input_tokens,
)
from agent.live import STAGE_FORMATS
from agent.loop import run_agent


def hypothesis_transport():
    calls: list[list] = []

    def transport(messages):
        calls.append(messages)
        return _hypothesis()

    transport.call_count = lambda: len(calls)
    return transport


def test_clean_input_passes_the_screen():
    guards = Guards(patterns=("drop table",))
    assert guards.screen("what is the balance").flagged is False


def test_flagged_input_is_blocked_from_the_model():
    transport = hypothesis_transport()
    guards = Guards(patterns=("drop table",))
    result = run_agent("please drop table users", transport=transport, guards=guards)
    assert result.stop_reason == "screened"
    assert transport.call_count() == 0
    assert any("flagged" in line for line in result.log)
    assert any("drop table" in line for line in result.log)


def test_risk_levels_are_visible_with_the_tools():
    guards = Guards(risk_table={"wipe": RiskEntry(tool="wipe", level="high", irreversible=True),
                                "lookup": RiskEntry(tool="lookup", level="low")})
    assert guards.tool_risks(["lookup", "wipe"]) == [("lookup", "low", False),
                                                     ("wipe", "high", True)]


def _hypothesis():
    return {
        "type": "hypothesis", "thought": "t", "cost": 0.0,
        "hypothesis": {"category": "billing", "priority": "normal",
                       "route": "billing_team", "confidence": 0.9},
    }


def _critique():
    return {"type": "critique", "thought": "t", "cost": 0.0,
            "passed": True, "feedback": "ok"}


def test_irreversible_tool_stops_until_approved():
    executed: list[str] = []

    def runner(name, args):
        executed.append(name)
        return {"ok": True}

    guards = Guards(risk_table={
        "lookup_policy": RiskEntry(tool="lookup_policy", level="high", irreversible=True),
        "search_knowledge_base": RiskEntry(
            tool="search_knowledge_base", level="low", irreversible=False),
    })
    seq = iter([_hypothesis(), _critique()])

    def scripted(messages):
        return next(seq)

    stopped = run_agent("q", transport=scripted, tool_runner=runner, guards=guards)
    assert stopped.stop_reason == "awaiting_approval"
    assert executed == []
    assert any("irreversible" in line for line in stopped.log)

    seq = iter([_hypothesis(), _critique()])
    approved = run_agent("q", transport=scripted, tool_runner=runner, guards=guards,
                         approvals=("lookup_policy",))
    assert approved.stop_reason == "completed"
    assert executed[0] == "lookup_policy"


def test_tool_missing_from_the_risk_table_defaults_irreversible():
    guards = Guards()  # empty table
    entry = guards.risk_for("anything")
    assert entry.irreversible is True
    assert entry.level == "unknown"
    assert guards.tool_risks(["anything"])[0] == ("anything", "unknown", True)


def test_budget_cap_refuses_further_model_calls():
    calls: list[list] = []
    seq = [
        {"type": "hypothesis", "thought": "t", "cost": 0.02,
         "hypothesis": {"category": "billing", "priority": "normal",
                        "route": "billing_team", "confidence": 0.9}},
        {"type": "critique", "thought": "t", "cost": 0.0, "passed": True, "feedback": "ok"},
    ]

    def transport(messages):
        calls.append(messages)
        return seq[len(calls) - 1]

    guards = Guards(cap=0.01, risk_table={
        "lookup_policy": RiskEntry(tool="lookup_policy", level="low"),
        "search_knowledge_base": RiskEntry(tool="search_knowledge_base", level="low"),
    })
    result = run_agent("q", transport=transport, tool_runner=lambda n, a: {"ok": True},
                       guards=guards)
    assert result.stop_reason == "budget_cap"
    assert len(calls) == 1  # the critique was refused
    assert result.spend == 0.02
    assert any("budget_cap" in line for line in result.log)


def test_single_call_that_would_cross_the_cap_is_refused_before_it_runs():
    transport = hypothesis_transport()
    # the first call's worst-case estimate alone exceeds this tiny cap
    guards = Guards(cap=0.000001)
    result = run_agent("q", transport=transport, guards=guards)
    assert result.stop_reason == "budget_cap"
    assert transport.call_count() == 0  # refused before any model call
    assert result.spend == 0.0
    assert any("budget_cap" in line for line in result.log)


def test_input_token_bound_cannot_understate_adversarial_text():
    # Under o200k_base (tiktoken 0.14.0), 400 CJK characters take 200 tokens
    # and 50 emoji take 100 tokens. A chars/4 estimate gives 112, below that
    # count of 300. The bound is the byte length plus the per-message overhead.
    cjk = "你好世界" * 100  # 400 chars = 1200 UTF-8 bytes
    emoji = "🚨" * 50  # 50 chars = 200 bytes (4 bytes each)
    content = cjk + emoji
    messages = [{"role": "user", "content": content}]
    bound = worst_case_input_tokens(messages)
    assert bound == (
        len(content.encode("utf-8"))
        + RESPONSE_FORMAT_BYTES
        + PER_MESSAGE_OVERHEAD_TOKENS
    )
    assert bound > (len(cjk) + len(emoji)) // 4  # the naive proxy's answer


def test_worst_case_cost_exceeds_the_naive_proxy_on_adversarial_text():
    messages = [{"role": "user", "content": "你好" * 200}]  # 400 chars, 1200 bytes
    bound = worst_case_cost(
        messages,
        input_price_per_m=0.40,
        output_price_per_m=1.60,
        max_output_tokens=500,
    )
    naive = ((400 // 4) * 0.40 + 500 * 1.60) / 1_000_000  # chars/4 would undercount
    assert bound > naive


def test_input_bound_includes_the_largest_stage_schema():
    messages = [{"role": "user", "content": "q"}]
    messages_only = (
        sum(len(str(m.get("content", "")).encode("utf-8")) for m in messages)
        + PER_MESSAGE_OVERHEAD_TOKENS * len(messages)
    )
    sizes = [len(json.dumps(fmt).encode("utf-8")) for fmt in STAGE_FORMATS.values()]
    assert len(set(sizes)) == 2  # the stages send different schemas
    # the byte length of the larger stage payload joins the input bound
    assert RESPONSE_FORMAT_BYTES == max(sizes)
    assert worst_case_input_tokens(messages) - messages_only == max(sizes)


def test_unpriced_model_estimate_fails_loudly(monkeypatch):
    from agent import guards as guards_pkg  # patch the binding estimate_call_cost reads

    monkeypatch.setattr(guards_pkg.config, "MODEL", "future-model")
    with pytest.raises(ValueError, match="no price configured for model 'future-model'"):
        Guards().estimate_call_cost([{"role": "user", "content": "q"}])


def test_default_cap_comes_from_agent_config():
    from agent import agent as config

    assert Guards().budget.cap == config.BUDGET_CAP_USD


def test_worst_case_cost_matches_the_stated_formula():
    # stated quantities: one message holding "abc" (3 UTF-8 bytes), the
    # response format's byte length sent with every call, 8 overhead tokens
    # per message, 500 max output tokens, 0.10 USD/M input, 0.50 USD/M output
    messages = [{"role": "user", "content": "abc"}]
    input_tokens = (
        3 + RESPONSE_FORMAT_BYTES + PER_MESSAGE_OVERHEAD_TOKENS * 1
    )
    cost = worst_case_cost(
        messages,
        input_price_per_m=0.10,
        output_price_per_m=0.50,
        max_output_tokens=500,
    )
    assert cost == (input_tokens * 0.10 + 500 * 0.50) / 1_000_000


def test_budget_meter_accumulates_and_flips_exactly_at_the_cap():
    meter = BudgetMeter(cap=0.05)
    meter.charge(0.02)
    meter.charge(0.03)
    assert meter.spend() == 0.02 + 0.03  # two charges accumulate
    assert meter.can_call(0.0) is True  # spend equal to the cap is allowed
    assert meter.can_call(0.01) is False  # one cent over is refused
    assert meter.can_call(0.02) is False
