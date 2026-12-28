"""Reads each candidate next to the question and scores how much of the question it covers, from 0 to 1.

The full system uses a trained model that reads both texts together. This stand-in counts: every word of the
question weighs as much as it is rare, and a synonym counts for less than the word itself. The score is what
decides about silence, because unlike a rank it can say that even the best passage is not good enough.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from decision_engine.search.words import Rarity, Word

SYNONYM_CREDIT = 0.8
# An answer that needs two passages is a bit less certain than one that needs one.
SECOND_PASSAGE_CREDIT = 0.9
WRONG_KIND_CREDIT = 0.7


@dataclass(frozen=True)
class Asked:
    """The words of a question, and the groups among them that are not just part of a name."""

    words: tuple[Word, ...]
    beyond_names: frozenset[str]


@dataclass(frozen=True)
class Coverage:
    """`via` is the passage that had to be read along with this one, if any. `missing` is in neither."""

    score: float
    missing: tuple[str, ...]
    via: str | None = None


class Reranker:
    def __init__(self, texts: Mapping[str, list[Word]], rarity: Rarity) -> None:
        self._texts = texts
        self._rarity = rarity

    def read(self, asked: Asked, passage_id: str, linked: Iterable[str], right_kind: bool) -> Coverage:
        """The best score of the passage alone, or together with one passage it is linked to."""
        readings = [self._cover(asked, self._texts[passage_id], None, 1.0)]
        for via in linked:
            both = self._texts[passage_id] + self._texts[via]
            readings.append(self._cover(asked, both, via, SECOND_PASSAGE_CREDIT))
        best = max(readings, key=lambda reading: reading.score)
        return best if right_kind else Coverage(best.score * WRONG_KIND_CREDIT, best.missing, best.via)

    def _cover(self, asked: Asked, text: list[Word], via: str | None, credit: float) -> Coverage:
        forms = {word.form for word in text}
        groups = {word.group for word in text}
        covered = total = 0.0
        missing = []
        for word in asked.words:
            weight = self._rarity[word.group]
            total += weight
            if word.form in forms:
                covered += weight
            elif word.group in groups:
                covered += weight * SYNONYM_CREDIT
            else:
                missing.append(word.written)
        # "What does Pennywhistle Cleaning cost?" is not answered by just any passage with that name in it.
        only_the_name = asked.beyond_names and not asked.beyond_names & groups
        score = 0.0 if only_the_name or not total else credit * covered / total
        return Coverage(score, tuple(missing), via)
