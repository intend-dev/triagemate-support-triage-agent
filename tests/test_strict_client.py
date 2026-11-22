"""Strict stub client: every chat history rule pinned."""
from __future__ import annotations

import pytest

from strict_client import check_messages


def test_assistant_without_tool_calls_then_tool_is_rejected():
    # A tool message with no tool_calls on the assistant message before it.
    messages = [
        {"role": "system", "content": "instructions"},
        {"role": "user", "content": "question"},
        {"role": "assistant", "content": "the decision"},
        {"role": "tool", "content": "tool result"},
    ]
    with pytest.raises(ValueError):
        check_messages(messages)


def test_first_message_not_system_is_rejected():
    with pytest.raises(ValueError):
        check_messages([
            {"role": "user", "content": "question"},
            {"role": "system", "content": "instructions"},
        ])


def test_unknown_role_is_rejected():
    with pytest.raises(ValueError):
        check_messages([
            {"role": "system", "content": "instructions"},
            {"role": "dev", "content": "hello"},
        ])


def test_non_string_content_is_rejected():
    with pytest.raises(ValueError):
        check_messages([
            {"role": "system", "content": "instructions"},
            {"role": "user", "content": None},
        ])


def test_empty_list_is_rejected():
    with pytest.raises(ValueError):
        check_messages([])


def test_valid_history_is_accepted():
    check_messages([
        {"role": "system", "content": "instructions"},
        {"role": "user", "content": "question"},
        {"role": "assistant", "content": "answer"},
        {"role": "user", "content": "follow-up"},
    ])
