"""Scores replies against what a careful colleague would have done."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from decision_engine.search.search import Answer, Search, Silence
from evals.questions import Question

RIGHT = "right"
WRONG_PASSAGE = "answered with the wrong passage"
SHOULD_BE_SILENT = "answered, but the library has no answer"
GUESSED = "answered, without asking which person is meant"
TOO_SILENT = "silent, but the library has the answer"
DID_NOT_ASK = "silent, without asking which person is meant"
# A wrong answer misleads somebody. Silence only sends them to look for themselves.
MISLEADING = {WRONG_PASSAGE, SHOULD_BE_SILENT, GUESSED}
UNHELPFUL = {TOO_SILENT, DID_NOT_ASK}

# The ranked passages, the one given as the answer if any, and whether the reply asks which person is meant.
Reply = Callable[[str], "tuple[list[str], str | None, bool]"]


@dataclass(frozen=True)
class Result:
    question: Question
    ranked: tuple[str, ...]
    given: str | None
    outcome: str


def replies_of(search: Search) -> Reply:
    """The same shape of reply as the baseline gives."""

    def reply(question: str) -> tuple[list[str], str | None, bool]:
        ranked = [hit.passage.passage_id for hit in search.find(question)]
        answer = search.answer(question)
        given = answer.passage.passage_id if isinstance(answer, Answer) else None
        return ranked, given, isinstance(answer, Silence) and bool(answer.ask_back)

    return reply


def run(reply: Reply, questions: Iterable[Question]) -> list[Result]:
    results = []
    for question in questions:
        ranked, given, asks_back = reply(question.text)
        results.append(Result(question, tuple(ranked), given, _outcome(question, given, asks_back)))
    return results


def _outcome(question: Question, given: str | None, asks_back: bool) -> str:
    if question.expect == "silence":
        return RIGHT if given is None else SHOULD_BE_SILENT
    if question.expect == "ask which person":
        return RIGHT if asks_back else DID_NOT_ASK if given is None else GUESSED
    if given is None:
        return TOO_SILENT
    return RIGHT if given in question.answers else WRONG_PASSAGE


def points(results: Sequence[Result]) -> int:
    """What tuning tries to raise: plus one for a right reply, minus one for a misleading one."""
    return sum((r.outcome == RIGHT) - (r.outcome in MISLEADING) for r in results)


def summary(results: Sequence[Result]) -> dict:
    """Counts first, because with so few questions a percentage hides how few they are."""
    if not results:
        raise ValueError("nothing was measured, and that must not look like a result")
    kinds = list(dict.fromkeys(r.question.kind for r in results))
    answerable = [r for r in results if r.question.answers]
    return {
        "questions": len(results),
        "right": sum(r.outcome == RIGHT for r in results),
        "misleading": sum(r.outcome in MISLEADING for r in results),
        "too_silent": sum(r.outcome in UNHELPFUL for r in results),
        "gave_a_known_trap": sum(r.given in r.question.traps for r in results),
        "right_by_kind": {
            kind: {
                "right": sum(r.outcome == RIGHT for r in results if r.question.kind == kind),
                "questions": sum(r.question.kind == kind for r in results),
            }
            for kind in kinds
        },
        "ranking": {
            "questions": len(answerable),
            "ndcg_at_10": _mean(ndcg(r) for r in answerable),
            "reciprocal_rank": _mean(reciprocal_rank(r) for r in answerable),
            "answer_in_first_5": sum(bool(r.question.answers & set(r.ranked[:5])) for r in answerable),
        },
    }


def ndcg(result: Result, depth: int = 10) -> float:
    """How close the order is to the best one, from 0 to 1. Useful passages count more near the top."""

    def gain(grades: Iterable[int]) -> float:
        return sum((2**grade - 1) / math.log2(place + 1) for place, grade in enumerate(grades, start=1))

    grades = result.question.grades
    best = gain(sorted(grades.values(), reverse=True)[:depth])
    return gain(grades.get(passage_id, 0) for passage_id in result.ranked[:depth]) / best


def reciprocal_rank(result: Result) -> float:
    """1 when the answer is first, a half when it is second, 0 when it was not found."""
    answers = result.question.answers
    places = (place for place, passage_id in enumerate(result.ranked, start=1) if passage_id in answers)
    return 1 / next(places, math.inf)


def compare(ours: Sequence[Result], theirs: Sequence[Result]) -> dict:
    """Question by question. `chance` is how likely so lopsided a result is if both were equally good."""
    pairs = [(a.outcome == RIGHT, b.outcome == RIGHT) for a, b in zip(ours, theirs)]
    only_ours, only_theirs = pairs.count((True, False)), pairs.count((False, True))
    differ = only_ours + only_theirs
    tail = sum(math.comb(differ, i) for i in range(min(only_ours, only_theirs) + 1)) / 2**differ
    return {
        "only_full_search_right": only_ours,
        "only_baseline_right": only_theirs,
        "chance": round(min(1.0, 2 * tail), 4),
    }


def _mean(values: Iterable[float]) -> float:
    numbers = list(values)
    return round(sum(numbers) / len(numbers), 4) if numbers else 0.0
