"""Config: limits, prices and the lazy client (offline import)."""
from __future__ import annotations

import importlib
import sys

import agent.agent as agent_mod


def test_limits_and_prices_are_usable():
    assert isinstance(agent_mod.STEP_LIMIT, int) and agent_mod.STEP_LIMIT > 0
    assert isinstance(agent_mod.BUDGET_CAP_USD, float) and agent_mod.BUDGET_CAP_USD > 0
    assert agent_mod.MODEL == "gpt-6-luna"  # the model every recording used
    assert agent_mod.MAX_OUTPUT_TOKENS > 0  # per-call output ceiling for the worst-case estimate
    in_price, out_price = agent_mod.PRICES_PER_M[agent_mod.MODEL]
    assert in_price > 0 and out_price > 0  # per-token input and output prices


def test_client_is_lazy_and_needs_no_key_at_import(monkeypatch):
    # a fresh interpreter import without OPENAI_API_KEY must not construct a client
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    for name in [n for n in list(sys.modules) if n == "agent.agent"]:
        del sys.modules[name]
    fresh = importlib.import_module("agent.agent")
    assert fresh._client is None

    # constructing on demand works offline with a dummy key and is cached
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    built = fresh.client()
    assert built is fresh._client
