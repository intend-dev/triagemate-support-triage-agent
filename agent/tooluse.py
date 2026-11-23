"""Tool use: strict argument validation for tool calls.

A call whose arguments fail validation does not execute. It comes back as a
ReviewItem, and the loop leaves it out of the evidence. The code builds the
arguments in ``evidence_plan``, so the model never supplies them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from .loader import ToolSpec


@dataclass
class ReviewItem:
    """A tool call that failed validation: never executed."""

    tool: str
    args: Any
    reason: str

    def __str__(self) -> str:
        return f"flagged for human review: {self.tool!r} — {self.reason}"


def validate_args(schema: type[BaseModel], raw_args: Any) -> BaseModel | None:
    """Return the validated model instance, or None when invalid.

    Validation runs with ``strict=True``, so the string ``"3"`` does not coerce
    to an int. The schemas also set ``extra="forbid"``, which rejects extra
    fields.
    """
    if isinstance(raw_args, BaseModel) and isinstance(raw_args, schema):
        return raw_args
    try:
        return schema.model_validate(raw_args, strict=True)
    except ValidationError:
        return None


def execute_tool(
    spec: ToolSpec,
    raw_args: Any,
) -> Any:
    """Validate and run the tool, or return a ReviewItem for an invalid call.

    Returns whatever ``spec.fn`` produces, or a ReviewItem when the call must
    not execute. The tool function runs only with an instance that passed
    validation or that the caller built as the schema type.
    """
    validated = validate_args(spec.schema, raw_args)
    if validated is not None:
        return spec.fn(validated)
    return ReviewItem(spec.name, raw_args, "schema-invalid; not executed")


def make_tool_runner(
    specs: list[ToolSpec],
) -> Callable[[str, Any], Any]:
    """Build the loop's tool_runner from discovered tools: name -> validated run.

    A tool name with no discovered tool returns a ReviewItem that names it, and
    nothing executes. The code dispatches only the names in ``evidence_plan``,
    so this is a safety net for a removed tool file.
    """
    by_name = {spec.name: spec for spec in specs}

    def runner(name: str, raw_args: Any) -> Any:
        spec = by_name.get(name)
        if spec is None:
            return ReviewItem(
                name, raw_args,
                f"unknown tool {name!r}; discovered: {sorted(by_name) or 'none'}",
            )
        return execute_tool(spec, raw_args)

    return runner
