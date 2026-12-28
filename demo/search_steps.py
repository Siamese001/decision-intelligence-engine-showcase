"""Steps 6 to 8 of the demo: a cited answer, silence with a reason, and the results with their failures."""

from __future__ import annotations

import re
from pathlib import Path

from decision_engine.graph.facts import Source
from decision_engine.search.library import Library, Passage, load_library
from decision_engine.search.search import Search
from evals.baseline import PlainKeywordSearch
from evals.measure import MISLEADING, RIGHT, UNHELPFUL, Result, summary
from evals.questions import DATA as QUESTIONS
from evals.questions import HELD_OUT, TUNING, load_questions
from evals.release_gate import IndexRefused, LiveSearch
from evals.run import CAREFUL, FULL, PLAIN, RESULTS, as_json, measure_all
from steps import DATA, Story

CONTRACTS = (
    ("old_contract.txt", Source("contract-2030", "contract", stated_on="2030-05-01", signed=True)),
    ("new_contract.txt", Source("contract-2031", "contract", stated_on="2031-04-08", signed=True)),
)
NUMBERED = re.compile(r"^(\d+)\. (.+)$", re.MULTILINE)


def read_contracts() -> Library:
    """Every numbered line is a passage. The same number in both contracts is the same clause."""
    passages = []
    for name, source in CONTRACTS:
        for number, text in NUMBERED.findall((DATA / name).read_text(encoding="utf-8")):
            passages.append(Passage(f"{source.source_id}, clause {number}", text, source, clause=number))
    return Library(tuple(passages))


def cite_the_newer_contract(story: Story) -> None:
    question = "What do the ticket kiosks cost us each year?"
    answer = Search(read_contracts()).answer(question)
    print(f"   Question: {question}")
    print(f'   Answer:   "{answer.passage.text}"')
    print(f"   Source:   {_cite(answer.passage)}")
    for old in answer.older:
        print(f'   Left out: "{old.text}"')
        print(f"             {_cite(old)}, replaced by the newer one")


def stay_silent(story: Story) -> None:
    contracts = read_contracts()
    question = "What does it cost to end the contract early?"
    silence = Search(contracts).answer(question)
    _, guess, _ = PlainKeywordSearch(contracts).reply(question)
    guessed = next(passage for passage in contracts.passages if passage.passage_id == guess)
    print(f"   Question: {question}")
    print(f"   No answer: {silence.reason}.")
    print(f'   Plain keyword search would have answered: "{guessed.text}"')


def show_the_results(story: Story) -> None:
    everything = measure_all()
    results = everything[HELD_OUT]
    print(f"   {len(results[FULL])} made-up questions that were kept aside while the search was being tuned.")
    _print_table({name: results[name] for name in (FULL, PLAIN, CAREFUL)})
    _print_failures(results[FULL], results[PLAIN])
    same = (RESULTS / "search.json").read_text(encoding="utf-8") == as_json(everything)
    print(f"   Worked out just now. Same as the saved results: {'yes' if same else 'NO'}.")
    _try_a_worse_index()


def _print_table(systems: dict[str, list[Result]]) -> None:
    columns = [summary(results) for results in systems.values()]
    print(f"   {'':<24}{'full search':>13}{'plain keyword':>15}{'keyword that can decline':>26}")

    def row(name: str, *cells: object) -> None:
        print(f"   {name:<24}{cells[0]!s:>13}{cells[1]!s:>15}{cells[2]!s:>26}")

    for kind, count in columns[0]["right_by_kind"].items():
        row(f"{kind} ({count['questions']})", *(column["right_by_kind"][kind]["right"] for column in columns))
    row("right in total", *(column["right"] for column in columns))
    row("wrong or misleading", *(column["misleading"] for column in columns))
    row("silent, but should not", *(column["too_silent"] for column in columns))


def _print_failures(ours: list[Result], plain: list[Result]) -> None:
    silent = sum(result.outcome in UNHELPFUL for result in ours)
    print(f"   What went wrong: {silent} times the full search was silent, but should not have been.")
    for result in ours:
        if result.outcome in MISLEADING:
            print(f'   It was wrong on "{result.question.text}"')
    lost = [b.question.text for a, b in zip(ours, plain) if a.outcome != RIGHT and b.outcome == RIGHT]
    print(f"   Plain keyword search was right on {len(lost)} of its misses:")
    for text in lost:
        print(f"      {text}")
    print("   All misses: evals/results/misses.md")


def _try_a_worse_index() -> None:
    library = load_library(QUESTIONS / "library.json")
    live = LiveSearch(Search(library))
    try:
        live.replace(Search(library, only_in_force=False), load_questions(TUNING))
    except IndexRefused as refusal:
        count = len(refusal.reasons)
        print(f"   A new index that forgot the version rule was refused for {count} reasons. One:")
        print(f"      {refusal.reasons[0]}")


def _cite(passage: Passage) -> str:
    return f"{passage.passage_id}, signed {passage.source.stated_on}"
