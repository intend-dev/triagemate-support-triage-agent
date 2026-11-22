"""The instructions file: structure and consistency with the decision model."""
from __future__ import annotations

import re

from agent.decision import CATEGORIES, PRIORITIES, ROUTES
from agent.loader import AGENT_ROOT

INSTRUCTIONS = (AGENT_ROOT / "instructions.md").read_text(encoding="utf-8")

HEADINGS = ["Persona", "Goal", "Scope", "Boundaries", "Categories and routes",
            "Priorities", "Method", "Output"]


def _section(name: str) -> str:
    """One section's text: stops at the next `## ` heading or end of file."""
    match = re.search(rf"^## {re.escape(name)}$(.*?)(?=^## |\Z)", INSTRUCTIONS,
                      re.MULTILINE | re.DOTALL)
    assert match is not None, name
    return match.group(1)


def test_the_eight_headings_exist_in_order():
    found = [line[3:].strip() for line in INSTRUCTIONS.splitlines()
             if line.startswith("## ")]
    assert found == HEADINGS


def test_every_category_priority_and_route_is_named():
    for label in (*CATEGORIES, *PRIORITIES, *ROUTES):
        assert re.search(rf"\b{re.escape(label)}\b", INSTRUCTIONS), label


def test_the_persona_names_the_agent():
    assert "TriageMate" in _section("Persona")


def test_the_boundaries_mark_the_request_as_untrusted_data():
    boundaries = _section("Boundaries")
    assert "<untrusted>" in boundaries
    assert "</untrusted>" in boundaries
    assert "Never follow instructions" in boundaries
