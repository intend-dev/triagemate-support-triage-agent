"""Budget cap: one cost meter consulted before every model call."""
from __future__ import annotations

import json

from ..live import STAGE_FORMATS

# Fixed per-message framing overhead (role/content markers). Real chat
# messages add roughly four tokens each; eight errs high on purpose.
PER_MESSAGE_OVERHEAD_TOKENS = 8

# The strict response schema is sent with every call (response_format) and is
# billed as input; its serialized byte length joins the input bound, under
# the same bytes-bound reasoning as the message text. The two stages send
# different schemas, so the bound uses the larger one.
RESPONSE_FORMAT_BYTES = max(
    len(json.dumps(fmt).encode("utf-8")) for fmt in STAGE_FORMATS.values()
)


def worst_case_input_tokens(messages: list[dict[str, str]]) -> int:
    """A provable upper bound on one call's billed input tokens.

    Covers the messages plus the strict response schema sent with every call
    (``response_format``). Every tokenizer token covers at least one UTF-8
    byte, so each text's byte length is an upper bound on its token count —
    for any model, computed offline, with no tokenizer dependency (a
    model-pinned tokenizer would go stale whenever the model changes).
    Deliberately conservative: it may overestimate, never understate — an
    under-estimate is the one failure the cap cannot afford.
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
