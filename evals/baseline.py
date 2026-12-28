"""What the search has to beat: plain keyword search over the same passages, with the same index."""

from __future__ import annotations

from decision_engine.search.by_keyword import KeywordIndex
from decision_engine.search.library import Library


class PlainKeywordSearch:
    """Takes the best keyword match. It knows no versions, no names and no links between passages.

    With `min_score` above 0 it can decline as well. Without that, comparing silence would be unfair.
    """

    def __init__(self, library: Library, min_score: float = 0.0) -> None:
        self._index = KeywordIndex(library.passages)
        self._min_score = min_score

    def reply(self, question: str) -> tuple[list[str], str | None, bool]:
        """The ranked passages, the one it answers with, and whether it asks back (never)."""
        scores = self._index.scores(question)
        ranked = list(scores)
        answers = bool(ranked) and scores[ranked[0]] >= self._min_score
        return ranked[:10], ranked[0] if answers else None, False

    def best_score(self, question: str) -> float:
        return max(self._index.scores(question).values(), default=0.0)
