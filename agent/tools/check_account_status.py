"""Account status check: the status of an account id of the form ACC-<digits>.

Synthetic rule (the mock data's contract, documented here and nowhere else):
an account is **locked** when its id ends in the digit ``7`` and **active**
otherwise; no real account system is consulted. The id form ``ACC-`` followed
by one or more digits is enforced by the schema, so a malformed id never
reaches ``run``.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class CheckAccountStatus(BaseModel):
    """The tool's input: an account id, ``ACC-`` followed by digits."""

    model_config = ConfigDict(strict=True, extra="forbid")

    account_id: str = Field(pattern=r"^ACC-\d+$")  # the whole id, not a prefix


# loader contract: the file pairs `schema` with `run`
schema = CheckAccountStatus


def run(args: CheckAccountStatus) -> dict:
    """Return the account's status: locked when the id ends in 7, else active."""
    status = "locked" if args.account_id.endswith("7") else "active"
    return {"account_id": args.account_id, "status": status}
