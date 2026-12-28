"""The search cites the version in force, keeps people and boats apart, and says nothing without evidence."""

from __future__ import annotations

import pytest

from decision_engine.graph.facts import Source
from decision_engine.search.by_graph import MAX_PASSAGES_PER_NAME, Links
from decision_engine.search.fusion import fuse
from decision_engine.search.library import Library, Passage
from decision_engine.search.search import Answer, Search, Silence
from decision_engine.search.settings import Settings

OLD = Source("contract-old", "contract", "2030-05-01", signed=True)
NEW = Source("contract-new", "contract", "2031-04-08", signed=True)
DRAFT = Source("contract-draft", "contract", "2031-05-01", signed=False)
STAFF = Source("staff-list", "staff list", "2031-05-01")
NAMES = {
    "Marta Quillfeather": "person",
    "Marta Oskby": "person",
    "Yusra Pellwick": "person",
    "Grey Heron": "boat",
    "Little Tern": "boat",
    "Nettle Yard": "yard",
    "island route": "route",
}
PASSAGES = (
    Passage("repair-old", "A broken kiosk is repaired within 48 hours.", OLD, "repair"),
    Passage("repair-new", "A broken kiosk is repaired within 24 hours.", NEW, "repair"),
    Passage("repair-draft", "A broken kiosk is repaired within 6 hours.", DRAFT, "repair"),
    Passage("heron-yard", "The Grey Heron is overhauled at Nettle Yard.", STAFF),
    Passage("heron-route", "The Grey Heron sails the island route.", STAFF),
    Passage("quillfeather-days", "Marta Quillfeather does not work on Fridays.", STAFF),
    Passage("oskby-job", "Marta Oskby leads the safety team.", STAFF),
    Passage("pellwick-job", "Yusra Pellwick leads harbour operations.", STAFF),
    Passage("wind", "The captain stops all sailings when the wind is above 45 knots.", STAFF),
)
LIBRARY = Library(PASSAGES, NAMES)
REPAIR = "Within how many hours is a broken kiosk repaired?"


def ask(question: str, **options) -> Answer | Silence:
    return Search(LIBRARY, **options).answer(question)


def test_the_signed_version_in_force_answers_and_the_others_are_listed():
    """The draft is the newest of the three. It is not signed, so it may not replace a signed contract."""
    answer = ask(REPAIR)
    assert answer.passage.passage_id == "repair-new"
    assert {old.passage_id for old in answer.older} == {"repair-old", "repair-draft"}


def test_the_order_of_the_passages_does_not_decide_the_version():
    answer = Search(Library(PASSAGES[::-1], NAMES)).answer(REPAIR)
    assert answer.passage.passage_id == "repair-new"


def test_a_question_about_the_past_gets_the_old_version_and_not_the_draft():
    """The draft was never signed, so its six hours were never the rule."""
    answer = ask("Within how many hours was a broken kiosk repaired previously?")
    assert answer.passage.passage_id == "repair-old"


@pytest.mark.parametrize(
    "question",
    [
        "How many hours earlier must a broken kiosk be repaired?",
        "Within how many hours is a kiosk broken by a former passenger repaired?",
        "Within how many hours is a kiosk that is used to sell tickets repaired when broken?",
    ],
)
def test_words_that_only_sound_like_the_past_do_not_bring_back_an_old_rule(question):
    assert "repair-old" not in {hit.passage.passage_id for hit in found(question)}
    assert found(question)[0].passage.passage_id == "repair-new"


@pytest.mark.parametrize(
    "question",
    [
        "Within how many hours was a broken kiosk repaired under the earlier contract?",
        "Within how many hours was a broken kiosk repaired in the old version?",
        "Within how many hours was it that they used to repair a broken kiosk?",
    ],
)
def test_the_past_can_be_asked_for_in_several_ways(question):
    assert ask(question).passage.passage_id == "repair-old"


@pytest.mark.parametrize(
    "question",
    [
        "The older contract said 48 hours. Within how many hours is a broken kiosk repaired?",
        "Within how many hours was a broken kiosk repaired previously?",
    ],
)
def test_a_replaced_version_is_never_quoted_without_naming_the_one_that_counts(question):
    answer = ask(question)
    assert answer.passage.passage_id == "repair-old"
    assert answer.cautions == (
        "repair-old is no longer in force. repair-new, dated 2031-04-08, counts instead",
    )
    assert "48 hours" in str(answer) and "repair-new" in str(answer)


def test_a_replaced_version_is_marked_even_when_the_index_forgets_the_version_rule():
    answer = ask(REPAIR, only_in_force=False)
    assert answer.passage.passage_id != "repair-new" and "repair-new" in answer.cautions[0]


def test_an_unsigned_draft_is_never_quoted_without_saying_so():
    """Nothing signed exists here, so the draft is the best there is. It is still only a draft."""
    answer = Search(Library((PASSAGES[2],))).answer(REPAIR)
    assert answer.cautions == ("repair-draft is an unsigned draft",) and "unsigned" in str(answer)


def test_an_unsigned_draft_in_the_list_of_other_versions_is_marked_too():
    answer = ask(REPAIR)
    assert answer.cautions == (
        "repair-draft is an unsigned draft. repair-new, dated 2031-04-08, counts instead",
    )


def test_the_second_passage_of_an_answer_is_marked_as_well():
    """The yard is right, but the boat is on this route only according to a timetable that was replaced."""
    route = [
        Passage("route-old", "The Grey Heron sails the island route.", OLD, "route"),
        Passage("route-new", "The Little Tern sails the island route.", NEW, "route"),
    ]
    library = Library((PASSAGES[3], *route), NAMES)
    answer = Search(library).answer("Which yard overhauls the boat previously on the island route?")
    assert (answer.passage.passage_id, answer.via.passage_id) == ("heron-yard", "route-old")
    assert answer.cautions == (
        "route-old is no longer in force. route-new, dated 2031-04-08, counts instead",
    )


def test_an_answer_in_force_carries_no_caution():
    assert ask("What does Marta Oskby lead?").cautions == ()


def test_an_answer_can_need_two_passages_and_names_both():
    question = "Which yard overhauls the boat on the island route?"
    answer = ask(question)
    assert (answer.passage.passage_id, answer.via.passage_id) == ("heron-yard", "heron-route")
    assert isinstance(ask(question, settings=Settings(graph=0.0)), Silence)


def test_another_boats_yard_is_not_an_answer():
    question = "Which yard overhauls the Little Tern?"
    assert "heron-yard" not in {hit.passage.passage_id for hit in found(question)}
    assert isinstance(ask(question), Silence)


def test_people_who_share_a_first_name_are_kept_apart():
    assert ask("What does Marta Oskby lead?").passage.passage_id == "oskby-job"
    assert "oskby-job" not in {hit.passage.passage_id for hit in found("What does Marta Quillfeather lead?")}


@pytest.mark.parametrize("name", ["Marta", "marta", "MARTA"])
@pytest.mark.parametrize("question", ["What does {} lead?", "What Does {} Lead?", "What does {}'s team do?"])
def test_a_shared_first_name_alone_gets_a_question_back(question, name):
    assert ask(question.format(name)).ask_back == ("Marta Oskby", "Marta Quillfeather")


@pytest.mark.parametrize("name", ["Marta Oskby", "marta oskby", "Marta oskby"])
def test_a_full_name_needs_no_question_whatever_its_capitals(name):
    assert ask(f"What does {name} lead?").passage.passage_id == "oskby-job"


def test_a_first_name_only_one_person_has_needs_no_question():
    assert ask("What does yusra lead?").passage.passage_id == "pellwick-job"


@pytest.mark.parametrize(
    "question, missing",
    [
        ("Where can I park my motorbike?", "no passage mentions any of this"),
        ("How much does the repair of a kiosk window cost?", "window, cost"),
    ],
)
def test_without_evidence_there_is_silence_and_a_reason(question, missing):
    silence = ask(question)
    assert isinstance(silence, Silence) and missing in silence.reason


def test_a_name_alone_is_not_evidence():
    """The passage is about the right boat, and says nothing about its age."""
    assert isinstance(ask("How old is the Grey Heron?", settings=Settings(min_coverage=0.01)), Silence)


def test_fusion_counts_places_and_ignores_a_ranking_that_found_nothing():
    weights = {"keyword": 0.5, "meaning": 0.5, "graph": 0.15}
    joined = fuse({"keyword": ["a", "b"], "meaning": ["b", "c"], "graph": []}, weights)
    assert list(joined) == ["b", "a", "c"]
    assert joined["b"] == pytest.approx(0.5 / 22 + 0.5 / 21)


def test_a_name_that_is_everywhere_links_nothing():
    """Following it would connect every passage with every other one."""
    common = {f"p{i}": frozenset({"Grey Heron"}) for i in range(MAX_PASSAGES_PER_NAME + 1)}
    rare = {f"p{i}": frozenset({"Grey Heron"}) for i in range(3)}
    assert not Links(common).from_passages(["p0"])
    assert set(Links(rare).from_passages(["p0"])) == {"p1", "p2"}


def found(question: str):
    return Search(LIBRARY).find(question)
