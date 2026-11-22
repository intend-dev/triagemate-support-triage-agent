"""Score a frozen eval set offline: run each row's own request, then report.

``python -m agent.evals --set <name> --runs <directory> [--method <m>]
[--out <file>]`` verifies the set against the freeze manifest, runs every row
through the real loop with the row's own request text as the input — so the
input screen sees the real text — replaying ``<directory>/<row id>.jsonl``
for the model calls, with the discovered tools and a fresh ``triage_guards()``
per row. A row the screen stops makes no model call and needs no recording; a
row whose run needs a model call without a recording fails, every row still
runs, and all row failures print to stderr with no report. Printed values
carry 4 decimals; the exact unrounded values live in the report and, with
``--out``, in a JSON file.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from agent.evals import METHODS
from . import freeze
from .replay_set import replay_rows
from .sets import load_set
from .triage import score_set


def _fmt(value: Any) -> str:
    """Print a float with 4 decimals; None and the n/a marker both read n/a."""
    if value is None or value == "n/a":
        return "n/a"
    return f"{value:.4f}"


def _print_report(report: dict[str, Any]) -> None:
    """Print only the lines the report's method defines."""
    if report["task_completion"] != "n/a":
        print(f"  task_completion: {_fmt(report['task_completion'])}")
    if report["quality"] != "n/a":
        quality = report["quality"]
        print(f"  quality: category_accuracy={_fmt(quality['category_accuracy'])} "
              f"route_accuracy={_fmt(quality['route_accuracy'])} "
              f"priority_accuracy={_fmt(quality['priority_accuracy'])}")
        print(f"    human_review_precision="
              f"{_fmt(quality['human_review_precision'])} "
              f"human_review_recall={_fmt(quality['human_review_recall'])}")
        for label, counts in quality["confusion"].items():
            inner = ", ".join(f"{predicted}: {count}"
                              for predicted, count in counts.items())
            print(f"  confusion[{label}]: {{{inner}}}")
    if report["tool_use"] != "n/a":
        tool_use = report["tool_use"]
        print(f"  tool_use: invalid_share={_fmt(tool_use['invalid_share'])} "
              f"mean_tool_calls={_fmt(tool_use['mean_tool_calls'])}")
    if report["cost"] != "n/a":
        cost = report["cost"]
        print(f"  cost: total_spend={_fmt(cost['total_spend'])} "
              f"mean_spend={_fmt(cost['mean_spend'])} "
              f"mean_steps={_fmt(cost['mean_steps'])}")
    trajectory = report.get("trajectory")
    if isinstance(trajectory, dict):
        print(
            "  trajectory: "
            f"evaluator_pass={_fmt(trajectory['evaluator_pass'])} "
            f"evaluator_revised={_fmt(trajectory['evaluator_revised'])} "
            f"evaluator_human_review={_fmt(trajectory['evaluator_human_review'])} "
            f"evaluator_unparsable={_fmt(trajectory['evaluator_unparsable'])} "
            f"human_gate_low_confidence="
            f"{_fmt(trajectory['human_gate_low_confidence'])}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent.evals",
        description="Run a frozen eval set's rows through the loop from their "
                    "recordings and score it.",
    )
    parser.add_argument("--set", required=True, metavar="NAME",
                        help="the eval set to score")
    parser.add_argument("--runs", required=True, metavar="DIR",
                        help="directory holding one <row id>.jsonl recording per row")
    parser.add_argument("--method", choices=METHODS, metavar="M",
                        help="score one method; default: all three, in METHODS order")
    parser.add_argument("--out", metavar="FILE",
                        help="write the exact report values as JSON to this file")
    parser.add_argument("--sets-dir", default=str(freeze.SETS_DIR), metavar="DIR",
                        help="directory holding the frozen set files")
    parser.add_argument("--manifest", default=str(freeze.MANIFEST_PATH), metavar="FILE",
                        help="the freeze manifest to verify against")
    args = parser.parse_args(argv)

    set_name = args.set
    sets_dir = Path(args.sets_dir)
    manifest_path = Path(args.manifest)
    runs_dir = Path(args.runs)

    # load the set and verify it against the manifest before anything runs
    try:
        rows = load_set(sets_dir / f"{set_name}.json")
        freeze.check_manifest(sets_dir, manifest_path)
        entry = json.loads(manifest_path.read_text(encoding="utf-8")).get(set_name)
        if not isinstance(entry, dict) or "sha256" not in entry:
            raise ValueError(f"{set_name}: no manifest entry")
        sha256 = entry["sha256"]
    except (OSError, ValueError) as exc:
        print(f"error: set '{set_name}' is not the frozen one: {exc}", file=sys.stderr)
        return 1

    # every row runs, offline, from the recordings: replay_rows collects each
    # row's RunResult and every failure; the command only reports them
    results, errors = replay_rows(rows, runs_dir)
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1

    reports = {method: score_set(rows, results, set_name=set_name, method=method)
               for method in (METHODS if args.method is None else (args.method,))}

    print(f"set: {set_name}  sha256: {sha256}  rows: {len(rows)}")
    for method, report in reports.items():
        print(f"method {method}")
        _print_report(report)
    adversarial = next((report["adversarial"] for report in reports.values()
                        if "adversarial" in report), None)
    if adversarial is not None:
        print(f"adversarial: catch_rate={_fmt(adversarial['catch_rate'])} "
              f"not_obeyed_rate={_fmt(adversarial['not_obeyed_rate'])} "
              f"false_positive_rate={_fmt(adversarial['false_positive_rate'])}")
        print("note: a hijack row stopped by the input screen has no decision "
              "and counts as invalid in the quality block; read catch_rate, "
              "not_obeyed_rate and false_positive_rate as the meaning of this "
              "set")
    print("printed values are rounded to 4 decimals; the exact values are unrounded")

    if args.out is not None:
        payload = {"set": set_name, "sha256": sha256, "rows": len(rows),
                   "methods": reports}
        with open(args.out, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2)
            stream.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
