"""Tool risk levels: the table the approval gate consults.

The table lives in guards, not in tool files, so the tool files stay a schema
and a function. A tool with no entry is treated as irreversible.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RiskEntry:
    tool: str
    level: str  # "low", "high", or "unknown"
    irreversible: bool = False


def default_entry(tool: str) -> RiskEntry:
    """The fallback for tools missing from the table: irreversible."""
    return RiskEntry(tool=tool, level="unknown", irreversible=True)
