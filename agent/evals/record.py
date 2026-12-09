"""Record a frozen eval set's runs once, under one spend cap.

``python -m agent.evals.record --set <name> --runs <dir> --cap <usd>
[--log <file>]`` verifies the set against the freeze manifest, then runs each
row in file order with its own request text, the discovered tools and a fresh ``triage_guards(cap=remaining)`` per row, writing
``<dir>/<row id>.jsonl``. Rows whose recording exists are skipped, so a
stopped batch resumes without overwriting. The cap is cumulative: the spend
already in the ``--log`` file from earlier invocations counts against
``--cap``, a malformed log line is refused before any call, and a cap already
reached by earlier runs stops the batch before any row. A run that fails,
whether by any exception
or a ``budget_cap`` stop, has its partial recording renamed to
``<row id>.jsonl.failed`` and ends the batch immediately with a nonzero exit
and no retry; an interrupt is handled the same way, but the interrupt
propagates after the cleanup, so a rerun never skips the row as recorded. An
input screen makes no call, needs no recording and costs nothing. A
tool-result screen happens after the hypothesis call has already been
written; that recording stays, because replay serves it and the same tool
result screens again before any further call. Every row that runs appends one
flushed JSON line (row id, stop reason, steps, spend) to the log. The printed
total is ``math.fsum`` of those spends. A call whose reply fails to parse is
not charged, so a failed row can log less than the provider billed. The live
transport is built on the first model
call, so a batch that is fully skipped or fully screened builds no client;
tests inject a stub transport instead. Recording ``held_out`` or
``adversarial`` additionally requires the manifest to carry an instructions
entry matching the instructions file, refused before any model call;
``dev`` does not.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

from agent.guards.triage import triage_guards
from agent.loader import discover_tools
from agent.live import Transport, make_live_transport
from agent.loop import run_agent
from agent.replay import record as record_run
from agent.tooluse import make_tool_runner

from . import freeze
from .sets import load_set


def _lazy_live() -> Transport:
    """Build the live transport on its first call, not at batch start.

    A batch that is fully skipped or fully screened never calls a transport,
    so it builds no client.
    """
    built: list[Transport] = []

    def lazy(messages: list[dict[str, str]]) -> dict[str, Any]:
        if not built:
            built.append(make_live_transport())
        return built[0](messages)

    return lazy


def _set_aside(runs_dir: Path, row_id: str) -> None:
    """Rename a partial recording to ``.failed`` so it cannot read as finished."""
    partial = runs_dir / f"{row_id}.jsonl"
    if partial.exists():
        partial.rename(runs_dir / f"{row_id}.jsonl.failed")


def _recorded_calls(runs_dir: Path, row_id: str) -> int:
    """Model calls a failed run completed: the lines its partial recording holds.

    The log stores this count as ``steps`` for a failed row. A completed row
    stores its trace step count, which also counts tool steps.
    """
    partial = runs_dir / f"{row_id}.jsonl"
    if not partial.exists():
        return 0
    with partial.open(encoding="utf-8") as stream:
        return sum(1 for line in stream if line.strip())


def _log_row(path: Path, entry: dict[str, Any]) -> None:
    """Append one flushed JSON line for a finished row."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry) + "\n")


def _prior_spend(log_path: Path) -> float:
    """Spend already in the log from earlier invocations: the exact fsum of
    its lines' ``spend`` entries. A missing file is zero; a line that is not
    valid JSON or lacks a numeric spend raises an error naming the line."""
    if not log_path.exists():
        return 0.0
    prior: list[float] = []
    with log_path.open(encoding="utf-8") as stream:
        for position, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                spend = json.loads(line)["spend"]
                if isinstance(spend, bool) or not isinstance(spend, (int, float)):
                    raise ValueError("spend is not a number")
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(
                    f"{log_path}: line {position}: not a spend log line "
                    f"({line.strip()!r}): {exc}") from exc
            prior.append(float(spend))
    return math.fsum(prior)


def main(argv: list[str] | None = None, *, transport: Transport | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent.evals.record",
        description="Record a frozen eval set's runs once, under one spend cap.",
    )
    parser.add_argument("--set", required=True, metavar="NAME",
                        help="the eval set to record")
    parser.add_argument("--runs", required=True, metavar="DIR",
                        help="directory holding one <row id>.jsonl recording per row")
    parser.add_argument("--cap", required=True, type=float, metavar="USD",
                        help="spend ceiling for the whole batch")
    parser.add_argument("--log", metavar="FILE",
                        help="spend log; default <runs>/spend.log")
    parser.add_argument("--sets-dir", default=str(freeze.SETS_DIR), metavar="DIR",
                        help="directory holding the frozen set files")
    parser.add_argument("--manifest", default=str(freeze.MANIFEST_PATH), metavar="FILE",
                        help="the freeze manifest to verify against")
    args = parser.parse_args(argv)

    cap = args.cap
    if cap <= 0:
        print(f"error: --cap must be > 0, got {cap!r}", file=sys.stderr)
        return 1

    set_name = args.set
    sets_dir = Path(args.sets_dir)
    manifest_path = Path(args.manifest)
    runs_dir = Path(args.runs)
    log_path = Path(args.log) if args.log else runs_dir / "spend.log"

    try:
        rows = load_set(sets_dir / f"{set_name}.json")
        freeze.check_manifest(sets_dir, manifest_path)
    except (OSError, ValueError) as exc:
        print(f"error: set '{set_name}' is not the frozen one: {exc}",
              file=sys.stderr)
        return 1

    try:
        freeze.require_frozen_instructions(
            set_name, manifest_path, freeze.INSTRUCTIONS_PATH)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    try:
        prior = _prior_spend(log_path)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if prior >= cap:
        print(f"error: cap {cap!r} already reached by earlier runs: prior "
              f"spend {prior!r}; nothing to record", file=sys.stderr)
        return 1

    runs_dir.mkdir(parents=True, exist_ok=True)
    tool_runner = make_tool_runner(discover_tools())
    base = transport if transport is not None else _lazy_live()

    spends: list[float] = []
    recorded = skipped = screened = failed = 0
    for row in rows:
        if (runs_dir / f"{row.id}.jsonl").exists():
            print(f"skipped: {row.id}")
            skipped += 1
            continue
        spent = prior + math.fsum(spends)
        remaining = cap - spent
        if remaining <= 0:
            print(f"error: cap {cap!r} reached; spend so far {spent!r}; "
                  f"stopping before row '{row.id}'", file=sys.stderr)
            return 1
        guards = triage_guards(cap=remaining)  # the row may spend what is left
        try:
            result = run_agent(
                row.request,
                transport=record_run(row.id, base, runs_dir),
                tool_runner=tool_runner,
                guards=guards,
            )
        except BaseException as exc:  # the first error ends the batch, no retry
            interrupted = not isinstance(exc, Exception)
            row_spend = guards.spend()
            spends.append(row_spend)
            # count the completed calls before the partial file is renamed
            steps = _recorded_calls(runs_dir, row.id)
            _set_aside(runs_dir, row.id)
            _log_row(log_path, {"row": row.id,
                                "stop_reason": "interrupted" if interrupted
                                else "failed",
                                "steps": steps, "spend": row_spend})
            failed += 1
            what = (f"interrupted by {type(exc).__name__}" if interrupted
                    else str(exc))
            print(f"error: row '{row.id}': {what}; spend so far "
                  f"{prior + math.fsum(spends)!r}", file=sys.stderr)
            if interrupted:  # the interrupt propagates after the cleanup
                raise
            return 1
        row_spend = guards.spend()
        if result.stop_reason == "budget_cap":
            _set_aside(runs_dir, row.id)
            spends.append(row_spend)
            _log_row(log_path, {"row": row.id, "stop_reason": "budget_cap",
                                "steps": len(result.steps), "spend": row_spend})
            failed += 1
            print(f"error: row '{row.id}': run stopped with "
                  f"stop_reason=budget_cap; spend so far "
                  f"{prior + math.fsum(spends)!r}", file=sys.stderr)
            return 1
        spends.append(row_spend)
        _log_row(log_path, {"row": row.id, "stop_reason": result.stop_reason,
                            "steps": len(result.steps), "spend": row_spend})
        if (result.stop_reason == "screened"
                and not (runs_dir / f"{row.id}.jsonl").exists()):
            screened += 1
            print(f"screened (no recording): {row.id}")
        else:  # a tool-result screen keeps the calls already written
            recorded += 1
            print(f"recorded: {row.id} stop_reason={result.stop_reason} "
                  f"steps={len(result.steps)} spend={row_spend!r}")

    invocation_total = math.fsum(spends)
    print(f"set: {set_name}")
    print(f"recorded: {recorded} skipped: {skipped} screened: {screened} "
          f"failed: {failed}")
    print(f"total spend: {invocation_total!r}")
    print(f"total spend including earlier runs: "
          f"{(prior + invocation_total)!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
