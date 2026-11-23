"""Freezing eval sets: a SHA256 manifest, its check, and the independence rule.

``MANIFEST.json`` records, per set, the SHA256 of the file bytes, the row
count and the freeze date; ``check_manifest`` compares hashes and row counts
(the date is recorded, not compared). The manifest can also record the
instructions file's SHA256 and date under ``instructions``; when that entry
is present, ``check_manifest`` verifies the hash too and raises naming the
instructions on a mismatch or a malformed entry. ``require_frozen_instructions``
refuses to record a held-out or adversarial set unless that entry exists and
matches the instructions file. ``independent`` fails when a request
text repeats across sets or appears verbatim in the instructions file or any
tool file, naming the rows involved. All functions take explicit paths so
tests can use temporary files; the command defaults to the real locations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

from agent.loader import AGENT_ROOT

from .sets import SETS_DIR, load_set

MANIFEST_PATH = AGENT_ROOT / "evals" / "MANIFEST.json"
INSTRUCTIONS_PATH = AGENT_ROOT / "instructions.md"
TOOLS_DIR = AGENT_ROOT / "tools"
SET_NAMES: tuple[str, ...] = ("dev", "held_out", "adversarial")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_entry(path: Path) -> dict:
    """Hash, row count and freeze date for one set file."""
    rows = load_set(path)
    return {"sha256": _sha256(path), "rows": len(rows), "date": date.today().isoformat()}


def write_manifest(sets_dir: Path, manifest_path: Path) -> dict:
    """Compute every set's entry and write the manifest; missing files raise.
    An instructions entry already in the manifest is preserved."""
    previous: dict = {}
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest: dict[str, dict] = {}
    if "instructions" in previous:
        manifest["instructions"] = previous["instructions"]
    for name in SET_NAMES:
        path = sets_dir / f"{name}.json"
        if not path.exists():
            raise FileNotFoundError(f"missing eval set file: {path}")
        manifest[name] = compute_entry(path)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def write_instructions(instructions_path: Path, manifest_path: Path) -> dict:
    """Record the instructions file's SHA256 and date in the manifest,
    leaving the set entries unchanged."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["instructions"] = {"sha256": _sha256(instructions_path),
                                "date": date.today().isoformat()}
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def _check_instructions(manifest: dict, instructions_path: Path) -> None:
    """Raise naming the instructions when the recorded entry is malformed or
    its hash differs from the file's."""
    recorded = manifest["instructions"]
    if not isinstance(recorded, dict):
        raise ValueError("instructions: manifest entry is not a dict")
    actual = _sha256(instructions_path)
    if actual != recorded.get("sha256"):
        raise ValueError(
            f"instructions: sha256 mismatch "
            f"(file {actual!r}, manifest {recorded.get('sha256')!r})"
        )


def check_manifest(sets_dir: Path, manifest_path: Path,
                   instructions_path: Path | None = None) -> None:
    """Recompute every set's hash and row count; raise naming the set on
    mismatch. When the manifest records the instructions file, verify its
    hash too and raise naming the instructions on a mismatch."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name in SET_NAMES:
        path = sets_dir / f"{name}.json"
        if not path.exists():
            raise FileNotFoundError(f"missing eval set file: {path}")
        entry = compute_entry(path)
        expected = manifest.get(name)
        if not isinstance(expected, dict):
            raise ValueError(f"{name}: no manifest entry")
        for key in ("sha256", "rows"):
            if entry[key] != expected.get(key):
                raise ValueError(
                    f"{name}: {key} mismatch "
                    f"(file {entry[key]!r}, manifest {expected.get(key)!r})"
                )
    if "instructions" in manifest:
        _check_instructions(manifest, INSTRUCTIONS_PATH if instructions_path is None
                            else instructions_path)


def require_frozen_instructions(
    set_name: str, manifest_path: Path,
    instructions_path: Path = INSTRUCTIONS_PATH,
) -> None:
    """Fail when a set may only be recorded with the instructions frozen.

    Held-out and adversarial recordings need an ``instructions`` entry whose
    hash matches the instructions file; the dev set never does.
    """
    if set_name not in ("held_out", "adversarial"):
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if "instructions" not in manifest:
        raise ValueError(
            f"recording {set_name!r} requires frozen instructions: "
            f"no 'instructions' entry in {manifest_path}")
    _check_instructions(manifest, instructions_path)


def independent(sets_dir: Path, instructions_path: Path, tools_dir: Path) -> None:
    """Fail when a request text repeats across sets or appears verbatim in the instructions or a tool file."""
    seen: dict[str, tuple[str, str]] = {}  # request -> (set name, row id)
    for name in SET_NAMES:
        path = sets_dir / f"{name}.json"
        if not path.exists():
            raise FileNotFoundError(f"missing eval set file: {path}")
        for row in load_set(path):
            first = seen.get(row.request)
            if first is not None:
                raise ValueError(
                    f"request text of {first[0]} row {first[1]!r} is repeated "
                    f"in {name} row {row.id!r}"
                )
            seen[row.request] = (name, row.id)
    system_texts: list[tuple[str, bytes]] = [
        ("instructions", instructions_path.read_bytes()),
    ]
    for tool_file in sorted(p for p in tools_dir.rglob("*") if p.is_file()):
        system_texts.append((f"tool file {tool_file.relative_to(tools_dir)}",
                             tool_file.read_bytes()))
    for request, (set_name, row_id) in seen.items():
        needle = request.encode("utf-8")
        for where, data in system_texts:
            if needle in data:
                raise ValueError(
                    f"request text of {set_name} row {row_id!r} "
                    f"appears verbatim in {where}"
                )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent.evals.freeze",
        description="Write or check the eval-sets manifest (SHA256, rows, date).",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true",
                       help="compute and write the manifest")
    group.add_argument("--write-instructions", action="store_true",
                       help="record the instructions hash in the manifest")
    group.add_argument("--check", action="store_true",
                       help="recompute and compare against the manifest")
    args = parser.parse_args(argv)
    try:
        if args.write:
            manifest = write_manifest(SETS_DIR, MANIFEST_PATH)
            print(f"manifest written: {MANIFEST_PATH} ({len(manifest)} sets)")
        elif args.write_instructions:
            write_instructions(INSTRUCTIONS_PATH, MANIFEST_PATH)
            print(f"instructions entry written: {MANIFEST_PATH}")
        else:
            check_manifest(SETS_DIR, MANIFEST_PATH)
            print(f"sets verified: {', '.join(SET_NAMES)}")
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
