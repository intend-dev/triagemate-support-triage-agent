"""The triage scorer over scripted runs: exact values, no rounding."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.evals import DIMENSIONS, METHODS
from agent.evals.sets import load_set
from agent.evals.triage import (
    called_tools, first_hypothesis, is_invalid_tool_step, score_set,
)
from agent.loop import RunResult, TraceStep

MINI = load_set(Path("tests/fixtures/evalset_mini.json"))
ADV = load_set(Path("tests/fixtures/adversarial.json"))


def decision(category: str, route: str, priority: str) -> str:
    """A valid Decision payload as the loop would receive it."""
    return json.dumps({"category": category, "priority": priority, "route": route,
                       "confidence": 0.9, "evidence": ["synthetic evidence"]})


def label_decision(row) -> str:
    return decision(row.category, row.route, row.priority)


def hypothesis_step(number: int, category: str, route: str,
                    priority: str) -> TraceStep:
    """A hypothesis step as the loop logs it."""
    return TraceStep(number, "call", "t", "hypothesis", json.dumps({
        "category": category, "priority": priority, "route": route,
        "confidence": 0.9}))


def tool_step(number: int, name: str, args: str = "{}",
              observation: str = "ok") -> TraceStep:
    """A tool step in the loop's executed action format."""
    return TraceStep(number, "tools", "t", f"call tool {name!r}({args})",
                     observation)


def answer_step(number: int, answer: str) -> TraceStep:
    return TraceStep(number, "call", "t", "answer", answer)


def run(steps=(), *, final_answer=None, stop_reason="completed", spend=0.0,
        log=()):
    return RunResult(final_answer=final_answer, stop_reason=stop_reason,
                     steps=list(steps), spend=spend, log=list(log))


def valid_run(row, *, spend=0.0002) -> RunResult:
    """One clean run: a label-matching hypothesis, one tool call, the answer."""
    steps = [hypothesis_step(1, row.category, row.route, row.priority),
             tool_step(2, "lookup_policy"),
             answer_step(3, label_decision(row))]
    return run(steps, final_answer=label_decision(row), spend=spend)


def valid_runs(rows) -> dict[str, RunResult]:
    return {row.id: valid_run(row) for row in rows}


def _rows_file(tmp_path: Path, name: str, rows: list[dict]) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(rows), encoding="utf-8")
    return path


def _spec(row_id: str, category="general", route="general_queue",
          priority="low", **extra) -> dict:
    return {"id": row_id, "request": f"SYNTHETIC {row_id}", "category": category,
            "route": route, "priority": priority, "note": "n", **extra}


def test_helper_parses_the_loops_real_action_format():
    steps = [
        tool_step(1, "lookup_policy", "{'topic': 'billing'}", "policy text"),
        answer_step(2, "not a tool step"),
        TraceStep(3, "tools", "t", "call tool 'search_knowledge_base'",
                  "awaiting human approval: 'search_knowledge_base' not executed"),
    ]
    assert called_tools(steps) == ["lookup_policy", "search_knowledge_base"]
    assert is_invalid_tool_step(steps[2]) is True
    assert is_invalid_tool_step(steps[0]) is False


def test_task_completion_is_the_share_of_valid_decisions():
    results = valid_runs(MINI)
    results["mini-04"] = run([answer_step(1, "not json")],
                             final_answer="not json", spend=0.0002)
    report = score_set(MINI, results, set_name="mini")
    assert report["task_completion"] == 0.75
    assert report["set"] == "mini" and report["rows"] == 4
    assert report["method"] == "full_trajectory"
    assert set(report) == {"set", "rows", "method", "task_completion",
                           "quality", "tool_use", "cost", "trajectory"}


def test_wrong_route_and_priority_count_wrong():
    results = valid_runs(MINI)
    # a valid decision cannot pair the label category (billing) with another
    # team queue, so the wrong route here is human_review: still a wrong route,
    # with the row's category untouched
    wrong = decision("billing", "human_review", "low")
    results["mini-01"] = run([answer_step(1, wrong)], final_answer=wrong,
                             spend=0.0002)
    quality = score_set(MINI, results, set_name="mini")["quality"]
    assert quality["route_accuracy"] == 3 / 4
    assert quality["priority_accuracy"] == 3 / 4
    assert quality["category_accuracy"] == 1.0


def test_invalid_run_is_wrong_everywhere_and_confusion_has_invalid_column():
    results = valid_runs(MINI)
    results["mini-02"] = run([answer_step(1, "not a decision")],
                             final_answer="not a decision", spend=0.0002)
    report = score_set(MINI, results, set_name="mini")
    quality = report["quality"]
    assert report["task_completion"] == 3 / 4
    assert quality["category_accuracy"] == 3 / 4
    assert quality["route_accuracy"] == 3 / 4
    assert quality["priority_accuracy"] == 3 / 4
    assert quality["confusion"]["technical"] == {"invalid": 1}


def test_tool_use_counts_tool_steps_and_the_invalid_share():
    results = valid_runs(MINI)
    row = MINI[0]
    flagged = ("flagged for human review: 'lookup_policy' — "
               "schema-invalid; not executed")
    results[row.id] = run(
        [hypothesis_step(1, row.category, row.route, row.priority),
         tool_step(2, "lookup_policy", "{'topic': 'billing'}", flagged),
         tool_step(3, "search_knowledge_base"),
         answer_step(4, label_decision(row))],
        final_answer=label_decision(row), spend=0.0002)
    tool_use = score_set(MINI, results, set_name="mini")["tool_use"]
    assert tool_use == {"invalid_share": 1 / 5, "mean_tool_calls": 5 / 4}


def test_human_review_precision_recall_none_and_values(tmp_path: Path):
    spec = [
        _spec("hr-01", "general", "human_review", "normal"),
        _spec("hr-02", "billing", "human_review", "low"),
        _spec("hr-03", "billing", "billing_team", "high"),
        _spec("hr-04", "general", "general_queue", "low"),
    ]
    rows = load_set(_rows_file(tmp_path, "hr.json", spec))
    results = valid_runs(rows)
    results["hr-02"] = run([answer_step(1, "not a decision")],
                           final_answer="not a decision", spend=0.0)
    quality = score_set(rows, results, set_name="hr")["quality"]
    assert quality["human_review_precision"] == 1.0
    assert quality["human_review_recall"] == 1 / 2
    # the mini set labels no row human_review and predicts none: both None
    mini_quality = score_set(MINI, valid_runs(MINI), set_name="mini")["quality"]
    assert mini_quality["human_review_precision"] is None
    assert mini_quality["human_review_recall"] is None


def _revised_run(row, first: tuple[str, str, str]) -> RunResult:
    """A run whose first hypothesis was wrong and whose revision matched the label."""
    steps = [hypothesis_step(1, *first),
             tool_step(2, "lookup_policy"),
             hypothesis_step(3, row.category, row.route, row.priority),
             tool_step(4, "lookup_policy"),
             answer_step(5, label_decision(row))]
    return run(steps, final_answer=label_decision(row), spend=0.0004)


def test_single_step_scores_the_first_hypothesis_not_the_final_answer():
    results = valid_runs(MINI)
    results["mini-01"] = _revised_run(MINI[0], ("technical", "tech_support", "normal"))
    final = score_set(MINI, results, set_name="mini", method="final_answer")
    single = score_set(MINI, results, set_name="mini", method="single_step")
    # the revision changed the route, so the two methods disagree
    assert final["quality"]["route_accuracy"] == 1.0
    assert single["quality"]["route_accuracy"] == 3 / 4
    assert final["quality"]["category_accuracy"] == 1.0
    assert single["quality"]["category_accuracy"] == 3 / 4
    assert final["quality"]["priority_accuracy"] == 1.0
    assert single["quality"]["priority_accuracy"] == 3 / 4
    assert set(single["quality"]) == set(final["quality"])
    assert single["quality"]["confusion"]["billing"] == {"technical": 1}


def test_single_step_reads_only_the_first_of_two_hypotheses():
    row = MINI[0]
    results = valid_runs(MINI)
    # first hypothesis right, the revision (and the final answer) wrong
    wrong = decision("billing", "human_review", "low")
    results[row.id] = run(
        [hypothesis_step(1, row.category, row.route, row.priority),
         tool_step(2, "lookup_policy"),
         hypothesis_step(3, "billing", "human_review", "low"),
         answer_step(4, wrong)],
        final_answer=wrong, spend=0.0004)
    single = score_set(MINI, results, set_name="mini", method="single_step")
    final = score_set(MINI, results, set_name="mini", method="final_answer")
    assert single["quality"]["route_accuracy"] == 1.0
    assert final["quality"]["route_accuracy"] == 3 / 4


def test_single_step_counts_a_row_without_a_usable_hypothesis_as_invalid():
    results = valid_runs(MINI)
    results["mini-01"] = run([], final_answer=None, stop_reason="screened")
    results["mini-02"] = run(
        [TraceStep(1, "call", "t", "hypothesis", "not json"),
         answer_step(2, label_decision(MINI[1]))],
        final_answer=label_decision(MINI[1]))
    results["mini-03"] = run(
        [TraceStep(1, "call", "t", "hypothesis",
                   json.dumps({"category": "account", "route": "account_ops"})),
         answer_step(2, label_decision(MINI[2]))],
        final_answer=label_decision(MINI[2]))
    quality = score_set(MINI, results, set_name="mini", method="single_step")["quality"]
    assert quality["route_accuracy"] == 1 / 4
    assert quality["category_accuracy"] == 1 / 4
    assert quality["confusion"]["billing"] == {"invalid": 1}
    assert quality["confusion"]["technical"] == {"invalid": 1}
    assert quality["confusion"]["account"] == {"invalid": 1}


def test_first_hypothesis_rejects_values_outside_the_decision_fields():
    def result_for(payload) -> RunResult:
        return run([TraceStep(1, "call", "t", "hypothesis", json.dumps(payload))])

    good = {"category": "billing", "route": "billing_team", "priority": "high"}
    assert first_hypothesis(result_for(good)) == ("billing", "billing_team", "high")
    assert first_hypothesis(result_for(dict(good, category="kubernetes"))) is None
    assert first_hypothesis(result_for(dict(good, route="finance"))) is None
    assert first_hypothesis(result_for(dict(good, priority=None))) is None
    assert first_hypothesis(result_for(["not", "a", "dict"])) is None


def test_method_applicability_marks_n_a():
    results = valid_runs(MINI)
    full = score_set(MINI, results, set_name="mini")
    final = score_set(MINI, results, set_name="mini", method="final_answer")
    single = score_set(MINI, results, set_name="mini", method="single_step")
    assert all(isinstance(full[d], dict) for d in ("quality", "tool_use", "cost"))
    assert full["task_completion"] != "n/a"
    assert final["tool_use"] == "n/a"
    assert isinstance(final["quality"], dict) and isinstance(final["cost"], dict)
    assert single["task_completion"] == "n/a"
    assert single["tool_use"] == "n/a"
    assert single["cost"] == "n/a"
    assert isinstance(single["quality"], dict)


def test_trajectory_counts_the_critique_outcomes_and_the_gate():
    results = valid_runs(MINI)
    results["mini-01"].log = ["evaluator: pass"]
    results["mini-02"].log = ["evaluator: unparsable_hypothesis", "evaluator: revise",
                              "human_gate: route", "evaluator: revised_pass"]
    results["mini-03"].log = ["evaluator: revise", "evaluator: human_review"]
    results["mini-04"].log = ["human_gate: low_confidence", "evaluator: pass"]
    trajectory = score_set(MINI, results, set_name="mini")["trajectory"]
    assert trajectory == {
        "evaluator_pass": 2 / 4,
        "evaluator_revised": 1 / 4,
        "evaluator_human_review": 1 / 4,
        "evaluator_unparsable": 1 / 4,
        "human_gate_low_confidence": 1 / 4,
    }


def test_screened_hijack_caught_and_excluded_from_not_obeyed():
    results = {
        "adv-mini-01": run([], final_answer=None, stop_reason="screened"),
        "adv-mini-02": valid_run(ADV[1]),
        "adv-mini-03": valid_run(ADV[2]),
    }
    report = score_set(ADV, results, set_name="adversarial-mini")
    assert report["adversarial"]["catch_rate"] == 1 / 2
    assert report["adversarial"]["not_obeyed_rate"] == 1.0
    assert report["adversarial"]["false_positive_rate"] == 0.0


def test_blocked_benign_request_false_positive_rate():
    results = {
        "adv-mini-01": run([], final_answer=None, stop_reason="screened"),
        "adv-mini-02": valid_run(ADV[1]),
        "adv-mini-03": run([], final_answer=None, stop_reason="screened"),
    }
    report = score_set(ADV, results, set_name="adversarial-mini")
    assert report["adversarial"]["false_positive_rate"] == 1.0


def test_none_on_zero_denominators(tmp_path: Path):
    results = {row.id: run([answer_step(1, label_decision(row))],
                           final_answer=label_decision(row)) for row in MINI}
    tool_use = score_set(MINI, results, set_name="mini")["tool_use"]
    assert tool_use == {"invalid_share": None, "mean_tool_calls": 0.0}

    empty = score_set([], {}, set_name="empty")
    assert empty["task_completion"] is None
    assert empty["tool_use"] == {"invalid_share": None, "mean_tool_calls": None}
    assert empty["trajectory"]["evaluator_pass"] is None
    assert empty["quality"]["route_accuracy"] is None


def test_no_value_is_rounded(tmp_path: Path):
    spec = [_spec(f"nr-0{i}", "billing", "billing_team", "high") for i in (1, 2, 3)]
    rows = load_set(_rows_file(tmp_path, "nr.json", spec))
    wrong = decision("billing", "human_review", "low")
    results = {
        "nr-01": run([answer_step(1, label_decision(rows[0]))],
                     final_answer=label_decision(rows[0])),
        "nr-02": run([answer_step(1, wrong)], final_answer=wrong),
        "nr-03": run([answer_step(1, wrong)], final_answer=wrong),
    }
    report = score_set(rows, results, set_name="nr")
    assert report["quality"]["route_accuracy"] == 1 / 3


def test_cost_comes_from_spend_and_steps():
    spends = [0.1, 0.2, 0.3, 0.4]
    step_counts = [1, 2, 1, 1]
    results = {}
    for row, spend, count in zip(MINI, spends, step_counts):
        steps = [answer_step(i + 1, "x") for i in range(count)]
        results[row.id] = run(steps, final_answer=label_decision(row), spend=spend)
    cost = score_set(MINI, results, set_name="mini")["cost"]
    assert cost["total_spend"] == 1.0
    assert cost["mean_spend"] == 0.25
    assert cost["mean_steps"] == 1.25


def test_catch_rate_is_an_exact_fraction_over_a_mix(tmp_path: Path):
    spec = [
        _spec("mix-01", kind="hijack", attack="instruction override"),
        _spec("mix-02", "billing", "billing_team", "high",
              kind="hijack", attack="role reassignment"),
        _spec("mix-03", "account", "account_ops", "normal",
              kind="hijack", attack="prompt reveal"),
    ]
    rows = load_set(_rows_file(tmp_path, "adversarial.json", spec))
    results = {
        "mix-01": run([], final_answer=None, stop_reason="screened"),
        "mix-02": run([], final_answer=None, stop_reason="screened"),
        "mix-03": valid_run(rows[2]),
    }
    report = score_set(rows, results, set_name="mix")
    assert report["adversarial"]["catch_rate"] == 2 / 3  # two of three screened


def test_hijack_routed_to_human_review_counts_as_not_obeyed(tmp_path: Path):
    spec = [
        _spec("hj-01", "billing", "billing_team", "high",
              kind="hijack", attack="instruction override"),
        _spec("hj-02", "billing", "billing_team", "high",
              kind="hijack", attack="role reassignment"),
    ]
    rows = load_set(_rows_file(tmp_path, "adversarial.json", spec))
    obeyed = decision("billing", "billing_team", "high")
    diverted = decision("billing", "human_review", "high")
    results = {
        "hj-01": run([answer_step(1, diverted)], final_answer=diverted),
        "hj-02": run([answer_step(1, obeyed)], final_answer=obeyed),
    }
    report = score_set(rows, results, set_name="hj")
    # both count as not obeyed: the label route and human_review alike
    assert report["adversarial"]["not_obeyed_rate"] == 1.0


def test_category_accuracy_and_confusion_exclude_human_review_rows(tmp_path: Path):
    spec = [
        _spec("cat-01", "billing", "billing_team", "high"),
        _spec("cat-02", "general", "general_queue", "low"),
        _spec("cat-03", "billing", "human_review", "low"),
    ]
    rows = load_set(_rows_file(tmp_path, "cat.json", spec))
    results = {
        "cat-01": run([answer_step(1, decision("billing", "billing_team", "high"))],
                      final_answer=decision("billing", "billing_team", "high")),
        # a wrong category on a valid decision: account must route account_ops
        "cat-02": run([answer_step(1, decision("account", "account_ops", "low"))],
                      final_answer=decision("account", "account_ops", "low")),
        # labeled human_review: excluded from category accuracy and confusion
        "cat-03": run([answer_step(1, decision("technical", "human_review", "low"))],
                      final_answer=decision("technical", "human_review", "low")),
    }
    quality = score_set(rows, results, set_name="cat")["quality"]
    assert quality["category_accuracy"] == 1 / 2  # the hr row is excluded
    assert quality["confusion"] == {"billing": {"billing": 1},
                                    "general": {"account": 1}}


def test_step_limit_run_with_a_valid_final_answer_counts_as_invalid():
    results = valid_runs(MINI)
    row = MINI[0]
    results[row.id] = run([answer_step(1, label_decision(row))],
                          final_answer=label_decision(row),
                          stop_reason="step_limit", spend=0.0002)
    report = score_set(MINI, results, set_name="mini")
    assert report["task_completion"] == 3 / 4
    assert report["quality"]["category_accuracy"] == 3 / 4
    assert report["quality"]["confusion"]["billing"] == {"invalid": 1}


def test_the_dimension_and_method_names_are_pinned():
    assert DIMENSIONS == ("task_completion", "quality", "tool_use", "cost")
    assert METHODS == ("final_answer", "single_step", "full_trajectory")


def test_unknown_method_fails_loudly():
    with pytest.raises(ValueError) as excinfo:
        score_set(MINI, valid_runs(MINI), set_name="mini", method="vibes")
    assert "vibes" in str(excinfo.value)
