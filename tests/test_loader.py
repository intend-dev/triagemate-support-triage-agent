"""Loader discovery: tool scanning and the add-a-file contract."""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel

from agent import loader


def test_added_tool_file_becomes_usable(tmp_path: Path):
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    (tools_dir / "echo.py").write_text(
        "from pydantic import BaseModel, ConfigDict\n\n"
        "class schema(BaseModel):\n"
        "    model_config = ConfigDict(strict=True, extra='forbid')\n\n"
        "    x: int\n\n"
        "def run(args):\n    return {'echoed': args.x}\n",
        encoding="utf-8",
    )
    tools = loader.discover_tools(tools_dir)
    assert [t.name for t in tools] == ["echo"]
    spec = tools[0]
    assert issubclass(spec.schema, BaseModel)
    # tool convention: the caller validates args against `schema` first, then
    # hands `run` the validated model instance
    assert spec.fn(spec.schema(x=3)) == {"echoed": 3}


def test_tool_file_with_non_strict_model_is_rejected(tmp_path: Path):
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    (tools_dir / "lax.py").write_text(
        "from pydantic import BaseModel\n\n"
        "class schema(BaseModel):\n    x: int\n\n"
        "def run(args):\n    return args\n",
        encoding="utf-8",
    )
    with pytest.raises(ImportError, match="strict model"):
        loader.discover_tools(tools_dir)


def test_tool_file_missing_parts_fails_loudly(tmp_path: Path):
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    (tools_dir / "broken.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ImportError, match="schema"):
        loader.discover_tools(tools_dir)
