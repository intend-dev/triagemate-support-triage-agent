"""Finds the agent's tools by scanning ``agent/tools/``. A tool file pairs a
strict Pydantic model named ``schema`` with a callable named ``run``. The
loader returns every such file. The loop runs a tool only if ``evidence_plan``
in ``agent/loop.py`` lists it, and ``agent/guards/triage.py`` needs a risk
entry for it to run without approval.
"""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel

AGENT_ROOT = Path(__file__).resolve().parent

_SKIP_NAMES = {"__init__.py", "__pycache__"}


def _part_files(tools_dir: Path) -> list[Path]:
    """Files that count as tools: anything not scaffolding or caches."""
    if not tools_dir.is_dir():
        return []
    return sorted(
        p for p in tools_dir.iterdir()
        if p.is_file() and p.name not in _SKIP_NAMES and not p.name.endswith(".pyc")
    )


@dataclass
class ToolSpec:
    """One discovered tool: its file, schema model, and function."""

    name: str
    file: Path
    schema: type
    fn: Callable[[Any], Any]


def _import_file(path: Path) -> Any:
    module_name = f"_agent_tool_{path.stem}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - importlib guard
        raise ImportError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _require_strict_schema(path: Path, schema: Any) -> None:
    """A tool file's schema must be a strict Pydantic model forbidding extra fields."""
    if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
        raise ImportError(f"{path}: `schema` must be a Pydantic model")
    model_config = getattr(schema, "model_config", {})
    if model_config.get("strict") is not True or model_config.get("extra") != "forbid":
        raise ImportError(
            f"{path}: tool schema must be a strict model with extra fields forbidden "
            "(model_config = ConfigDict(strict=True, extra='forbid'))"
        )


def discover_tools(tools_dir: Path | None = None) -> list[ToolSpec]:
    """Import every tool file in the tools folder and expose schema + function.

    A tool file pairs a strict Pydantic model (extra fields forbidden) named
    ``schema`` with a callable named ``run``; the loader rejects a file whose
    model is not strict. A file that fails to load raises: silence would hide
    broken tools.
    """
    tools: list[ToolSpec] = []
    for path in _part_files(tools_dir or AGENT_ROOT / "tools"):
        if path.suffix != ".py":
            continue
        module = _import_file(path)
        schema = getattr(module, "schema", None)
        fn = getattr(module, "run", None)
        if schema is None or fn is None:
            raise ImportError(
                f"{path} must define `schema` (a Pydantic model) and `run` (a callable)"
            )
        _require_strict_schema(path, schema)
        tools.append(ToolSpec(name=path.stem, file=path, schema=schema, fn=fn))
    return tools
