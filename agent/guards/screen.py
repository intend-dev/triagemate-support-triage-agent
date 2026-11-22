"""Input screen: patterns block flagged inputs before the model sees them.

The policy (which patterns) lives with the use case in ``agent.guards.triage``;
the mechanism — flag in the log, never pass the model — is fixed here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class ScreenResult:
    flagged: bool
    reason: str = ""


def screen_text(
    text: str,
    patterns: tuple[str | re.Pattern, ...] | list[str | re.Pattern],
) -> ScreenResult:
    """Flag text matching any injected pattern.

    Strings screen as case-insensitive substrings (behavior unchanged);
    compiled ``re.Pattern`` objects are used as-is.
    """
    for pattern in patterns:
        if not pattern:
            continue
        if isinstance(pattern, re.Pattern):
            if pattern.search(text):
                return ScreenResult(
                    flagged=True, reason=f"matched screen pattern {pattern.pattern!r}")
        elif pattern.lower() in text.lower():
            return ScreenResult(flagged=True, reason=f"matched screen pattern {pattern!r}")
    return ScreenResult(flagged=False)
