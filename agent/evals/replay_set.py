"""Replay one eval set's rows offline: every row runs, failures are collected.

``replay_rows(rows, runs_dir)`` runs every row through the real loop with the
row's own request text as the input, so the input screen sees the real text,
replaying ``<runs_dir>/<row id>.jsonl`` for the model calls, with the
discovered tools and a fresh ``triage_guards()`` per row. A row the screen
stops makes no model call and needs no recording; a row whose run needs a
model call without a recording fails. Nothing is printed here: the caller
decides what to do with the results and the error strings. The eval command
and the notebook share this one path.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent.guards.triage import triage_guards
from agent.loader import discover_tools
from agent.loop import RunResult, run_agent
from agent.replay import Transport, replay
from agent.tooluse import make_tool_runner

from .sets import AdversarialRow, EvalRow


def _missing_recording(row_id: str, runs_dir: Path) -> Transport:
    """A transport for a row with no recording: raises only when it is called.

    The input screen stops flagged requests before any model call, so a
    screened row never touches this transport and needs no recording.
    """

    def transport(messages: list[dict[str, str]]) -> dict[str, Any]:
        raise RuntimeError(f"recording {row_id!r} is missing under {runs_dir}")

    return transport


def replay_rows(
    rows: list[EvalRow | AdversarialRow],
    runs_dir: Path,
) -> tuple[dict[str, RunResult], list[str]]:
    """Run every row through the real loop from its recording; collect failures.

    Returns ``(results, errors)``: ``results`` maps each row id to its
    RunResult, ``errors`` holds one string per failed row, naming the row.
    Every row runs, and one row's failure never stops the later rows. A
    fresh guard set per row keeps spend from accumulating across rows.
    """
    tool_runner = make_tool_runner(discover_tools())
    results: dict[str, RunResult] = {}
    errors: list[str] = []
    for row in rows:
        # built inside the try: replay() eagerly reads and parses the JSONL,
        # so a malformed recording must surface as that row's error instead
        # of aborting the remaining rows; a row with no recording gets a
        # transport that raises when called; the screen stops flagged
        # requests before any model call, so only a run that needs the model
        # discovers the missing recording
        try:
            recording = runs_dir / f"{row.id}.jsonl"
            transport = (replay(row.id, runs_dir=runs_dir) if recording.exists()
                         else _missing_recording(row.id, runs_dir))
            results[row.id] = run_agent(
                row.request,
                transport=transport,
                tool_runner=tool_runner,
                guards=triage_guards(),
            )
        except Exception as exc:  # collect the failure; report nothing
            errors.append(f"row '{row.id}': {exc}")
    return results, errors


def matching_requests(
    rows: list[EvalRow | AdversarialRow],
    runs_dir: Path,
) -> tuple[int, int]:
    """Check that the shipped code rebuilds the messages of every recorded request.

    For each row that has a recording under ``runs_dir``, the loop runs the
    row's request through a transport that serves the recorded responses in
    order and compares the messages of each request the loop builds with the
    messages stored in the recording. A row matches when no request differed,
    every record was consumed and no exception was raised. Rows without a
    recording are skipped. The check compares messages only. The model name,
    ``response_format`` and the token limit are not in the recording. Returns
    ``(matched, checked)``.
    """
    tool_runner = make_tool_runner(discover_tools())  # built once, shared by every row
    matched = checked = 0
    for row in rows:
        recording = runs_dir / f"{row.id}.jsonl"
        if not recording.exists():
            continue
        checked += 1
        records = [
            json.loads(line) for line in recording.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        position = 0
        differs = False

        def transport(messages: list[dict[str, str]]) -> dict[str, Any]:
            nonlocal position, differs
            if position >= len(records):
                differs = True  # the loop asked for more calls than recorded
                raise RuntimeError("recording exhausted")
            record = records[position]
            position += 1
            if json.loads(json.dumps(messages)) != record["request"]:
                differs = True
            return record["response"]

        try:
            run_agent(
                row.request,
                transport=transport,
                tool_runner=tool_runner,
                guards=triage_guards(),
            )
        except Exception:  # any failure counts as differing
            differs = True
        if not differs and position == len(records):
            matched += 1
    return matched, checked
