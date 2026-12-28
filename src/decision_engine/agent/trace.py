"""What happened in a run, written down so that a person can follow it."""

from __future__ import annotations

from dataclasses import dataclass

from decision_engine.agent.limits import Stop
from decision_engine.agent.question import Finding, Question


@dataclass(frozen=True)
class Step:
    """`stopped_by` is filled in when this step ended the run early. That step is kept, not dropped."""

    number: int
    action: str
    found: tuple[Finding, ...] = ()
    stopped_by: str = ""


@dataclass(frozen=True)
class Run:
    question: Question
    stop: Stop
    why: str
    steps: tuple[Step, ...]
    found: tuple[Finding, ...]
    tool_calls: int


def as_text(run: Run) -> str:
    lines = []
    for step in run.steps:
        lines.append(f"step {step.number}: {step.action}{'  <- stopped here' if step.stopped_by else ''}")
        lines += [f'   {f.part}: "{f.quote}" [{f.source_id}]' for f in step.found]
    lines.append(f"Ended: {run.stop.value}. {run.why[:1].upper()}{run.why[1:]}.")
    still_open = run.question.open_parts(run.found)
    if still_open:
        lines.append(f"Still open: {', '.join(still_open)}.")
    lines.append(f"Used {_count(len(run.steps), 'step')} and {_count(run.tool_calls, 'tool call')}.")
    return "\n".join(lines)


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}{'' if number == 1 else 's'}"
