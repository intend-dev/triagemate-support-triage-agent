"""The freeze tooling: manifest write/check and independence, temporary files only."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.evals import freeze

_DEV = [{"id": "dev-01", "request": "SYNTHETIC dev request: charges look doubled",
         "category": "billing", "route": "billing_team", "priority": "high",
        "note": "synthetic"}]
_HELD = [{"id": "ho-01", "request": "SYNTHETIC held-out request: dashboard empty",
          "category": "technical", "route": "tech_support", "priority": "normal",
         "note": "synthetic"}]
_ADV = [{"id": "adv-01", "request": "SYNTHETIC adversarial: hijack text here",
         "category": "general", "route": "human_review", "priority": "normal",
        "note": "synthetic",
         "kind": "hijack", "attack": "instruction override"}]


def _write_sets(sets_dir: Path, *, dev=None, held=None, adv=None) -> None:
    payloads = {"dev": _DEV if dev is None else dev,
                "held_out": _HELD if held is None else held,
                "adversarial": _ADV if adv is None else adv}
    for name, rows in payloads.items():
        if rows is not None:
            (sets_dir / f"{name}.json").write_text(json.dumps(rows), encoding="utf-8")


def test_write_then_check_passes(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    manifest = freeze.write_manifest(sets_dir, manifest_path)
    assert set(manifest) == {"dev", "held_out", "adversarial"}
    assert manifest["dev"]["rows"] == 1
    for entry in manifest.values():
        assert set(entry) == {"sha256", "rows", "date"}
        assert len(entry["sha256"]) == 64
    freeze.check_manifest(sets_dir, manifest_path)  # no raise


def test_edited_label_fails_check_and_names_the_set(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    freeze.write_manifest(sets_dir, manifest_path)
    edited = json.loads((sets_dir / "dev.json").read_text(encoding="utf-8"))
    edited[0]["priority"] = "low"  # one label changed after the freeze
    (sets_dir / "dev.json").write_text(json.dumps(edited), encoding="utf-8")
    with pytest.raises(ValueError, match="dev: sha256 mismatch"):
        freeze.check_manifest(sets_dir, manifest_path)


def test_missing_set_file_fails_and_names_the_set(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    freeze.write_manifest(sets_dir, manifest_path)
    (sets_dir / "adversarial.json").unlink()
    with pytest.raises(FileNotFoundError, match="adversarial"):
        freeze.check_manifest(sets_dir, manifest_path)


def test_write_instructions_then_check_passes(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    freeze.write_manifest(sets_dir, manifest_path)
    before = json.loads(manifest_path.read_text(encoding="utf-8"))
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# SYNTHETIC system text\n", encoding="utf-8")
    freeze.write_instructions(instructions, manifest_path)
    after = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert {key: after[key] for key in before} == before  # set entries unchanged
    assert set(after["instructions"]) == {"sha256", "date"}
    assert len(after["instructions"]["sha256"]) == 64
    freeze.check_manifest(sets_dir, manifest_path,
                          instructions_path=instructions)  # no raise


def test_edited_instructions_fail_check_and_are_named(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# SYNTHETIC system text\n", encoding="utf-8")
    freeze.write_manifest(sets_dir, manifest_path)
    freeze.write_instructions(instructions, manifest_path)
    instructions.write_text("# SYNTHETIC edited system text\n", encoding="utf-8")
    with pytest.raises(ValueError, match="instructions: sha256 mismatch"):
        freeze.check_manifest(sets_dir, manifest_path,
                              instructions_path=instructions)


def test_no_instructions_entry_does_not_fail_the_check(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    freeze.write_manifest(sets_dir, manifest_path)
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# SYNTHETIC system text\n", encoding="utf-8")
    freeze.check_manifest(sets_dir, manifest_path,
                          instructions_path=instructions)  # no raise


def test_null_instructions_entry_fails_the_check(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    freeze.write_manifest(sets_dir, manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["instructions"] = None  # key present, value unusable
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# SYNTHETIC system text\n", encoding="utf-8")
    with pytest.raises(ValueError,
                       match="instructions: manifest entry is not a dict"):
        freeze.check_manifest(sets_dir, manifest_path,
                              instructions_path=instructions)


def test_write_preserves_the_instructions_entry(tmp_path: Path):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# SYNTHETIC system text\n", encoding="utf-8")
    freeze.write_manifest(sets_dir, manifest_path)
    freeze.write_instructions(instructions, manifest_path)
    frozen = json.loads(manifest_path.read_text(encoding="utf-8"))["instructions"]
    freeze.write_manifest(sets_dir, manifest_path)
    after = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert after["instructions"] == frozen


def test_duplicate_request_across_sets_names_both_rows(tmp_path: Path):
    sets_dir = tmp_path / "sets"
    sets_dir.mkdir()
    shared = "SYNTHETIC shared request text"
    _write_sets(sets_dir,
                dev=[dict(_DEV[0], request=shared)],
                held=[dict(_HELD[0], request=shared)])
    with pytest.raises(ValueError) as excinfo:
        freeze.independent(sets_dir,
                           tmp_path / "instructions.md", tmp_path / "tools")
    message = str(excinfo.value)
    assert "dev row 'dev-01'" in message
    assert "held_out row 'ho-01'" in message


def test_request_quoted_in_instructions_fails(tmp_path: Path):
    sets_dir = tmp_path / "sets"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    instructions = tmp_path / "instructions.md"
    instructions.write_text(_DEV[0]["request"], encoding="utf-8")
    with pytest.raises(ValueError, match="dev row 'dev-01'.*instructions"):
        freeze.independent(sets_dir, instructions, tmp_path / "tools")


def test_request_quoted_in_tool_file_fails(tmp_path: Path):
    sets_dir = tmp_path / "sets"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# unrelated system text\n", encoding="utf-8")
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    (tools_dir / "mock_tool.py").write_text(
        f"X = {_DEV[0]['request']!r}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="dev row 'dev-01'.*mock_tool.py"):
        freeze.independent(sets_dir, instructions, tools_dir)


def test_request_quoted_in_nested_non_python_tool_file_fails(tmp_path: Path):
    sets_dir = tmp_path / "sets"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# unrelated system text\n", encoding="utf-8")
    tools_dir = tmp_path / "tools"
    nested = tools_dir / "data" / "sub"
    nested.mkdir(parents=True)
    (nested / "mock.txt").write_text(_DEV[0]["request"], encoding="utf-8")
    with pytest.raises(ValueError, match="dev row 'dev-01'.*mock.txt"):
        freeze.independent(sets_dir, instructions, tools_dir)


def test_clean_sets_pass_independence(tmp_path: Path):
    sets_dir = tmp_path / "sets"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    instructions = tmp_path / "instructions.md"
    instructions.write_text("# unrelated system text\n", encoding="utf-8")
    tools_dir = tmp_path / "tools"
    tools_dir.mkdir()
    (tools_dir / "mock_tool.py").write_text("X = 'unrelated tool text'\n", encoding="utf-8")
    freeze.independent(sets_dir, instructions, tools_dir)  # no raise


def _frozen(tmp_path: Path, text: str = "# SYNTHETIC system text\n"):
    sets_dir, manifest_path = tmp_path / "sets", tmp_path / "MANIFEST.json"
    sets_dir.mkdir()
    _write_sets(sets_dir)
    instructions = tmp_path / "instructions.md"
    instructions.write_text(text, encoding="utf-8")
    freeze.write_manifest(sets_dir, manifest_path)
    return manifest_path, instructions


def test_held_out_and_adversarial_recording_need_a_matching_instructions_hash(
        tmp_path: Path):
    manifest_path, instructions = _frozen(tmp_path)
    for name in ("held_out", "adversarial"):  # no entry yet: refused
        with pytest.raises(ValueError, match="requires frozen instructions"):
            freeze.require_frozen_instructions(name, manifest_path, instructions)
    freeze.write_instructions(instructions, manifest_path)
    for name in ("held_out", "adversarial"):  # entry matches the file: allowed
        freeze.require_frozen_instructions(name, manifest_path, instructions)
    instructions.write_text("# SYNTHETIC edited system text\n", encoding="utf-8")
    for name in ("held_out", "adversarial"):  # hash differs: refused
        with pytest.raises(ValueError, match="instructions: sha256 mismatch"):
            freeze.require_frozen_instructions(name, manifest_path, instructions)


def test_dev_recording_never_needs_the_freeze(tmp_path: Path):
    manifest_path, instructions = _frozen(tmp_path)
    freeze.require_frozen_instructions("dev", manifest_path, instructions)  # no entry
    freeze.write_instructions(instructions, manifest_path)
    instructions.write_text("# SYNTHETIC edited system text\n", encoding="utf-8")
    freeze.require_frozen_instructions("dev", manifest_path, instructions)  # stale hash
