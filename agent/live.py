"""Live transport: the OpenAI Python SDK behind the loop's response contract.

Builds on the SDK with structured outputs: the system message ends with the
stage, and each stage has one strict JSON schema. The hypothesis stage returns
thought, category, priority, route and confidence. The critique stage returns
thought, passed and feedback. The model never chooses a tool; the loop
dispatches them. Cost is computed from usage tokens against a price table; an
unpriced model fails loudly before it has a chance to run.

Offline-testable: tests inject a stub client with the same call shape, so no
key and no network are needed. Only a live run builds the real client.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from . import agent as config

Transport = Callable[[list[dict[str, str]]], dict[str, Any]]

HYPOTHESIS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["thought", "category", "priority", "route", "confidence"],
    "properties": {
        "thought": {"type": "string",
                    "description": "A short note on why this category, priority "
                                   "and route were chosen."},
        "category": {"type": "string",
                     "enum": ["billing", "technical", "account", "feature", "general"],
                     "description": "The support category."},
        "priority": {"type": "string",
                     "enum": ["low", "normal", "high", "urgent"],
                     "description": "The priority of the request."},
        "route": {"type": "string",
                  "enum": ["billing_team", "tech_support", "account_ops",
                           "product_team", "general_queue", "human_review"],
                  "description": "The team queue, or human_review."},
        "confidence": {"type": "number",
                       "description": "Confidence from 0 to 1."},
    },
}

CRITIQUE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["thought", "passed", "feedback"],
    "properties": {
        "thought": {"type": "string",
                    "description": "A short note on the check against the tool results."},
        "passed": {"type": "boolean",
                   "description": "True when the hypothesis matches the tool results."},
        "feedback": {"type": "string",
                     "description": "What to change when passed is false, else a short confirmation."},
    },
}

# The response_format payload exactly as sent, one per stage. Its serialized
# byte length is billed as input on every call, so the budget estimate counts
# the larger of the two.
STAGE_FORMATS: dict[str, dict[str, Any]] = {
    "hypothesis": {
        "type": "json_schema",
        "json_schema": {"name": "hypothesis", "strict": True, "schema": HYPOTHESIS_SCHEMA},
    },
    "critique": {
        "type": "json_schema",
        "json_schema": {"name": "critique", "strict": True, "schema": CRITIQUE_SCHEMA},
    },
}

# USD per 1M tokens (input, output), keyed by model; canonical values live in
# agent.py. Re-check pricing before the live run.
PRICES_PER_M = config.PRICES_PER_M


def cost_from_usage(usage: Any, model: str) -> float:
    try:
        input_price, output_price = PRICES_PER_M[model]
    except KeyError:
        raise ValueError(
            f"no price configured for model {model!r}; add it to agent.PRICES_PER_M"
        ) from None
    prompt = getattr(usage, "prompt_tokens", 0) or 0
    completion = getattr(usage, "completion_tokens", 0) or 0
    return prompt / 1_000_000 * input_price + completion / 1_000_000 * output_price


def _stage(messages: list[dict[str, str]]) -> str | None:
    """The stage marker the loop appends to the system message, or None."""
    for message in messages:
        if message.get("role") != "system":
            continue
        if "\nStage: hypothesis" in message.get("content", ""):
            return "hypothesis"
        if "\nStage: critique" in message.get("content", ""):
            return "critique"
    return None


def make_live_transport(client: Any = None, model: str | None = None) -> Transport:
    """Build the loop transport against an OpenAI-SDK-shaped client.

    ``client=None`` uses the lazy real client from ``agent.py``; tests inject a
    stub with the same ``chat.completions.create`` shape instead. A model with
    no price entry is refused here — before any client is built or call made.
    """
    model = model or config.MODEL
    try:
        config.PRICES_PER_M[model]
    except KeyError:
        raise ValueError(
            f"no price configured for model {model!r}; add it to agent.PRICES_PER_M"
        ) from None
    sdk = client if client is not None else config.client()

    def transport(messages: list[dict[str, str]]) -> dict[str, Any]:
        stage = _stage(messages)
        if stage is None:
            raise ValueError("message list carries no stage marker")
        request: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "response_format": STAGE_FORMATS[stage],
            "max_completion_tokens": config.MAX_OUTPUT_TOKENS,
        }
        if config.REASONING_EFFORT is not None:
            request["reasoning_effort"] = config.REASONING_EFFORT
        response = sdk.chat.completions.create(**request)
        content = response.choices[0].message.content
        try:
            payload = json.loads(content)
        except (json.JSONDecodeError, TypeError) as exc:
            raise ValueError(f"model returned a non-JSON decision: {content!r}") from exc
        if stage == "hypothesis":
            return {
                "thought": str(payload.get("thought", "")),
                "type": "hypothesis",
                "hypothesis": {
                    "category": payload.get("category"),
                    "priority": payload.get("priority"),
                    "route": payload.get("route"),
                    "confidence": payload.get("confidence"),
                },
                "cost": cost_from_usage(response.usage, model),
            }
        return {
            "thought": str(payload.get("thought", "")),
            "type": "critique",
            "passed": payload.get("passed") is True,
            "feedback": str(payload.get("feedback", "")),
            "cost": cost_from_usage(response.usage, model),
        }

    return transport
