"""Safeguards for the loop: the input and tool-result screen, the tool risk
table and the budget meter.

The loop consults the budget before each model call and the risk table before
each tool call. The confidence floor, the code review and the ``<untrusted>``
wrapper live in ``agent/loop.py``.
"""
from __future__ import annotations

from .. import agent as config
from .budget import BudgetMeter, worst_case_cost
from .risks import RiskEntry, default_entry
from .screen import ScreenResult, screen_text

__all__ = ["BudgetMeter", "Guards", "RiskEntry", "ScreenResult", "default_entry"]


class Guards:
    """The guard set: screen patterns, tool risk table, budget meter."""

    def __init__(
        self,
        *,
        patterns: tuple[str, ...] | list[str] = (),
        risk_table: dict[str, RiskEntry] | None = None,
        cap: float | None = None,
    ) -> None:
        self.patterns = tuple(patterns)  # empty by default; triage_guards() passes the hijack patterns
        self.risk_table = dict(risk_table or {})
        self.budget = BudgetMeter(cap if cap is not None else config.BUDGET_CAP_USD)

    def screen(self, text: str) -> ScreenResult:
        return screen_text(text, self.patterns)

    def risk_for(self, tool: str) -> RiskEntry:
        """Declared entry, or the irreversible default for an unlisted tool."""
        entry = self.risk_table.get(tool)
        return entry if entry is not None else default_entry(tool)

    def tool_risks(self, tools: list[str]) -> list[tuple[str, str, bool]]:
        """Name, level and irreversible flag for each tool name."""
        return [(name, self.risk_for(name).level, self.risk_for(name).irreversible)
                for name in tools]

    def can_call(self, estimate: float = 0.0) -> bool:
        return self.budget.can_call(estimate)

    def estimate_call_cost(self, messages: list[dict[str, str]]) -> float:
        """Worst-case USD for the next model call, at the configured prices."""
        try:
            input_price, output_price = config.PRICES_PER_M[config.MODEL]
        except KeyError:
            raise ValueError(
                f"no price configured for model {config.MODEL!r}; add it to agent.PRICES_PER_M"
            ) from None
        return worst_case_cost(
            messages,
            input_price_per_m=input_price,
            output_price_per_m=output_price,
            max_output_tokens=config.MAX_OUTPUT_TOKENS,
        )

    def charge(self, cost: float) -> None:
        self.budget.charge(cost)

    def spend(self) -> float:
        return self.budget.spend()
