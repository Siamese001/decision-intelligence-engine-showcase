"""Hands one part of the work to a helper, and checks what comes back.

A helper is often another model. It says what it found, and may be wrong about it. So its answer counts
only with a quote that code can find in a source the helper was told to read.

That proves the words are there. It does not prove that they answer the question; that is the judge's job.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Callable

from decision_engine.agent.limits import Halt, Stop
from decision_engine.agent.question import Finding
from decision_engine.agent.toolbox import ToolBox
from decision_engine.quotes import quote_is_in


@dataclass(frozen=True)
class HandOff:
    """Everything the helper gets to know. It is done when it has a quote that answers `part`."""

    part: str
    job: str
    may_read: tuple[str, ...]
    tools: tuple[str, ...]

    def __post_init__(self) -> None:
        for name, value in vars(self).items():
            if not value:
                raise Halt(Stop.BAD_HANDOFF, f"the hand-off does not say '{name}'")


@dataclass(frozen=True)
class HandBack:
    """Findings, or a reason why there are none. An empty answer without a reason is refused."""

    findings: tuple[Finding, ...] = ()
    why_nothing: str = ""


Helper = Callable[[HandOff, ToolBox], HandBack]


def hand_off(task: HandOff, helper: Helper, box: ToolBox, sources: Mapping[str, str]) -> tuple[Finding, ...]:
    """Let `helper` do the task with only the tools named in it, and return findings that were checked."""
    back = helper(task, box.only(task.tools))
    problem = _problem_with(back, task, sources)
    if problem:
        raise Halt(Stop.BAD_HANDOFF, f"the helper's answer was refused: {problem}")
    if not back.findings:
        raise Halt(Stop.NO_PROGRESS, f"the helper found nothing: {back.why_nothing}")
    return back.findings


def _problem_with(back: object, task: HandOff, sources: Mapping[str, str]) -> str | None:
    if not isinstance(back, HandBack):
        return "it is not in the agreed form"
    if not back.findings and not back.why_nothing:
        return "it is empty and gives no reason"
    for finding in back.findings:
        if finding.part != task.part:
            return f"it answers '{finding.part}', but was asked for '{task.part}'"
        if finding.source_id not in task.may_read:
            return f"it cites '{finding.source_id}', which it was not told to read"
        if not quote_is_in(finding.quote, sources.get(finding.source_id, "")):
            return f'"{finding.quote}" is not in {finding.source_id}'
    return None
