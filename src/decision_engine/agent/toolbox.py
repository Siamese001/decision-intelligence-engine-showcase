"""The only way an agent gets to a tool. It checks permission and counts before the tool runs, not after."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Callable

from decision_engine.agent.limits import Halt, Stop
from decision_engine.agent.question import Finding
from decision_engine.graph.approval import ApprovalVoid

# A tool gets its argument and the box it was called from. Most tools ignore the box. A tool that hands
# work to a helper uses it to give that helper a smaller box.
Tool = Callable[[str, "ToolBox"], Sequence[Finding]]

# An agent may use a helper, and that helper may use one more. Deeper than that nobody can follow the trace.
MAX_DEPTH = 2


class ToolBox:
    def __init__(self, tools: Mapping[str, Tool], max_calls: int) -> None:
        self._tools = dict(tools)
        self._max_calls = max_calls
        self._used: list[str] = []
        self._depth = 0

    @property
    def calls(self) -> int:
        return len(self._used)

    def use(self, name: str, argument: str) -> tuple[Finding, ...]:
        """Run a tool once. A failure ends the run; it is not hidden and not tried again."""
        if name not in self._tools:
            raise Halt(Stop.NOT_ALLOWED, f"'{name}' is not one of the tools this agent was given")
        if self.calls >= self._max_calls:
            raise Halt(
                Stop.OUT_OF_CALLS, f"'{name}' would be call {self.calls + 1}, the limit is {self._max_calls}"
            )
        self._used.append(name)
        try:
            findings = tuple(self._tools[name](argument, self))
        except Halt:
            raise
        except ApprovalVoid as error:
            raise Halt(Stop.NOT_APPROVED, f"'{name}' was refused: {error}") from error
        except Exception as error:
            raise Halt(Stop.TOOL_FAILED, f"'{name}' failed: {error}") from error
        if not all(isinstance(finding, Finding) for finding in findings):
            raise Halt(Stop.TOOL_FAILED, f"'{name}' returned something that is not a finding")
        return findings

    def only(self, names: Iterable[str]) -> ToolBox:
        """A box for a helper: some of the tools and the same count, so helpers cannot stretch a limit."""
        names = tuple(names)
        missing = [name for name in names if name not in self._tools]
        if missing:
            raise Halt(
                Stop.BAD_HANDOFF, f"a helper cannot get '{missing[0]}', its caller does not have it either"
            )
        if self._depth >= MAX_DEPTH:
            raise Halt(Stop.BAD_HANDOFF, f"helpers may go {MAX_DEPTH} levels deep, not further")
        box = ToolBox({name: self._tools[name] for name in names}, self._max_calls)
        box._used = self._used  # the same list, not a copy
        box._depth = self._depth + 1
        return box
