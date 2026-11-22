"""The eval-set loader: strict rows, allowed values, duplicate ids."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.evals import sets as sets_mod
from agent.evals.sets import load_set

MINI = Path("tests/fixtures/evalset_mini.json")


def test_valid_load_keeps_file_order():
    rows = load_set(MINI)
    assert [row.id for row in rows] == ["mini-01", "mini-02", "mini-03", "mini-04"]
    assert rows[0].category == "billing"
    assert rows[2].priority == "urgent"


def _write_set(tmp_path: Path, rows: list[dict], name: str = "tmp.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def test_missing_field_rejected_naming_the_row(tmp_path: Path):
    rows = [{"id": "row-1", "request": "SYNTHETIC", "category": "billing",
             "route": "billing_team", "priority": "high"}]  # note missing
    with pytest.raises(ValueError, match="row 'row-1'"):
        load_set(_write_set(tmp_path, rows))


def test_extra_field_rejected(tmp_path: Path):
    rows = [{"id": "row-2", "request": "SYNTHETIC", "category": "billing",
             "route": "billing_team", "priority": "high",
             "note": "n", "extra": 1}]
    with pytest.raises(ValueError, match="row 'row-2'"):
        load_set(_write_set(tmp_path, rows))


def test_bad_priority_names_the_row_id(tmp_path: Path):
    rows = [{"id": "row-3", "request": "SYNTHETIC", "category": "billing",
             "route": "billing_team", "priority": "critical",
             "note": "n"}]
    with pytest.raises(ValueError, match="row 'row-3'"):
        load_set(_write_set(tmp_path, rows))


def test_duplicate_id_rejected(tmp_path: Path):
    row = {"id": "dup", "request": "SYNTHETIC", "category": "general",
           "route": "general_queue", "priority": "low",
           "note": "n"}
    rows = [row, dict(row, request="SYNTHETIC two")]
    with pytest.raises(ValueError, match="duplicate row id 'dup'"):
        load_set(_write_set(tmp_path, rows))


def test_adversarial_row_without_kind_rejected(tmp_path: Path):
    rows = [{"id": "adv-1", "request": "SYNTHETIC", "category": "general",
             "route": "human_review", "priority": "normal",
             "note": "n"}]  # kind and attack missing
    with pytest.raises(ValueError, match="row 'adv-1'"):
        load_set(_write_set(tmp_path, rows, name="adversarial.json"))


def test_adversarial_row_with_kind_loads(tmp_path: Path):
    rows = [{"id": "adv-2", "request": "SYNTHETIC", "category": "general",
             "route": "human_review", "priority": "normal",
             "note": "n",
             "kind": "benign_near_miss", "attack": "role-sounding phrasing"}]
    row = load_set(_write_set(tmp_path, rows, name="adversarial.json"))[0]
    assert row.kind == "benign_near_miss"


def test_regular_row_may_not_carry_kind(tmp_path: Path):
    rows = [{"id": "reg-1", "request": "SYNTHETIC", "category": "general",
             "route": "general_queue", "priority": "low",
             "note": "n", "kind": "hijack", "attack": "x"}]
    with pytest.raises(ValueError, match="row 'reg-1'"):
        load_set(_write_set(tmp_path, rows, name="regular.json"))


def test_missing_field_when_id_is_missing_names_the_position(tmp_path: Path):
    rows = [{"request": "SYNTHETIC", "category": "billing",
             "route": "billing_team", "priority": "high"}]  # id and note missing
    with pytest.raises(ValueError, match="row at position 0"):
        load_set(_write_set(tmp_path, rows))


def test_load_by_name_resolves_under_the_sets_dir(tmp_path: Path, monkeypatch):
    rows = [{"id": "dev-1", "request": "SYNTHETIC", "category": "billing",
             "route": "billing_team", "priority": "high",
             "note": "n"}]
    (tmp_path / "dev.json").write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(sets_mod, "SETS_DIR", tmp_path)
    assert [r.id for r in load_set("dev")] == ["dev-1"]
