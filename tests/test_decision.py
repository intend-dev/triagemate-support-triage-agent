"""Decision validator: strict model, route table, evidence rule, human review."""
from __future__ import annotations

import json

from agent.decision import Decision, DecisionReview, validate_decision


def _decision_text(**over) -> str:
    payload = {
        "category": "billing",
        "priority": "high",
        "route": "billing_team",
        "confidence": 0.9,
        "evidence": ["customer mentions a duplicate charge"],
    }
    payload.update(over)
    return json.dumps(payload)


def test_valid_decision_is_accepted():
    result = validate_decision(_decision_text())
    assert isinstance(result, Decision)
    assert result.category == "billing"
    assert result.route == "billing_team"
    assert result.confidence == 0.9


def test_extra_field_is_rejected():
    text = json.dumps({
        "category": "billing", "priority": "high", "route": "billing_team",
        "confidence": 0.9, "evidence": ["duplicate charge"], "note": "extra",
    })
    assert isinstance(validate_decision(text), DecisionReview)


def test_mismatched_route_is_rejected():
    result = validate_decision(_decision_text(category="billing", route="tech_support"))
    assert isinstance(result, DecisionReview)


def test_empty_evidence_on_team_route_is_rejected():
    result = validate_decision(_decision_text(category="account", route="account_ops",
                                              evidence=[]))
    assert isinstance(result, DecisionReview)


def test_human_review_with_no_evidence_is_accepted():
    result = validate_decision(_decision_text(route="human_review", evidence=[]))
    assert isinstance(result, Decision)
    assert result.route == "human_review"


def test_invalid_decision_returns_review():
    result = validate_decision(_decision_text(route="general_queue"))  # mismatched
    assert isinstance(result, DecisionReview)
    assert result.reason == "invalid decision"


def test_non_json_text_is_rejected():
    assert isinstance(validate_decision("not json"), DecisionReview)


def test_confidence_bounds_are_enforced():
    for confidence in (1.5, -0.1):
        result = validate_decision(_decision_text(confidence=confidence))
        assert isinstance(result, DecisionReview), confidence
    for confidence in (0.0, 1.0):
        result = validate_decision(_decision_text(confidence=confidence))
        assert isinstance(result, Decision), confidence
