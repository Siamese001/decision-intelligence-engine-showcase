"""The numbers that can be tuned. evals/tune.py compares them on the tuning questions only."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """The full system's numbers. Tuning tried 215 other combinations here and none did better.

    `min_coverage` is the same number for another thing. The full system applies 0.68 to the score of a
    trained model, this copy to the share of the question that a passage covers.
    """

    keyword: float = 0.50
    meaning: float = 0.50
    graph: float = 0.15
    rerank_share: float = 0.70  # how much the reading counts against the joined ranking
    min_coverage: float = 0.68  # below this the answer is silence
