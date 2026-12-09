"""The recorded-request check: the shipped code rebuilds the messages of every
recorded request in the final recording directories.

This pins the instructions, the loop and the tools: a change that alters a
message the model saw makes a recording stale, and this test fails. It does not
compare the live transport's parameters. The response schema, the model name and
the token limit are not stored in a recording.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from agent.evals.replay_set import matching_requests
from agent.evals.sets import load_set

ROOT = Path(__file__).resolve().parents[1]

#: The recordings made with the shipped instructions. The first run (the -v1
#: directories) and the rejected tuning pass used earlier instruction texts, so
#: they are absent on purpose.
CANDIDATES = [
    ("dev", "agent/runs/dev"),
    ("held_out", "agent/runs/held_out"),
    ("adversarial", "agent/runs/adversarial"),
]
PRESENT = [(name, runs) for name, runs in CANDIDATES if (ROOT / runs).is_dir()]

FIRST_RUN = ("dev-v1", "held_out-v1", "adversarial-v1")


def test_the_first_run_recordings_are_kept() -> None:
    for name in FIRST_RUN:
        assert (ROOT / "agent" / "runs" / name).is_dir(), name


def test_the_held_out_recordings_exist() -> None:
    assert ("held_out", "agent/runs/held_out") in PRESENT


@pytest.mark.parametrize(("name", "runs"), PRESENT)
def test_every_recorded_request_equals_the_request_the_code_builds(
        name: str, runs: str) -> None:
    matched, checked = matching_requests(load_set(name), ROOT / runs)
    assert checked > 0
    assert matched == checked, f"{name}: {checked - matched} of {checked} recordings are stale"
