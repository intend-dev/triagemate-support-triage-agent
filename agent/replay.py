"""Record once, replay at $0.

One recordings path: a recording is JSONL per run under ``agent/runs/`` — one
record per model call with the request, the response, and its cost.
``--replay`` takes a recording name resolved under ``agent/runs/``.

Replay is an injected transport, so the loop cannot tell replay from live.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from .loader import AGENT_ROOT

RUNS_DIR = AGENT_ROOT / "runs"

Transport = Callable[[list[dict[str, str]]], dict[str, Any]]


class ReplayExhausted(RuntimeError):
    """The recording ran out of responses before the run finished."""


def recording_path(name: str, runs_dir: Path | None = None) -> Path:
    return (runs_dir or RUNS_DIR) / f"{name}.jsonl"


def resolve_recording(name: str) -> Path:
    """Resolve a recording name under agent/runs/ (subfolders allowed)."""
    path = RUNS_DIR / f"{name}.jsonl"
    if path.exists():
        return path
    raise FileNotFoundError(f"no recording named {name!r} under agent/runs")


def record(
    name: str,
    transport: Transport,
    runs_dir: Path | None = None,
) -> Transport:
    """Wrap a live transport so every call is written to the recording.

    Recording to an existing name is refused with a clear error: recordings
    are never appended to.
    """
    path = recording_path(name, runs_dir)
    if path.exists():
        raise FileExistsError(
            f"recording {name!r} already exists at {path}; recordings are never appended"
        )

    stream = None  # opened lazily: created only when the first record is written

    def recording_transport(messages: list[dict[str, str]]) -> dict[str, Any]:
        nonlocal stream
        response = transport(messages)  # the call first: a raising transport leaves no file
        if stream is None:
            path.parent.mkdir(parents=True, exist_ok=True)
            stream = path.open("x", encoding="utf-8")
        stream.write(
            json.dumps(
                {"request": messages, "response": response,
                 "cost": float(response.get("cost", 0.0))},
                ensure_ascii=False,
            )
            + "\n"
        )
        stream.flush()
        return response

    return recording_transport


def replay(name: str, runs_dir: Path | None = None) -> Transport:
    """Build a transport that serves the recorded responses in order.

    ``runs_dir`` loads a recording from an arbitrary directory (the eval
    command uses it for per-row recordings); without it the name resolves
    under ``agent/runs/``.
    """
    if runs_dir is not None:
        path = runs_dir / f"{name}.jsonl"
        if not path.exists():
            raise FileNotFoundError(f"no recording named {name!r} under {runs_dir}")
    else:
        path = resolve_recording(name)
    responses: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            line = line.strip()
            if line:
                responses.append(json.loads(line)["response"])
    position = 0

    def replay_transport(messages: list[dict[str, str]]) -> dict[str, Any]:
        nonlocal position
        if position >= len(responses):
            raise ReplayExhausted(
                f"recording {name!r} has {len(responses)} calls; the run wanted one more"
            )
        response = responses[position]
        position += 1
        return response

    replay_transport.total_cost = lambda: sum(float(r.get("cost", 0.0)) for r in responses)  # type: ignore[attr-defined]
    return replay_transport
