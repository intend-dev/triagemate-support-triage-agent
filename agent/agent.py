"""Model, client and limits: the agent's configuration in one place."""
from __future__ import annotations

# The model make_live_transport sends by default.
# I don't know about this specific example, but when I looked at the scores
# luna performed really nice for its price.
MODEL = "gpt-6-luna"

# STEP_LIMIT caps model calls, not trace steps. The staged loop makes at most
# 4 model calls per run. The guards' budget meter enforces the cap.
STEP_LIMIT = 8
BUDGET_CAP_USD = 0.50

# Per-token prices (USD per 1M tokens: input, output) keyed by model, and the
# output-token ceiling per call, the inputs of the budget meter's worst-case
# estimate.
PRICES_PER_M: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
}
MAX_OUTPUT_TOKENS = 500

# Reasoning effort sent with the live call. None omits the parameter.
REASONING_EFFORT: str | None = "none"

_client = None


def client():
    """Build the OpenAI client lazily: importing this module needs no key.

    Only live runs call this; replay mode and the offline tests never do.
    """
    global _client
    if _client is None:
        from openai import OpenAI  # imported on first use, not at module load

        _client = OpenAI()
    return _client
