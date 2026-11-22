"""A stub client that enforces the chat history rules the real API enforces.

The rules: the first message is ``system``; roles are ``system``, ``user``,
``assistant`` or ``tool`` only; a ``tool`` message must follow an assistant
message that carries ``tool_calls``; content is a string. A test that runs
through this client proves the live transport's requests are histories the
API accepts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

_ALLOWED_ROLES = ("system", "user", "assistant", "tool")


def check_messages(messages: Any) -> None:
    """Raise ``ValueError`` when ``messages`` breaks a chat history rule."""
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty list")
    for position, message in enumerate(messages):
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ValueError(f"message {position}: content must be a string")
        role = message.get("role")
        if role not in _ALLOWED_ROLES:
            raise ValueError(f"message {position}: role {role!r} is not a chat role")
    if messages[0]["role"] != "system":
        raise ValueError("the first message must be a system message")
    for position, message in enumerate(messages):
        if message["role"] != "tool":
            continue
        previous = messages[position - 1] if position else None
        if (not isinstance(previous, dict) or previous["role"] != "assistant"
                or not previous.get("tool_calls")):
            raise ValueError(
                f"message {position}: a tool message must follow an assistant "
                "message that carries tool_calls")


@dataclass
class StrictUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class StrictMessage:
    content: str


@dataclass
class StrictChoice:
    message: StrictMessage


@dataclass
class StrictResponse:
    choices: list
    usage: StrictUsage = field(default_factory=StrictUsage)


@dataclass
class StrictCompletions:
    responses: list
    calls: list = field(default_factory=list)

    def create(self, **kwargs):
        check_messages(kwargs.get("messages"))
        self.calls.append(kwargs)
        return self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]


@dataclass
class StrictChat:
    completions: StrictCompletions


@dataclass
class StrictClient:
    chat: StrictChat


def strict_client(contents: list[str], *, prompt: int = 1000,
                  completion: int = 500) -> StrictClient:
    """A strict client serving one response per call in order, last repeats."""
    responses = [
        StrictResponse(choices=[StrictChoice(StrictMessage(content))],
                       usage=StrictUsage(prompt, completion))
        for content in contents
    ]
    return StrictClient(StrictChat(StrictCompletions(responses)))
