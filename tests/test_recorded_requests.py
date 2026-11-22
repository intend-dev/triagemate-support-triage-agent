"""The recorded-request check: the shipped code rebuilds every recorded request.

This pins the instructions, the loop, the live transport's message shape and
the tools: any change that alters a request the model saw makes a recording
stale, and this test fails.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from agent.evals.replay_set import matching_requests
from agent.evals.sets import load_set

ROOT = Path(__file__).resolve().parents[1]

#: The recordings made with the shipped instructions. The rejected tuning
#: pass is absent on purpose: it used an instructions text that was removed.
CANDIDATES = [
    ("dev", "agent/runs/dev"),
    ("held_out", "agent/runs/held_out"),
    ("adversarial", "agent/runs/adversarial"),
]
PRESENT = [(name, runs) for name, runs in CANDIDATES if (ROOT / runs).is_dir()]


def test_the_held_out_recordings_exist() -> None:
    assert ("held_out", "agent/runs/held_out") in PRESENT


@pytest.mark.parametrize(("name", "runs"), PRESENT)
def test_every_recorded_request_equals_the_request_the_code_builds(
        name: str, runs: str) -> None:
    matched, checked = matching_requests(load_set(name), ROOT / runs)
    assert checked > 0
    assert matched == checked, f"{name}: {checked - matched} of {checked} recordings are stale"
