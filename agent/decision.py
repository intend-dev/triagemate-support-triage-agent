"""Decision validation: the agent's final answer is a checked routing decision.

``validate_decision`` parses the answer's JSON and checks it against the
strict ``Decision`` model and the cross-field rules (each team route must
match its category and cite at least one evidence entry). An answer that
fails is flagged for human review and is never returned as a decision.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

CATEGORIES = ("billing", "technical", "account", "feature", "general")
PRIORITIES = ("low", "normal", "high", "urgent")
ROUTES = ("billing_team", "tech_support", "account_ops",
          "product_team", "general_queue", "human_review")

#: Each category routes to its team queue; ``human_review`` is always allowed.
CATEGORY_ROUTES: dict[str, str] = {
    "billing": "billing_team",
    "technical": "tech_support",
    "account": "account_ops",
    "feature": "product_team",
    "general": "general_queue",
}


class Decision(BaseModel):
    """A routing decision: strict, no extra fields, confidence between 0 and 1."""

    model_config = ConfigDict(strict=True, extra="forbid")

    category: Literal["billing", "technical", "account", "feature", "general"]
    priority: Literal["low", "normal", "high", "urgent"]
    route: Literal["billing_team", "tech_support", "account_ops",
                   "product_team", "general_queue", "human_review"]
    confidence: float = Field(ge=0, le=1)
    evidence: list[str]


@dataclass
class DecisionReview:
    """A final answer that failed validation: never accepted as a decision."""

    answer: Any
    reason: str

    def __str__(self) -> str:
        return f"flagged for human review: final answer — {self.reason}"


def _validate_text(text: Any) -> Decision | None:
    """Return the Decision for a final-answer JSON string, or None."""
    try:
        payload = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    try:
        decision = Decision.model_validate(payload, strict=True)
    except ValidationError:
        return None
    if decision.route != "human_review":
        # a team route must match its category and cite at least one evidence entry
        if CATEGORY_ROUTES.get(decision.category) != decision.route:
            return None
        if not decision.evidence:
            return None
    return decision  # human_review is always allowed, with or without evidence


def validate_decision(text: Any) -> Decision | DecisionReview:
    """Validate a final answer; flag it for human review when invalid."""
    decision = _validate_text(text)
    if decision is None:
        return DecisionReview(text, "invalid decision")
    return decision
