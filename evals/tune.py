"""Picks the settings, on the tuning questions only. The held-out ones are never loaded here.

    python3 evals/tune.py

A setting moves away from the full system's value only if that wins points. With this few questions a tie is
the usual case, and a tie is no reason to change anything.
"""

from __future__ import annotations

import itertools
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "src")]

from decision_engine.search.library import Library, load_library
from decision_engine.search.search import Search
from decision_engine.search.settings import Settings
from evals.baseline import PlainKeywordSearch
from evals.measure import points, replies_of, run
from evals.questions import DATA, TUNING, Question, load_questions

# The same numbers as in the full system. The last one limits another kind of score there, see Settings.
FULL_SYSTEM = Settings(keyword=0.50, meaning=0.50, graph=0.15, rerank_share=0.70, min_coverage=0.68)
KEYWORD_SHARES = (0.30, 0.50, 0.70)
GRAPH_WEIGHTS = (0.15, 0.30, 0.50)
RERANK_SHARES = (0.50, 0.70, 0.90)
MIN_COVERAGES = (0.50, 0.55, 0.60, 0.65, 0.68, 0.70, 0.75, 0.80)


def grid() -> list[Settings]:
    return [
        Settings(keyword, round(1 - keyword, 2), graph, rerank, coverage)
        for keyword, graph, rerank, coverage in itertools.product(
            KEYWORD_SHARES, GRAPH_WEIGHTS, RERANK_SHARES, MIN_COVERAGES
        )
    ]


def best_settings(library: Library, questions: Sequence[Question]) -> tuple[Settings, dict[Settings, int]]:
    """The most points, and among equals the one with the fewest changes from the full system."""
    scored = {settings: points(run(replies_of(Search(library, settings)), questions)) for settings in grid()}
    return max(scored, key=lambda settings: (scored[settings], -_changes(settings))), scored


def best_cut_off(library: Library, questions: Sequence[Question]) -> float:
    """The baseline gets the same treatment: the lowest score at which it does best."""
    plain = PlainKeywordSearch(library)
    tried = sorted({0.0, *(round(plain.best_score(question.text), 2) for question in questions)})
    scored = {cut: points(run(PlainKeywordSearch(library, cut).reply, questions)) for cut in tried}
    return max(scored, key=lambda cut: (scored[cut], -cut))


def _changes(settings: Settings) -> int:
    return sum(getattr(settings, name) != value for name, value in vars(FULL_SYSTEM).items())


if __name__ == "__main__":
    library, questions = load_library(DATA / "library.json"), load_questions(TUNING)
    chosen, scored = best_settings(library, questions)
    print(f"{len(scored)} combinations on {len(questions)} tuning questions")
    print(f"full system's settings: {scored[FULL_SYSTEM]} points")
    print(f"best: {scored[chosen]} points with {chosen}")
    print(f"baseline's best cut-off: {best_cut_off(library, questions)}")
