"""Tool use: strict argument validation; an invalid call is flagged for human
review and never executes.

A tool call only executes when its arguments validate against the tool's
declared schema (the loader's ``ToolSpec.schema``). Anything else comes back
as a review item for human review, and the tool function is never called
with unvalidated arguments.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from .loader import ToolSpec


@dataclass
class ReviewItem:
    """A tool call that failed validation: never executed, needs a human."""

    tool: str
    args: Any
    reason: str

    def __str__(self) -> str:
        return f"flagged for human review: {self.tool!r} — {self.reason}"


def validate_args(schema: type[BaseModel], raw_args: Any) -> BaseModel | None:
    """Return the validated model instance, or None when invalid.

    Validation runs in Pydantic strict mode: no type coercion and no extra
    fields pass.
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
    """Validate and run the tool — or flag the call for human review.

    Returns whatever ``spec.fn`` produces, or a ReviewItem when the call must
    not execute. The tool function itself is never called with unvalidated args.
    """
    validated = validate_args(spec.schema, raw_args)
    if validated is not None:
        return spec.fn(validated)
    return ReviewItem(spec.name, raw_args, "schema-invalid; not executed")


def make_tool_runner(
    specs: list[ToolSpec],
) -> Callable[[str, Any], Any]:
    """Build the loop's tool_runner from discovered tools: name -> validated run.

    An unknown tool name is a reviewed call, not a crash: the runner returns a
    ReviewItem whose reason names the unknown tool, nothing executes, and the
    loop continues to its final answer.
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
