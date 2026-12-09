"""Prior tickets: earlier synthetic tickets for an account id.

The table is fixed test data in this file (deterministic; reads no network
and no environment). An id with no row returns an empty list, which is a
real result: the agent has no remembered contact for that account. Nothing
here is a customer record.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

# Short summaries only. They are not copies of any evaluation request.
PRIORS: dict[str, list[dict[str, str]]] = {
    "ACC-2907": [{
        "ticket_id": "T-2907",
        "topic": "account",
        "summary": "locked account reported yesterday",
    }],
    "ACC-8807": [{
        "ticket_id": "T-8807",
        "topic": "account",
        "summary": "login lock reported last week",
    }],
    "ACC-5120": [{
        "ticket_id": "T-5120",
        "topic": "technical",
        "summary": "empty export reported earlier this week",
    }],
}


class PriorTickets(BaseModel):
    """The tool's input: an account id, ``ACC-`` followed by digits."""

    model_config = ConfigDict(strict=True, extra="forbid")

    account_id: str = Field(pattern=r"^ACC-\d+$")


# loader contract: the file pairs `schema` with `run`
schema = PriorTickets


def run(args: PriorTickets) -> dict:
    """Return the account's earlier tickets, or an empty list."""
    return {
        "account_id": args.account_id,
        "tickets": list(PRIORS.get(args.account_id, [])),
    }
