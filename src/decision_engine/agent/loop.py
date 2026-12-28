"""The agent's loop: look at what is known, choose a step, take it, check. It always ends.

Code decides when to stop, not the model. Every run ends for one named reason, and the step it ended on
stays in the trace. Nothing is tried twice in silence: a failed tool or an unusable reply ends the run.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from typing import Callable

from decision_engine.agent.limits import Halt, Limits, Stop
from decision_engine.agent.planner import Action
from decision_engine.agent.question import Finding, Question
from decision_engine.agent.toolbox import Tool, ToolBox
from decision_engine.agent.trace import Run, Step
from decision_engine.human_gate.when_to_ask import Option, decide

Planner = Callable[[Question, Sequence[Finding]], Sequence[Action]]
DEFAULT_LIMITS = Limits()


def run_agent(
    question: Question,
    choose: Planner,
    tools: Mapping[str, Tool],
    limits: Limits = DEFAULT_LIMITS,
    clock: Callable[[], float] = time.monotonic,
) -> Run:
    """Work on the question until it is answered or a limit or safeguard ends the run.

    The time limit is checked between steps, so a tool that hangs is not cut off and needs a timeout of its
    own. Python cannot stop a running thread, so a save that was "cut off" could still happen afterwards.
    """
    started = clock()
    box = ToolBox(tools, limits.tool_calls)
    found: list[Finding] = []
    steps: list[Step] = []

    def ended(stop: Stop, why: str) -> Run:
        return Run(question, stop, why, tuple(steps), tuple(found), box.calls)

    for number in range(1, limits.steps + 1):
        if clock() - started >= limits.seconds:
            limit = f"the limit of {limits.seconds:g} seconds"
            why = f"{limit}, checked between steps, was over before step {number}"
            return ended(Stop.OUT_OF_TIME, why)
        action = None
        try:
            action = _next_action(choose, question, found)
            answer = box.use(action.tool, action.argument)
        except Halt as halt:
            steps.append(Step(number, str(action or "choose a step"), stopped_by=halt.why))
            return ended(halt.stop, halt.why)
        new = tuple(finding for finding in dict.fromkeys(answer) if finding not in found)
        found += new
        steps.append(Step(number, str(action), new, "" if new else "nothing new"))
        if not question.open_parts(found):
            return ended(Stop.DONE, "every part of the question has a source")
        if not new:
            return ended(Stop.NO_PROGRESS, f"step {number} found nothing that was not known before")
    return ended(Stop.OUT_OF_STEPS, f"the limit is {limits.steps} steps")


def _next_action(choose: Planner, question: Question, found: Sequence[Finding]) -> Action:
    """The step to take. When the model has no clear favourite, a person chooses, not the loop."""
    try:
        actions = list(choose(question, tuple(found)))
        decision = decide([Option(str(action), action.confidence) for action in actions])
    except Exception as error:
        raise Halt(Stop.NO_USABLE_REPLY, f"{type(error).__name__}: {error}") from error
    if decision.ask:
        choices = " or ".join(option.value for option in decision.options)
        raise Halt(Stop.ASK_A_PERSON, f"{decision.why}{': ' if choices else ''}{choices}")
    return next(action for action in actions if str(action) == decision.options[0].value)
