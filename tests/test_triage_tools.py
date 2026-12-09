"""Triage tools: deterministic mock data, strict schemas, loader discovery."""
from __future__ import annotations

from agent.loader import discover_tools
from agent.tooluse import validate_args
from agent.tools import (
    check_account_status, lookup_policy, prior_tickets, search_knowledge_base,
)


def test_known_topic_returns_its_policy():
    result = lookup_policy.run(lookup_policy.LookupPolicy(topic="billing"))
    assert result["policy"] == lookup_policy.POLICIES["billing"]["policy"]
    assert result["response_hours"] == 24


def test_unknown_topic_is_schema_invalid():
    assert validate_args(lookup_policy.schema, {"topic": "kubernetes"}) is None
    assert validate_args(lookup_policy.schema, {"topic": "hours"}) is None


def test_locked_account():
    result = check_account_status.run(
        check_account_status.CheckAccountStatus(account_id="ACC-1007"))
    assert result == {"account_id": "ACC-1007", "status": "locked"}


def test_active_account():
    result = check_account_status.run(
        check_account_status.CheckAccountStatus(account_id="ACC-1003"))
    assert result == {"account_id": "ACC-1003", "status": "active"}


def test_malformed_account_id_is_schema_invalid():
    for bad in ("acc-1007", "1007", "ACC-10a7", "ACC-", "ACCC-1007"):
        assert validate_args(check_account_status.schema, {"account_id": bad}) is None


def test_keyword_hits_include_whole_word_inflections():
    assert search_knowledge_base.run(
        search_knowledge_base.SearchKnowledgeBase(
            query="the dashboard is blank")) == [
        {"id": "kb-01", "title": "Dashboard fails to load"}]
    assert search_knowledge_base.run(
        search_knowledge_base.SearchKnowledgeBase(
            query="my exports are failing")) == [
        {"id": "kb-02", "title": "Exporting your data"}]
    assert search_knowledge_base.run(
        search_knowledge_base.SearchKnowledgeBase(
            query="locked out of my account")) == [
        {"id": "kb-05", "title": "Password resets and locked accounts"}]


def test_download_is_not_an_outage_hit():
    result = search_knowledge_base.run(
        search_knowledge_base.SearchKnowledgeBase(query="download"))
    ids = [m["id"] for m in result]
    assert ids == ["kb-02"]  # export article; the outage keyword `down` missed
    assert "kb-06" not in ids


def test_known_account_returns_its_prior_tickets():
    result = prior_tickets.run(prior_tickets.PriorTickets(account_id="ACC-8807"))
    assert result["account_id"] == "ACC-8807"
    assert result["tickets"][0]["ticket_id"] == "T-8807"


def test_unknown_account_returns_an_empty_ticket_list():
    result = prior_tickets.run(prior_tickets.PriorTickets(account_id="ACC-1003"))
    assert result == {"account_id": "ACC-1003", "tickets": []}


def test_discovered_tools_are_exactly_the_shipped_four():
    specs = {spec.name: spec for spec in discover_tools()}
    assert sorted(specs) == ["check_account_status", "lookup_policy",
                             "prior_tickets", "search_knowledge_base"]
    for spec in specs.values():
        assert spec.schema.model_config["strict"] is True
        assert spec.schema.model_config["extra"] == "forbid"
        assert callable(spec.fn)
