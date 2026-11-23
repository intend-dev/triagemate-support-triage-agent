"""Run the agent: replay a saved recording, or make one live run on a request.

``python -m agent.run --replay <name>`` resolves ``agent/runs/<name>.jsonl``
(subfolders allowed), replays its recorded request through the discovered
tools and the triage guards, and prints the request, the trace
(thought/action/observation per step), the stop reason, the final answer and
the validated decision or the review flag. No model call is made and nothing
is spent.

``python -m agent.run --live <name> --request "TEXT"`` makes one live run on
the given request: it builds the live transport from ``agent.live``, runs the
loop under the guards and the budget cap (``BUDGET_CAP_USD``), and records
every call to ``agent/runs/<name>.jsonl``. An existing recording name is
refused with a clear error before any call is made. If the run raises after
a call has been written, the partial file is renamed to ``<name>.jsonl.failed``
so the name can be used again. The key comes from the environment. This
command's code does not read or print it.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import replay
from .decision import Decision, validate_decision
from .guards.triage import triage_guards
from .live import Transport, make_live_transport
from .loader import discover_tools
from .loop import RunResult, run_agent
from .tooluse import make_tool_runner


def _recorded_request(path: Path) -> str:
    """The request a recording holds: the first record's first user message,
    with the ``<untrusted>`` and ``</untrusted>`` wrappers removed."""
    records = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError(f"{path}: the recording is empty")
    for message in records[0]["request"]:
        if message.get("role") == "user":
            content = message.get("content", "")
            if content.startswith("<untrusted>") and content.endswith("</untrusted>"):
                return content[len("<untrusted>"):-len("</untrusted>")]
            raise ValueError(
                f"{path}: the first user message is not wrapped in <untrusted> tags"
            )
    raise ValueError(f"{path}: the first record has no user message")


def _run(request: str, transport: Transport) -> RunResult:
    """Run the loop the way the recorder runs it: discovered tools, real guards."""
    specs = discover_tools()
    return run_agent(
        request,
        transport=transport,
        tool_runner=make_tool_runner(specs),
        guards=triage_guards(),
    )


def _print_result(request: str, result: RunResult) -> None:
    print(f"request: {request}")
    for step in result.steps:
        print(
            f"step={step.step} state={step.state} "
            f"thought={step.thought} action={step.action} observation={step.observation}"
        )
    print(result.log[-1])
    print(f"final answer: {result.final_answer}")
    if result.final_answer is not None:
        outcome = validate_decision(result.final_answer)
        if isinstance(outcome, Decision):
            print(f"decision: {outcome.model_dump_json()}")
        else:
            print(f"decision: {outcome}")


def _run_replay(name: str) -> int:
    try:
        path = replay.resolve_recording(name)
        request = _recorded_request(path)
        result = _run(request, replay.replay(name))
    except (FileNotFoundError, ValueError, replay.ReplayExhausted) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    _print_result(request, result)
    return 0


def _run_live(name: str, request: str) -> int:
    recording = replay.recording_path(name)
    if recording.exists():
        print(
            f"error: recording {name!r} already exists at {recording}; "
            "recordings are never appended",
            file=sys.stderr,
        )
        return 2
    try:
        result = _run(request, replay.record(name, make_live_transport()))
    except BaseException as exc:
        if recording.exists():
            recording.rename(recording.with_name(recording.name + ".failed"))
        if not isinstance(exc, Exception):
            raise
        print(f"error: {exc}", file=sys.stderr)
        return 2
    _print_result(request, result)
    if recording.exists():
        print(f"recorded: agent/runs/{name}.jsonl spend: {result.spend:.4f}")
    else:
        print("no model call was made, so nothing was recorded")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent.run",
        description="Replay a saved recording, or make one live run on a request.",
    )
    parser.add_argument("--replay", metavar="NAME",
                        help="replay a recording resolved under agent/runs/")
    parser.add_argument("--live", metavar="NAME",
                        help="make one live run recorded to agent/runs/NAME.jsonl")
    parser.add_argument("--request", metavar="TEXT",
                        help="the request text for --live (required with --live)")
    args = parser.parse_args(argv)
    if (args.replay is None) == (args.live is None):
        parser.error("choose exactly one of --replay <name> or --live <name>")
    if args.live is not None and args.request is None:
        parser.error('--live needs --request "TEXT": the request the run answers')
    if args.replay is not None and args.request is not None:
        parser.error("--request belongs to --live only")
    if args.replay is not None:
        return _run_replay(args.replay)
    return _run_live(args.live, args.request)


if __name__ == "__main__":
    sys.exit(main())
