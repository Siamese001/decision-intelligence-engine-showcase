"""How far an agent may go, and every way a run can end.

Each ending has a name. "It stopped" is not enough for whoever has to decide what to do next: a run that
ran out of tool calls needs a bigger limit, a run that went in circles needs a better question.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Stop(Enum):
    DONE = "done"
    ASK_A_PERSON = "a person has to choose"
    NO_PROGRESS = "no progress"
    OUT_OF_STEPS = "step limit reached"
    OUT_OF_CALLS = "tool limit reached"
    OUT_OF_TIME = "time limit reached"
    NOT_ALLOWED = "tool not allowed"
    NOT_APPROVED = "not the change that was approved"
    TOOL_FAILED = "a tool failed"
    NO_USABLE_REPLY = "no usable reply from the model"
    BAD_HANDOFF = "hand-off refused"


class Halt(Exception):
    """Raised by any safeguard to end the run. Only the loop catches it, and it never tries again."""

    def __init__(self, stop: Stop, why: str) -> None:
        super().__init__(why)
        self.stop = stop
        self.why = why


@dataclass(frozen=True)
class Limits:
    """`tool_calls` covers the whole run, including every call a helper makes.

    `seconds` is checked between steps. It does not cut off a tool that is still running.
    """

    steps: int = 4
    tool_calls: int = 6
    seconds: float = 30.0

    def __post_init__(self) -> None:
        # Written this way round so that a value that is not a number is refused as well.
        if not (self.steps > 0 and self.tool_calls > 0 and self.seconds > 0):
            raise ValueError("every limit has to be above zero")
