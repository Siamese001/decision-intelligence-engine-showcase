"""When the agent asks, and what it learns from the answers."""

from __future__ import annotations

import pytest

from decision_engine.human_gate.past_answers import Answer, adjust
from decision_engine.human_gate.when_to_ask import Option, decide


def options(*confidences):
    return [Option(f"option {number}", confidence) for number, confidence in enumerate(confidences, start=1)]


@pytest.mark.parametrize(
    "confidences, ask",
    [
        ((0.96, 0.04), False),
        ((0.74, 0.66), True),  # close call, although the best option is good enough
        ((0.60, 0.10), True),  # clear lead, but the best option is weak
        ((0.65, 0.10), False),  # exactly good enough
        ((0.90, 0.70), True),  # a lead of exactly 20 points is still a close call, whatever the floats say
        ((0.90, 0.69), False),
        ((0.64,), True),
        ((0.97,), False),
        ((), True),
    ],
)
def test_weak_or_close_options_are_put_to_a_person(confidences, ask):
    assert decide(options(*confidences)).ask is ask


@pytest.mark.parametrize("broken", [None, float("nan"), float("inf"), -0.1, 95, True, "0.9"])
def test_a_confidence_that_makes_no_sense_leads_to_a_question(broken):
    assert decide(options(broken, 0.1)).ask


def test_something_that_cannot_be_taken_back_is_always_asked():
    assert decide(options(0.99, 0.01), irreversible=True).ask


def test_the_best_option_comes_first_whatever_order_the_model_used():
    assert [o.value for o in decide(options(0.1, 0.8, 0.3)).options] == ["option 2", "option 3", "option 1"]


def answer(number, chosen="option 1", by_person=True):
    others = tuple(o for o in ("option 1", "option 2") if o != chosen)
    return Answer(f"question-{number}", "owner", chosen, others, by_person)


@pytest.mark.parametrize(
    "chosen, times, ask",
    [("option 1", 1, False), ("option 2", 1, True), ("option 2", 2, False)],
    ids=["agrees with the model", "goes against it once", "goes against it twice"],
)
def test_answers_settle_a_close_call_sooner_when_they_agree_with_the_model(chosen, times, ask):
    close = options(0.74, 0.66)
    assert decide(close).ask
    answers = [answer(number, chosen) for number in range(times)]
    decision = decide(adjust(close, answers, topic="owner"))
    assert decision.ask is ask and decision.options[0].value == chosen


def test_overturning_a_confident_model_takes_more_than_one_answer():
    sure = options(0.95, 0.05)
    once = decide(adjust(sure, [answer(1, "option 2")], topic="owner"))
    often = decide(adjust(sure, [answer(n, "option 2") for n in range(20)], topic="owner"))
    assert once.options[0].value == "option 1"
    assert often.options[0].value == "option 2"


@pytest.mark.parametrize(
    "answers, topic, question_id",
    [
        ([answer(1, by_person=False)] * 5, "owner", None),
        ([answer(1)], "another topic", None),
        ([answer(1)], "owner", "question-1"),
    ],
    ids=["its own decisions", "another topic", "the question being asked"],
)
def test_what_must_not_move_the_confidence(answers, topic, question_id):
    close = options(0.74, 0.66)
    assert adjust(close, answers, topic=topic, question_id=question_id) == close


def test_an_answer_recorded_twice_counts_once():
    close = options(0.74, 0.66)
    assert adjust(close, [answer(1)] * 5, topic="owner") == adjust(close, [answer(1)], topic="owner")
