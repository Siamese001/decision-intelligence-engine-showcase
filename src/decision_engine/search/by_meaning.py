"""A small stand-in for search by meaning. It is not a language model and does not understand anything.

The full system compares vectors from a trained model. Here a text becomes a vector of trimmed words and
synonym groups, so "Who mends the boats?" finds "repairs the ships" only because synonyms.txt says so. Any
other rewording is missed. The interface is the same, so a real model can take its place.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping

from decision_engine.search.words import Rarity, Word


class MeaningIndex:
    def __init__(self, texts: Mapping[str, Iterable[Word]], rarity: Rarity) -> None:
        self._rarity = rarity
        self._vectors = {passage_id: self._vector(text) for passage_id, text in texts.items()}

    def scores(self, question: Iterable[Word]) -> dict[str, float]:
        """Passages that point in the same direction as the question (cosine), best first."""
        asked = self._vector(question)
        found = {
            passage_id: score
            for passage_id, vector in self._vectors.items()
            if (score := sum(weight * vector.get(group, 0.0) for group, weight in asked.items())) > 0
        }
        return dict(sorted(found.items(), key=lambda item: (-item[1], item[0])))

    def _vector(self, text: Iterable[Word]) -> dict[str, float]:
        counts = Counter(word.group for word in text)
        weights = {group: count * self._rarity[group] for group, count in counts.items()}
        length = math.sqrt(sum(weight**2 for weight in weights.values())) or 1.0
        return {group: weight / length for group, weight in weights.items()}
