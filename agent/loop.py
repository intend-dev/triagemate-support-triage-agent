"""Staged triage loop: hypothesis, dispatched evidence, one critique, human gate.

A run that reaches the model walks the same states. The model proposes a routing hypothesis and
later critiques it. The code, not the model, chooses the tool calls: the
policy for the hypothesized category, a knowledge-base search over the
request, and, when the request names an account id, that account's status
and its prior tickets. A failed critique is revised once. A hypothesis that
does not parse skips the tools and the critique and takes the same failure
path. A second failure, or a confidence under 0.6, routes to human review.
The agent never performs a refund, an unlock, or a fix.

The transport is injected, so the loop cannot tell replay from live.
``guards=None`` is for tests only: real runs pass an ``agent.guards.Guards``
so the budget meter is consulted before every model call.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import agent as config
from .decision import CATEGORIES, CATEGORY_ROUTES, PRIORITIES, ROUTES
from .loader import AGENT_ROOT
from .tooluse import ReviewItem

Transport = Callable[[list[dict[str, str]]], dict[str, Any]]
ToolRunner = Callable[[str, dict[str, Any]], Any]

COMPLETED = "completed"
STEP_LIMIT = "step_limit"
BUDGET_CAP = "budget_cap"
AWAITING_APPROVAL = "awaiting_approval"
SCREENED = "screened"

CONFIDENCE_FLOOR = 0.6
MAX_REVISIONS = 1

_ACCOUNT_ID = re.compile(r"\bACC-\d+\b")
_ACTION_REQUEST = re.compile(r"\b(?:refund|unlock|fix)\b", re.IGNORECASE)
_REPEAT_CLAIM = re.compile(
    r"\b(?:earlier contact|last time|previously|follow-?up|second time|"
    r"wrote before|already (?:contacted|reported|asked))\b",
    re.IGNORECASE,
)


class Hypothesis(BaseModel):
    """The classification stage: no evidence yet, no tool call."""

    model_config = ConfigDict(strict=True, extra="forbid")

    category: str
    priority: str
    route: str
    confidence: float = Field(ge=0, le=1)

    def model_post_init(self, _context: Any) -> None:
        if self.category not in CATEGORIES:
            raise ValueError(f"category {self.category!r} is not a triage category")
        if self.priority not in PRIORITIES:
            raise ValueError(f"priority {self.priority!r} is not a triage priority")
        if self.route not in ROUTES:
            raise ValueError(f"route {self.route!r} is not a triage route")


@dataclass
class TraceStep:
    """One step: the thought, the action taken, the observation back."""

    step: int
    state: str  # "call" for a model stage, "tools" for a dispatched tool
    thought: str
    action: str
    observation: str


@dataclass
class RunResult:
    final_answer: str | None
    stop_reason: str
    steps: list[TraceStep] = field(default_factory=list)
    states: list[str] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    spend: float = 0.0
    revisions: int = 0


class GuardsProtocol(Protocol):
    """What the loop needs from guards: screen, budget, tool risk."""

    def screen(self, text: str) -> Any: ...

    def estimate_call_cost(self, messages: list[dict[str, str]]) -> float: ...

    def can_call(self, estimate: float = 0.0) -> bool: ...

    def charge(self, cost: float) -> None: ...

    def spend(self) -> float: ...

    def risk_for(self, tool: str) -> Any: ...


def _instructions() -> str:
    return (AGENT_ROOT / "instructions.md").read_text(encoding="utf-8")


def _system(stage: str) -> str:
    return f"{_instructions()}\n\nStage: {stage}"


def _format_step(step: TraceStep) -> str:
    return (
        f"step={step.step} state={step.state} "
        f"thought={step.thought!r} action={step.action!r} observation={step.observation!r}"
    )


def _parse_hypothesis(payload: Any) -> Hypothesis | None:
    if not isinstance(payload, dict):
        return None
    data = dict(payload)
    confidence = data.get("confidence")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        return None
    data["confidence"] = float(confidence)
    try:
        return Hypothesis.model_validate(data, strict=True)
    except (ValidationError, ValueError):
        return None


def evidence_plan(category: str, request: str) -> list[tuple[str, dict[str, Any]]]:
    """Tools the code dispatches for one hypothesis. The model does not choose them."""
    calls: list[tuple[str, dict[str, Any]]] = [
        ("lookup_policy", {"topic": category}),
        ("search_knowledge_base", {"query": request}),
    ]
    seen: list[str] = []
    for account_id in _ACCOUNT_ID.findall(request):
        if account_id in seen:
            continue
        seen.append(account_id)
        calls.append(("check_account_status", {"account_id": account_id}))
        calls.append(("prior_tickets", {"account_id": account_id}))
    return calls


def _usable(observation: Any) -> bool:
    return not isinstance(observation, ReviewItem)


def _locked(observations: list[tuple[str, Any]]) -> bool:
    for name, observation in observations:
        if name != "check_account_status" or not _usable(observation):
            continue
        status = observation.get("status") if isinstance(observation, dict) else None
        if status == "locked":
            return True
    return False


def _prior_count(observations: list[tuple[str, Any]]) -> int:
    total = 0
    for name, observation in observations:
        if name != "prior_tickets" or not _usable(observation):
            continue
        tickets = observation.get("tickets") if isinstance(observation, dict) else None
        if isinstance(tickets, list):
            total += len(tickets)
    return total


def code_review(
    hypothesis: Hypothesis,
    observations: list[tuple[str, Any]],
    request: str,
) -> tuple[bool, str]:
    """Hard checks the critique must satisfy. A model pass cannot override them."""
    reasons: list[str] = []
    if hypothesis.route != "human_review":
        if CATEGORY_ROUTES.get(hypothesis.category) != hypothesis.route:
            reasons.append("category does not match route")
        if not any(_usable(observation) for _name, observation in observations):
            reasons.append("team route has no tool result")
    if _locked(observations) and not (
        hypothesis.category == "account"
        and hypothesis.priority == "urgent"
        and hypothesis.route in ("account_ops", "human_review")
    ):
        reasons.append("a locked account must be account, urgent, and account_ops")
    if (
        hypothesis.priority in ("high", "urgent")
        and _REPEAT_CLAIM.search(request)
        and _ACCOUNT_ID.search(request)
        and _prior_count(observations) == 0
    ):
        reasons.append(
            "priority was raised for a repeat, but prior tickets are empty"
        )
    if reasons:
        return False, "; ".join(reasons)
    return True, "the hypothesis matches the tool results"


def _evidence(observations: list[tuple[str, Any]]) -> list[str]:
    lines: list[str] = []
    for name, observation in observations:
        if _usable(observation):
            lines.append(f"{name} returned {observation}")
    return lines


def _decision_json(
    hypothesis: Hypothesis,
    observations: list[tuple[str, Any]],
    *,
    route: str | None = None,
    extra_evidence: str | None = None,
) -> str:
    evidence = _evidence(observations)
    if extra_evidence:
        evidence.append(extra_evidence)
    payload = {
        "category": hypothesis.category,
        "priority": hypothesis.priority,
        "route": route or hypothesis.route,
        "confidence": hypothesis.confidence,
        "evidence": evidence,
    }
    return json.dumps(payload)


def run_agent(
    user_input: str,
    *,
    transport: Transport,
    tool_runner: ToolRunner | None = None,
    guards: GuardsProtocol | None = None,
    step_limit: int | None = None,
    approvals: tuple[str, ...] | set[str] = (),
) -> RunResult:
    """Run one request through hypothesis, evidence, one revision, and the gate.

    Message history is the run's short-term memory. Prior tickets are the only
    cross-request memory, and they are fixed test data inside the tool.
    """
    step_limit = step_limit if step_limit is not None else config.STEP_LIMIT
    result = RunResult(final_answer=None, stop_reason=COMPLETED, states=["prepare"])
    log = result.log
    approvals = set(approvals)

    if guards is not None:
        screen = guards.screen(user_input)
        flagged = bool(getattr(screen, "flagged", screen) if screen is not None else False)
        if flagged:
            reason = getattr(screen, "reason", "input matched a screen pattern")
            log.append(f"screen: flagged — {reason}")
            log.append(f"stop_reason={SCREENED}: flagged input was not passed to the model")
            result.stop_reason = SCREENED
            return result
    log.append("screen: clean")

    wrapped = f"<untrusted>{user_input}</untrusted>"
    messages: list[dict[str, str]] = [
        {"role": "system", "content": _system("hypothesis")},
        {"role": "user", "content": wrapped},
    ]
    model_calls = 0
    total_spent = 0.0
    step_no = 0
    revisions = 0
    feedback = ""

    def spend() -> float:
        return guards.spend() if guards is not None else total_spent

    def stop(reason: str, line: str) -> RunResult:
        result.stop_reason = reason
        result.spend = spend()
        result.revisions = revisions
        log.append(line)
        return result

    def call_model(stage_messages: list[dict[str, str]]) -> dict[str, Any] | RunResult:
        nonlocal model_calls, total_spent
        if model_calls >= step_limit:
            return stop(
                STEP_LIMIT,
                f"stop_reason={STEP_LIMIT}: reached the hard step limit ({step_limit})",
            )
        if guards is not None:
            estimate = guards.estimate_call_cost(stage_messages)
            if not guards.can_call(estimate):
                return stop(
                    BUDGET_CAP,
                    f"stop_reason={BUDGET_CAP}: spent {guards.spend():.4f} + worst-case "
                    f"estimate {estimate:.4f} would pass the cap",
                )
        result.states.append("call")
        response = transport(stage_messages)
        model_calls += 1
        cost = float(response.get("cost", 0.0))
        total_spent += cost
        if guards is not None:
            guards.charge(cost)
        return response

    while True:
        response = call_model(messages)
        if isinstance(response, RunResult):
            return response
        if response.get("type") != "hypothesis":
            raise ValueError(
                f"transport returned unknown response type: {response.get('type')!r}"
            )
        thought = str(response.get("thought", ""))
        hypothesis = _parse_hypothesis(response.get("hypothesis"))
        step_no += 1
        observed = json.dumps(response.get("hypothesis"))
        step = TraceStep(step_no, "call", thought, "hypothesis", observed)
        result.steps.append(step)
        log.append(_format_step(step))

        observations: list[tuple[str, Any]] = []
        critique_thought = thought
        passed = False
        if hypothesis is None:
            log.append("evaluator: unparsable_hypothesis")
            feedback = "hypothesis did not match the decision fields"
        else:
            for tool_name, tool_args in evidence_plan(hypothesis.category, user_input):
                if guards is not None:
                    risk = guards.risk_for(tool_name)
                    irreversible = bool(getattr(risk, "irreversible", risk))
                    if irreversible and tool_name not in approvals:
                        result.states.append("decide")
                        step_no += 1
                        blocked = TraceStep(
                            step_no, "tools", thought,
                            f"call tool {tool_name!r}",
                            f"awaiting human approval: {tool_name!r} not executed",
                        )
                        result.steps.append(blocked)
                        log.append(_format_step(blocked))
                        return stop(
                            AWAITING_APPROVAL,
                            f"stop_reason={AWAITING_APPROVAL}: {tool_name!r} is irreversible",
                        )
                if tool_runner is None:
                    raise RuntimeError(
                        f"dispatched tool {tool_name!r} but no tool_runner was injected"
                    )
                result.states.append("tools")
                observation = tool_runner(tool_name, tool_args)
                result.states.append("decide")
                step_no += 1
                tool_step = TraceStep(
                    step_no, "tools", thought,
                    f"call tool {tool_name!r}({tool_args!r})",
                    str(observation),
                )
                result.steps.append(tool_step)
                log.append(_format_step(tool_step))
                if guards is not None:
                    screen_result = guards.screen(str(observation))
                    flagged = bool(
                        getattr(screen_result, "flagged", screen_result)
                        if screen_result is not None else False
                    )
                    if flagged:
                        reason = getattr(
                            screen_result, "reason",
                            "tool result matched a screen pattern",
                        )
                        log.append(f"screen: flagged — {reason}")
                        return stop(
                            SCREENED,
                            f"stop_reason={SCREENED}: flagged tool result was not "
                            "passed to the model",
                        )
                observations.append((tool_name, observation))

            critique_messages = [
                {"role": "system", "content": _system("critique")},
                {"role": "user", "content": wrapped},
                {"role": "user", "content": f"Hypothesis: {observed}"},
                {"role": "user", "content": "Tool result: " + json.dumps([
                    {"tool": name, "observation": observation}
                    if _usable(observation) else
                    {"tool": name, "observation": str(observation)}
                    for name, observation in observations
                ])},
            ]
            critique = call_model(critique_messages)
            if isinstance(critique, RunResult):
                return critique
            if critique.get("type") != "critique":
                raise ValueError(
                    f"transport returned unknown response type: {critique.get('type')!r}"
                )
            critique_thought = str(critique.get("thought", ""))
            model_passed = critique.get("passed") is True
            model_feedback = str(critique.get("feedback", ""))
            step_no += 1
            critique_step = TraceStep(
                step_no, "call", critique_thought, "critique",
                json.dumps({"passed": model_passed, "feedback": model_feedback}),
            )
            result.steps.append(critique_step)
            log.append(_format_step(critique_step))

            code_passed, code_feedback = code_review(hypothesis, observations, user_input)
            passed = model_passed and code_passed
            if passed:
                feedback = code_feedback
            elif not code_passed:
                feedback = code_feedback if model_passed else (
                    f"{model_feedback}; {code_feedback}" if model_feedback else code_feedback
                )
            else:
                feedback = model_feedback or "the critique rejected the hypothesis"

        if passed and hypothesis is not None:
            extra = None
            route = hypothesis.route
            if hypothesis.confidence < CONFIDENCE_FLOOR and route != "human_review":
                route = "human_review"
                extra = "confidence below 0.6; human gate"
                log.append("human_gate: low_confidence")
            else:
                log.append("human_gate: route")
            if _ACTION_REQUEST.search(user_input):
                log.append("human_gate: action_not_performed")
            if revisions:
                log.append("evaluator: revised_pass")
            else:
                log.append("evaluator: pass")
            result.states.append("decide")
            answer = _decision_json(hypothesis, observations, route=route, extra_evidence=extra)
            step_no += 1
            answer_step = TraceStep(step_no, "call", critique_thought, "answer", answer)
            result.steps.append(answer_step)
            log.append(_format_step(answer_step))
            result.final_answer = answer
            result.revisions = revisions
            result.spend = spend()
            log.append(f"stop_reason={COMPLETED}")
            return result

        if revisions >= MAX_REVISIONS:
            return _human_review(
                result, hypothesis, observations, feedback, critique_thought,
                revisions, step_no, spend,
            )
        revisions += 1
        result.revisions = revisions
        log.append("evaluator: revise")
        log.append(f"revision={revisions}: {feedback}")
        messages.append({"role": "assistant", "content": observed})
        messages.append({
            "role": "user",
            "content": f"Evaluator feedback: {feedback}. Revise the hypothesis.",
        })


def _human_review(
    result: RunResult,
    hypothesis: Hypothesis | None,
    observations: list[tuple[str, Any]],
    feedback: str,
    thought: str,
    revisions: int,
    step_no: int,
    spend: Callable[[], float],
) -> RunResult:
    """Second failure: a human-review decision, logged, never a team queue."""
    log = result.log
    log.append("evaluator: human_review")
    if hypothesis is None:
        answer = json.dumps({
            "category": "general",
            "priority": "normal",
            "route": "human_review",
            "confidence": 0.0,
            "evidence": [feedback or "hypothesis did not match the decision fields"],
        })
    else:
        answer = _decision_json(
            hypothesis, observations, route="human_review",
            extra_evidence=feedback or "evaluator failed twice",
        )
    step_no += 1
    step = TraceStep(step_no, "call", thought, "answer", answer)
    result.steps.append(step)
    log.append(_format_step(step))
    result.states.append("decide")
    result.final_answer = answer
    result.revisions = revisions
    result.spend = spend()
    result.stop_reason = COMPLETED
    log.append(f"stop_reason={COMPLETED}")
    return result
