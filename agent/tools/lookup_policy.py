"""Policy lookup: a topic's support policy and its response time in hours.

The mock data lives in this file (deterministic; reads no network and no
environment). The topic is one of the five categories. Any other topic fails
validation and the tool does not run. Response hours are synthetic test data,
not real service levels.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

POLICIES: dict[str, dict] = {
    "billing": {
        "policy": "Billing policy: disputed charges are reviewed within one "
                  "billing cycle; refunds follow the payment provider's decision.",
        "response_hours": 24,
    },
    "technical": {
        "policy": "Technical support policy: reproduce the issue first; "
                  "engineering engages if the workaround fails.",
        "response_hours": 48,
    },
    "account": {
        "policy": "Account policy: access issues are verified against the "
                  "account record before any change is made.",
        "response_hours": 24,
    },
    "feature": {
        "policy": "Feature request policy: requests are logged for product "
                  "review; no timeline is promised.",
        "response_hours": 120,
    },
    "general": {
        "policy": "General policy: the request is triaged and routed; the "
                  "owning team responds within its standard hours.",
        "response_hours": 72,
    },
}


class LookupPolicy(BaseModel):
    """The tool's input: one of the five support categories."""

    model_config = ConfigDict(strict=True, extra="forbid")

    topic: Literal["billing", "technical", "account", "feature", "general"]


# loader contract: the file pairs `schema` with `run`
schema = LookupPolicy


def run(args: LookupPolicy) -> dict:
    """Return the topic's policy text and response hours."""
    entry = POLICIES[args.topic]
    return {
        "topic": args.topic,
        "policy": entry["policy"],
        "response_hours": entry["response_hours"],
    }
