"""Joins rankings that cannot be compared by score (reciprocal rank fusion).

A keyword score of 7.2 and a cosine of 0.61 have nothing in common, but "second in both lists" means
something. So only the positions count.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence

# Softens the gap between first and second place, so no single ranking decides alone.
RANK_OFFSET = 20


def fuse(rankings: Mapping[str, Sequence[str]], weights: Mapping[str, float]) -> dict[str, float]:
    """One score per passage, best first. A ranking that found nothing hands its weight to the others."""
    active = {name: weights[name] for name, ranking in rankings.items() if ranking and weights[name] > 0}
    total = sum(active.values())
    scores: dict[str, float] = defaultdict(float)
    for name, weight in active.items():
        for position, passage_id in enumerate(rankings[name], start=1):
            scores[passage_id] += weight / total / (RANK_OFFSET + position)
    return dict(sorted(scores.items(), key=lambda item: (-item[1], item[0])))
