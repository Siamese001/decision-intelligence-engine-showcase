"""Decides whether a new search index may replace the live one.

A better average is not enough. An index that gets five more questions right and starts quoting an old
contract is refused, because nobody would notice from the average.
"""

from __future__ import annotations

from collections.abc import Sequence

from decision_engine.search.search import Search
from evals.measure import MISLEADING, RIGHT, Result, replies_of, run
from evals.questions import Question


class IndexRefused(ValueError):
    """The new index stays out. `reasons` names every question it would have made worse."""

    def __init__(self, reasons: Sequence[str]) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = tuple(reasons)


class LiveSearch:
    """Holds the index that answers questions. Keyword, meaning and links change together or not at all."""

    def __init__(self, search: Search) -> None:
        self.current = search
        self.previous: Search | None = None

    def replace(self, new: Search, questions: Sequence[Question]) -> None:
        """Switches to the new index if nothing got worse. The old one is kept for `go_back`."""
        reasons = why_not(self.current, new, questions)
        if reasons:
            raise IndexRefused(reasons)
        self.previous, self.current = self.current, new

    def go_back(self) -> None:
        """Returns to the index before the last change, for a fault that the questions did not show."""
        if self.previous is None:
            raise LookupError("there is no earlier index to go back to")
        self.current, self.previous = self.previous, None


def why_not(live: Search, new: Search, questions: Sequence[Question]) -> list[str]:
    """Every reason to refuse the new index. An empty list means it may go live."""
    if not {"answer", "silence"} <= {question.expect for question in questions}:
        return ["the test needs questions with an answer and questions without one"]
    before, after = run(replies_of(live), questions), run(replies_of(new), questions)
    reasons = [reason for pair in zip(before, after) for reason in _worse(*pair)]
    if after != run(replies_of(new), questions):
        reasons.append("the same questions got other replies the second time")
    return reasons


def _worse(before: Result, after: Result) -> list[str]:
    text = before.question.text
    # Wrong before is no excuse: an outdated contract misleads more than a passage that is off the point.
    is_new = (before.outcome, before.given) != (after.outcome, after.given)
    if after.outcome in MISLEADING and is_new:
        return [f'"{text}" is now {after.outcome}']
    if before.outcome == RIGHT != after.outcome:
        return [f'"{text}" was right and is now {after.outcome}']
    return []
