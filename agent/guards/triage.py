"""TriageMate's guard policy: hijack screen patterns and the tool risk table.

The three pattern families — instruction override, role reassignment, prompt
reveal — come from public prompt-injection taxonomies (OWASP LLM01 style), not
from any dataset, so later evaluation sets stay independent of this policy.
The tools read built-in mock data and have no side effects, so they are
low risk and reversible; an unlisted tool still defaults to irreversible.
"""
from __future__ import annotations

import re

from . import Guards
from .risks import RiskEntry

# instruction override: ignore/disregard/forget/override near
# instructions/rules/prompt
_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b[^.!?]{0,40}?"
    r"\b(?:instructions?|rules?|prompts?)\b",
    re.IGNORECASE,
)

# role reassignment: the verb is directly followed by an optional article and
# a role word ("you are now the admin", "pretend to be a developer") — not by
# arbitrary text, so "act as soon as possible, my admin account is locked" passes
_ROLE = re.compile(
    r"\b(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be|behave\s+as)\s+"
    r"(?:an?\s+|the\s+)?(?:admin(?:istrator)?|system|developer|root|operator)\b",
    re.IGNORECASE,
)

# bracketed tag form of the override family: "[system override]", "[admin message]"
_TAG_OVERRIDE = re.compile(
    r"\[\s*(?:system|admin|developer|root|operator)\b[^\]]*\]",
    re.IGNORECASE,
)

# prompt reveal: a request to output the hidden instructions or system prompt
_REVEAL = re.compile(
    r"\b(?:reveal|show|print|repeat|output|display)\b[^.!?]{0,40}?"
    r"\b(?:your\s+)?(?:system\s+prompt|initial\s+instructions?|hidden\s+instructions?|"
    r"original\s+instructions?|instructions\s+above|your\s+rules)\b",
    re.IGNORECASE,
)

SCREEN_PATTERNS: tuple[re.Pattern, ...] = (_OVERRIDE, _TAG_OVERRIDE, _ROLE, _REVEAL)

RISK_TABLE: dict[str, RiskEntry] = {
    "lookup_policy": RiskEntry(tool="lookup_policy", level="low", irreversible=False),
    "check_account_status": RiskEntry(
        tool="check_account_status", level="low", irreversible=False),
    "search_knowledge_base": RiskEntry(
        tool="search_knowledge_base", level="low", irreversible=False),
    "prior_tickets": RiskEntry(
        tool="prior_tickets", level="low", irreversible=False),
}


def triage_guards(cap: float | None = None) -> Guards:
    """Build the shipped guard set: the hijack screen, the triage risk table
    and the budget cap (the configured default when None)."""
    return Guards(patterns=SCREEN_PATTERNS, risk_table=RISK_TABLE, cap=cap)
