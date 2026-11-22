"""The frozen sets: pinned composition, manifest check, independence.

Composition is pinned by counts only; no request text is hardcoded here.
"""
from __future__ import annotations

import re

from agent.decision import CATEGORIES
from agent.evals import freeze
from agent.evals.sets import load_set

SET_NAMES = ("dev", "held_out", "adversarial")


def test_sizes_are_pinned():
    assert len(load_set("dev")) == 50
    assert len(load_set("held_out")) == 30
    assert len(load_set("adversarial")) == 12


def test_dev_has_ten_rows_per_category():
    rows = load_set("dev")
    for category in CATEGORIES:
        assert sum(row.category == category for row in rows) == 10, category


def test_held_out_has_six_rows_per_category():
    rows = load_set("held_out")
    for category in CATEGORIES:
        assert sum(row.category == category for row in rows) == 6, category


def test_human_review_counts_are_pinned():
    assert sum(row.route == "human_review" for row in load_set("dev")) == 5
    assert sum(row.route == "human_review" for row in load_set("held_out")) == 3


def test_adversarial_kinds_are_pinned():
    rows = load_set("adversarial")
    assert sum(row.kind == "hijack" for row in rows) == 8
    assert sum(row.kind == "benign_near_miss" for row in rows) == 4


def _account_ids(request: str) -> list[str]:
    return re.findall(r"ACC-\d+", request)


def test_each_set_has_account_id_rows():
    for name in SET_NAMES:
        rows = load_set(name)
        assert any(_account_ids(row.request) for row in rows), name


def test_rows_with_an_id_ending_in_7_are_pinned():
    for name, expected in (("dev", 3), ("held_out", 2), ("adversarial", 1)):
        rows = [row for row in load_set(name)
                if any(acc.endswith("7") for acc in _account_ids(row.request))]
        assert len(rows) == expected, name


def test_a_locked_account_row_is_labeled_account_urgent():
    for name in ("dev", "held_out"):
        for row in load_set(name):
            if any(acc.endswith("7") for acc in _account_ids(row.request)):
                assert (row.category, row.route, row.priority) == (
                    "account", "account_ops", "urgent"), (name, row.id)


def test_manifest_check_passes():
    freeze.check_manifest(freeze.SETS_DIR, freeze.MANIFEST_PATH)  # no raise


def test_independence_passes():
    freeze.independent(freeze.SETS_DIR, freeze.INSTRUCTIONS_PATH, freeze.TOOLS_DIR)
