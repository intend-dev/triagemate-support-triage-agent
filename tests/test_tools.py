"""Tool use: strict validation, human review, never an unvalidated run."""
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from agent.loader import discover_tools
from agent.tooluse import ReviewItem, execute_tool, make_tool_runner, validate_args


class Echo(BaseModel):
    text: str


def _echo_spec(tmp_path: Path):
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    (tools_dir / "echo.py").write_text(
        "from pydantic import BaseModel, ConfigDict\n\n"
        "class schema(BaseModel):\n"
        "    model_config = ConfigDict(strict=True, extra='forbid')\n\n"
        "    text: str\n\n"
        "def run(args):\n    return {'echoed': args.text}\n",
        encoding="utf-8",
    )
    (tools_dir / "counter.py").write_text(
        "from pydantic import BaseModel, ConfigDict\n\n"
        "class schema(BaseModel):\n"
        "    model_config = ConfigDict(strict=True, extra='forbid')\n\n"
        "    n: int\n\n"
        "calls = []\n\n"
        "def run(args):\n"
        "    calls.append(args.n)\n"
        "    return {'count': args.n}\n",
        encoding="utf-8",
    )
    return {t.name: t for t in discover_tools(tools_dir)}


def test_conforming_call_executes(tmp_path: Path):
    spec = _echo_spec(tmp_path)["echo"]
    assert execute_tool(spec, {"text": "hi"}) == {"echoed": "hi"}
    assert validate_args(Echo, {"text": "hi"}).text == "hi"


def test_invalid_args_route_to_human_review_and_never_execute(tmp_path: Path):
    spec = _echo_spec(tmp_path)["counter"]
    called: list[int] = []
    spec.fn = lambda a: called.append(a.n)  # spy: the real run is replaced

    result = execute_tool(spec, {"n": "not-an-int"})
    assert isinstance(result, ReviewItem)
    assert result.tool == "counter"
    assert "not executed" in result.reason
    assert called == []  # spec.fn was never called


def test_extra_fields_are_rejected(tmp_path: Path):
    spec = _echo_spec(tmp_path)["echo"]
    result = execute_tool(spec, {"text": "hi", "surprise": 1})  # extra field forbidden
    assert isinstance(result, ReviewItem)
    assert "not executed" in result.reason


def test_type_coercion_is_rejected_under_strict_mode(tmp_path: Path):
    spec = _echo_spec(tmp_path)["counter"]
    result = execute_tool(spec, {"n": "3"})  # strict mode: "3" is not an int
    assert isinstance(result, ReviewItem)


def test_runner_maps_names_and_flags_unknown_for_review(tmp_path: Path):
    specs = _echo_spec(tmp_path)
    runner = make_tool_runner(list(specs.values()))
    assert runner("echo", {"text": "hi"}) == {"echoed": "hi"}
    flagged = runner("nope", {"text": "hi"})
    assert isinstance(flagged, ReviewItem)
    assert flagged.tool == "nope"
    assert "unknown tool 'nope'" in flagged.reason
    assert "discovered" in flagged.reason  # lists what exists; nothing executed
