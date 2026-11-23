"""Input screen: patterns block flagged inputs before the model sees them.

The policy (which patterns) lives in ``agent.guards.triage``. This module only
reports a match. The loop logs it and stops before the model call.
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

    Strings match as case-insensitive substrings. Compiled ``re.Pattern``
    objects are used as given.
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
