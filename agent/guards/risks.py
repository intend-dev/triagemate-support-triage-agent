"""Tool risk levels: the table the approval gate consults.

The table lives in guards, not in tool files, so guards owns every safeguard
and tool files stay pure function+schema. A tool with no entry is treated as
irreversible — safer to ask than to act.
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
