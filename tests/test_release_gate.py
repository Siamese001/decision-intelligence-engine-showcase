"""A worse index stays out, whatever its average, and the live one keeps answering."""

from __future__ import annotations

import pytest

from decision_engine.graph.facts import Source
from decision_engine.search.library import Library, Passage, load_library
from decision_engine.search.search import Search, Silence
from decision_engine.search.settings import Settings
from evals.questions import DATA, TUNING, load_questions
from evals.release_gate import IndexRefused, LiveSearch, why_not

LIBRARY = load_library(DATA / "library.json")
QUESTIONS = load_questions(TUNING)


def test_an_index_that_quotes_old_versions_is_refused_and_the_live_one_stays():
    good = Search(LIBRARY)
    live = LiveSearch(good)
    with pytest.raises(IndexRefused) as refusal:
        live.replace(Search(LIBRARY, only_in_force=False), QUESTIONS)
    assert live.current is good and live.previous is None
    assert any("On which night are the boats cleaned?" in reason for reason in refusal.value.reasons)


def test_losing_one_passage_is_enough_even_when_much_more_is_gained():
    """The new index has links, which the live one lacks, so its average is far better."""
    lost = "handbook-wind"
    passages = tuple(passage for passage in LIBRARY.passages if passage.passage_id != lost)
    live, new = Search(LIBRARY, Settings(graph=0.0)), Search(Library(passages, LIBRARY.names))
    reasons = why_not(live, new, QUESTIONS)
    lost_question = '"At what wind do all sailings stop?" was right and is now silent'
    assert len(reasons) == 1 and reasons[0].startswith(lost_question)


def test_a_wrong_answer_is_worse_than_the_silence_before_it():
    """The live index here answers nothing, so no right answer is lost. The new one would still mislead."""
    silent = Search(LIBRARY, Settings(min_coverage=1.01))
    reasons = why_not(silent, Search(LIBRARY, only_in_force=False), QUESTIONS)
    assert '"On which night are the boats cleaned?" is now answered with the wrong passage' in reasons


def test_an_outdated_contract_in_place_of_another_wrong_answer_is_refused():
    """The question was wrong before and still is. Quoting a replaced contract is a new way to mislead."""
    source = Source("chat", "meeting", "2031-04-08")
    rumour = Passage("rumour", "The boats are cleaned on Sunday night.", source)
    others = tuple(p for p in LIBRARY.passages if not p.passage_id.startswith("cleaning-night"))
    live = Search(Library((*others, rumour), LIBRARY.names))
    new = Search(LIBRARY, only_in_force=False)
    questions = [question for question in QUESTIONS if question.question_id in {"version-04", "none-01"}]
    assert live.answer(questions[0].text).passage is rumour
    refused = '"On which night are the boats cleaned?" is now answered with the wrong passage'
    assert why_not(live, new, questions) == [refused]
    assert why_not(live, live, questions) == [], "an answer that was wrong before is not new"


def test_an_index_that_never_stays_silent_is_refused():
    reasons = why_not(Search(LIBRARY), Search(LIBRARY, Settings(min_coverage=0.0)), QUESTIONS)
    assert any("answered, but the library has no answer" in reason for reason in reasons)


def test_a_better_index_goes_live_and_the_old_one_is_kept():
    worse, better = Search(LIBRARY, Settings(graph=0.0)), Search(LIBRARY)
    live = LiveSearch(worse)
    live.replace(better, QUESTIONS)
    assert (live.current, live.previous) == (better, worse)


def test_there_is_a_way_back_to_the_index_before_and_no_further():
    old, new = Search(LIBRARY, Settings(graph=0.0)), Search(LIBRARY)
    live = LiveSearch(old)
    live.replace(new, QUESTIONS)
    live.go_back()
    assert live.current is old
    with pytest.raises(LookupError):
        live.go_back()
    assert live.current is old


@pytest.mark.parametrize("kinds", [set(), {"answer"}, {"silence"}, {"answer", "ask which person"}])
def test_a_test_that_could_not_fail_proves_nothing(kinds):
    """With no questions, or only one kind, any index would pass."""
    some = [question for question in QUESTIONS if question.expect in kinds]
    assert why_not(Search(LIBRARY), Search(LIBRARY), some)


def test_an_index_that_changes_its_mind_is_refused():
    class Moody(Search):
        asked = 0

        def answer(self, question):
            self.asked += 1
            return super().answer(question) if self.asked <= len(QUESTIONS) else Silence("not in the mood")

    reasons = why_not(Search(LIBRARY), Moody(LIBRARY), QUESTIONS)
    assert "the same questions got other replies the second time" in reasons
