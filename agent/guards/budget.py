"""Budget cap: one cost meter consulted before every model call."""
from __future__ import annotations

import json

from ..live import STAGE_FORMATS

# A flat allowance per message for role and content markers. 8 is a guess,
# not a measured overhead.
PER_MESSAGE_OVERHEAD_TOKENS = 8

# I send the strict response schema with every call (response_format). I add
# its serialized byte length to the input bound so the estimate does not
# understate. The two stages send different schemas, so I use the larger one.
RESPONSE_FORMAT_BYTES = max(
    len(json.dumps(fmt).encode("utf-8")) for fmt in STAGE_FORMATS.values()
)


def worst_case_input_tokens(messages: list[dict[str, str]]) -> int:
    """An upper bound on one call's input tokens, under three assumptions.

    The assumptions are unverified for this model. A token covers at least
    one UTF-8 byte. The response schema (``response_format``) counts as input.
    A flat per-message allowance covers the chat framing. The bound is the
    byte length of each message text, plus the schema bytes, plus that
    allowance. It needs no tokenizer, so it does not go stale when the model
    changes. Across all 528 recorded calls (the first run, the final run and
    the rejected pass) the estimated cost was between 4.15 and 5.86 times the
    recorded cost, and never below it.
    """
    content_bytes = sum(
        len(str(m.get("content", "")).encode("utf-8")) for m in messages
    )
    return (
        content_bytes
        + RESPONSE_FORMAT_BYTES
        + PER_MESSAGE_OVERHEAD_TOKENS * len(messages)
    )


def worst_case_cost(
    messages: list[dict[str, str]],
    *,
    input_price_per_m: float,
    output_price_per_m: float,
    max_output_tokens: int,
) -> float:
    """Worst-case USD for one call: input token bound plus the output ceiling.

    Input tokens use ``worst_case_input_tokens`` (message bytes plus the sent
    response schema, plus per-message overhead); output is the configured
    per-call maximum. Priced at the configured per-token input and output
    prices.
    """
    input_tokens = worst_case_input_tokens(messages)
    return (
        input_tokens * input_price_per_m + max_output_tokens * output_price_per_m
    ) / 1_000_000


class BudgetMeter:
    """Refuses a call whose recorded spend plus worst-case estimate would pass the cap."""

    def __init__(self, cap: float) -> None:
        self.cap = float(cap)
        self._spend = 0.0

    def charge(self, cost: float) -> None:
        self._spend += float(cost)

    def spend(self) -> float:
        return self._spend

    def can_call(self, estimate: float = 0.0) -> bool:
        return self._spend + float(estimate) <= self.cap
