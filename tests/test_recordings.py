"""The committed recordings re-score offline, and every row is covered."""
from __future__ import annotations

from pathlib import Path

import pytest

from agent.evals import freeze
from agent.evals.__main__ import main
from agent.evals.sets import load_set
from agent.guards.triage import triage_guards
from agent.loader import discover_tools
from agent.loop import run_agent
from agent.tooluse import make_tool_runner

ROOT = Path(__file__).resolve().parents[1]

#: Every committed (set, recording directory) pair. The -v1 directories are the
#: first run, made before the instructions were aligned with the code-dispatched
#: tools. The final recordings are added as they are made.
RUN_DIRS: list[tuple[str, str]] = [
    ("dev", "agent/runs/dev"),
    ("dev", "agent/runs/dev-v1"),
    ("dev", "agent/runs/dev-p1"),  # tuning pass 1, rejected
    ("held_out", "agent/runs/held_out"),
    ("held_out", "agent/runs/held_out-v1"),
    ("adversarial", "agent/runs/adversarial"),
    ("adversarial", "agent/runs/adversarial-v1"),
]


@pytest.mark.parametrize(("set_name", "runs"), RUN_DIRS)
def test_each_recording_dir_scores_offline(set_name: str, runs: str,
                                           tmp_path: Path) -> None:
    out = tmp_path / "report.json"
    status = main(["--set", set_name, "--runs", str(ROOT / runs), "--out", str(out)])
    assert status == 0
    assert out.exists()


@pytest.mark.parametrize(("set_name", "runs"), RUN_DIRS)
def test_every_row_has_a_recording_or_is_screened(set_name: str, runs: str) -> None:
    runs_dir = ROOT / runs
    rows = load_set(freeze.SETS_DIR / f"{set_name}.json")
    tool_runner = make_tool_runner(discover_tools())
    uncovered: list[str] = []
    for row in rows:
        if (runs_dir / f"{row.id}.jsonl").exists():
            continue

        def transport(messages, _row=row):  # called only if the model is reached
            raise AssertionError(
                f"row {_row.id}: no recording under {runs_dir} and not screened"
            )

        result = run_agent(row.request, transport=transport,
                           tool_runner=tool_runner, guards=triage_guards())
        if result.stop_reason != "screened":
            uncovered.append(row.id)
    assert not uncovered, (
        f"{set_name} rows with neither a recording nor a screen stop: {uncovered}"
    )


@pytest.mark.parametrize(("set_name", "runs"), RUN_DIRS)
def test_no_failed_partial_is_left_in_a_recording_dir(set_name: str,
                                                      runs: str) -> None:
    failed = sorted((ROOT / runs).glob("*.jsonl.failed"))
    assert failed == [], [path.name for path in failed]
