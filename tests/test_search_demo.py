"""Steps 6 to 8 of the demo show the newer contract, a reasoned silence, and the failures."""

from __future__ import annotations

import re

import pytest
import search_steps

from evals.measure import RIGHT
from evals.run import FULL, PLAIN, measure_all


@pytest.fixture
def shown(capsys):
    def run(step) -> str:
        step(None)
        return capsys.readouterr().out

    return run


def test_step_6_cites_the_newer_contract_and_shows_what_it_left_out(shown):
    text = shown(search_steps.cite_the_newer_contract)
    assert re.search(r"Answer: .*\$48,000.*\n.*contract-2031, clause 1, signed 2031-04-08", text)
    assert re.search(r"Left out: .*\$42,000.*\n.*contract-2030, clause 1", text)


def test_step_7_gives_a_reason_and_no_answer(shown):
    text = shown(search_steps.stay_silent)
    assert "No answer: the closest passage covers" in text and "Answer: " not in text


def test_step_8_shows_every_total_and_every_question_the_baseline_won(shown):
    text = shown(search_steps.show_the_results)
    results = measure_all()["held_out"]
    for number in (sum(r.outcome == RIGHT for r in results[name]) for name in (FULL, PLAIN)):
        assert re.search(rf"right in total.*\b{number}\b", text)
    for ours, plain in zip(results[FULL], results[PLAIN]):
        if ours.outcome != RIGHT and plain.outcome == RIGHT:
            assert ours.question.text in text
    assert "Same as the saved results: yes" in text and "was refused for" in text
