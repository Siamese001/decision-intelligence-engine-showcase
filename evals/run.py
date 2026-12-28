"""Runs every question through the search and the baselines, and rewrites the results.

    python3 evals/run.py

It writes results/search.json and results/misses.md. The same code and data always give the same files, and a
test fails when the saved ones no longer match.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "src")]

from decision_engine.search.library import load_library
from decision_engine.search.search import Search
from decision_engine.search.settings import Settings
from evals.baseline import PlainKeywordSearch
from evals.measure import RIGHT, Reply, Result, compare, replies_of, run, summary
from evals.questions import DATA, HELD_OUT, TUNING, load_questions
from evals.tune import best_cut_off

RESULTS = Path(__file__).parent / "results"
FULL, PLAIN, CAREFUL = "full search", "plain keyword search", "keyword search that can decline"


def systems() -> dict[str, Reply]:
    """The search, two baselines, and the search with one part taken out at a time."""
    library = load_library(DATA / "library.json")
    cut_off = best_cut_off(library, load_questions(TUNING))
    return {
        FULL: replies_of(Search(library)),
        PLAIN: PlainKeywordSearch(library).reply,
        CAREFUL: PlainKeywordSearch(library, cut_off).reply,
        "full search without meaning": replies_of(Search(library, Settings(keyword=1.0, meaning=0.0))),
        "full search without links": replies_of(Search(library, Settings(graph=0.0))),
        "full search without reranking": replies_of(Search(library, Settings(rerank_share=0.0))),
        "full search without the version rule": replies_of(Search(library, only_in_force=False)),
    }


def measure_all() -> dict[str, dict[str, list[Result]]]:
    replies = systems()
    return {
        part: {name: run(reply, load_questions(part)) for name, reply in replies.items()}
        for part in (HELD_OUT, TUNING)
    }


def as_json(measured: dict[str, dict[str, list[Result]]]) -> str:
    report = {
        part: {
            "systems": {name: summary(results) for name, results in by_system.items()},
            "full_search_against": {
                name: compare(by_system[FULL], by_system[name]) for name in (PLAIN, CAREFUL)
            },
        }
        for part, by_system in measured.items()
    }
    return json.dumps(report, indent=2) + "\n"


def as_list_of_misses(measured: dict[str, dict[str, list[Result]]]) -> str:
    lines = ["# Every question the full search got wrong", "", "Written by `python3 evals/run.py`."]
    for part, title in ((HELD_OUT, "Held-out questions"), (TUNING, "Tuning questions")):
        results = measured[part][FULL]
        misses = [result for result in results if result.outcome != RIGHT]
        lines += ["", f"## {title}: {len(misses)} of {len(results)}", ""]
        lines += ["| Question | Kind | What happened | Plain keyword search |", "| --- | --- | --- | --- |"]
        plain = {result.question.question_id: result for result in measured[part][PLAIN]}
        lines += [_row(miss, plain[miss.question.question_id]) for miss in misses]
    return "\n".join(lines) + "\n"


def _row(miss: Result, plain: Result) -> str:
    question = miss.question
    return f"| {question.text} | {question.kind} | {_what_happened(miss)} | {_what_happened(plain)} |"


def _what_happened(result: Result) -> str:
    return result.outcome + (f" (`{result.given}`)" if result.given else "")


def as_table(by_system: dict[str, list[Result]], names: Sequence[str]) -> list[str]:
    """Right replies, misleading ones and silences, for a reader who will not open the results file."""
    rows = [f"{'':<38}{'right':>7}{'misleading':>12}{'silent, but should not':>24}"]
    for name in names:
        numbers = summary(by_system[name])
        rows.append(f"{name:<38}{numbers['right']:>7}{numbers['misleading']:>12}{numbers['too_silent']:>24}")
    return rows


if __name__ == "__main__":
    everything = measure_all()
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "search.json").write_text(as_json(everything), encoding="utf-8")
    (RESULTS / "misses.md").write_text(as_list_of_misses(everything), encoding="utf-8")
    for part, by_system in everything.items():
        print(f"\n{part.replace('_', '-')} questions: {len(by_system[FULL])}")
        print("\n".join(as_table(by_system, list(by_system))))
    print(f"\nWritten to {RESULTS}")
