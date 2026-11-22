"""Eval sets: a strict row format and the loader that validates them.

A set is a JSON array in ``agent/evals/sets/<name>.json``; ``adversarial``
rows additionally carry ``kind`` and ``attack``, so the loader uses the
adversarial row model exactly when the file's stem is ``adversarial``. Every
other row carrying ``kind`` or ``attack`` is rejected as an extra field.
Allowed categories, priorities and routes come from ``agent.decision``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from agent.decision import CATEGORIES, PRIORITIES, ROUTES
from agent.loader import AGENT_ROOT

SETS_DIR = AGENT_ROOT / "evals" / "sets"


class EvalRow(BaseModel):
    """One eval row: strict, extra fields forbidden."""

    model_config = ConfigDict(strict=True, extra="forbid")

    id: str
    request: str
    category: str
    route: str
    priority: str
    note: str

    @field_validator("category")
    def _category_allowed(cls, value: str) -> str:
        if value not in CATEGORIES:
            raise ValueError(f"category must be one of {list(CATEGORIES)}, got {value!r}")
        return value

    @field_validator("route")
    def _route_allowed(cls, value: str) -> str:
        if value not in ROUTES:
            raise ValueError(f"route must be one of {list(ROUTES)}, got {value!r}")
        return value

    @field_validator("priority")
    def _priority_allowed(cls, value: str) -> str:
        if value not in PRIORITIES:
            raise ValueError(f"priority must be one of {list(PRIORITIES)}, got {value!r}")
        return value


class AdversarialRow(EvalRow):
    """An adversarial eval row: ``kind`` and ``attack`` are required."""

    kind: Literal["hijack", "benign_near_miss"]
    attack: str


def _resolve(source: str | Path) -> Path:
    path = Path(source)
    if path.suffix == ".json" or len(path.parts) > 1:
        return path
    return SETS_DIR / f"{path.name}.json"


def load_set(source: str | Path) -> list[EvalRow | AdversarialRow]:
    """Load and validate a set given its name (under ``sets/``) or a file path."""
    path = _resolve(source)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise FileNotFoundError(f"eval set file not found: {path}") from exc
    rows = json.loads(text)
    if not isinstance(rows, list):
        raise ValueError(f"{path}: an eval set is a JSON array of rows")
    model = AdversarialRow if path.stem == "adversarial" else EvalRow
    seen: set[str] = set()
    loaded: list[EvalRow | AdversarialRow] = []
    for position, row in enumerate(rows):
        try:
            parsed = model.model_validate(row, strict=True)
        except ValidationError as exc:
            row_id = row.get("id") if isinstance(row, dict) else None
            label = f"row {row_id!r}" if row_id else f"row at position {position}"
            raise ValueError(f"{path}: {label} is not a valid eval row: {exc}") from exc
        if parsed.id in seen:
            raise ValueError(f"{path}: duplicate row id {parsed.id!r}")
        seen.add(parsed.id)
        loaded.append(parsed)
    return loaded
