"""Facts read from a meeting need real quotes, saved replies fit one prompt only, and the demo runs."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from steps import OLD_CONTRACT_FACTS

from decision_engine.meeting import read_facts
from decision_engine.quotes import quote_is_in
from decision_engine.saved_model import NoSavedReply, SavedReplies

ROOT = Path(__file__).resolve().parents[1]
MEETING = "Finance lead: The new contract is $48,000 a year."


def proposal(*options):
    return {"facts": [{"subject": "kiosk contract", "relation": "annual_fee", "options": list(options)}]}


REAL = {"value": "$48,000", "confidence": 0.7, "quote": "The new contract is $48,000"}


def test_a_fact_with_a_real_quote_is_kept():
    kept, dropped = read_facts(lambda read, prompt: proposal(REAL), MEETING)
    assert [o.value for o in kept[0].options] == ["$48,000"] and not dropped


@pytest.mark.parametrize(
    "bad",
    [
        {"value": "$42,000", "confidence": 0.6, "quote": "The old contract was cheaper"},
        {"value": "quite a lot", "confidence": 0.6, "quote": "The new contract is $48,000"},
    ],
    ids=["nobody said it", "wrong type"],
)
def test_one_bad_option_drops_the_whole_fact(bad):
    """Keeping only the good option would turn a doubtful fact into one that needs no question."""
    kept, dropped = read_facts(lambda read, prompt: proposal(REAL, bad), MEETING)
    assert not kept and len(dropped) == 1


def test_a_real_quote_that_is_too_short_is_not_called_made_up():
    short = {**REAL, "quote": "$48,000"}
    kept, dropped = read_facts(lambda read, prompt: proposal(short), MEETING)
    assert not kept and "too short" in str(dropped[0]) and "nobody said" not in str(dropped[0])


def test_a_saved_reply_is_never_used_for_another_prompt():
    with pytest.raises(NoSavedReply):
        SavedReplies(ROOT / "demo" / "data" / "saved_replies.json")("facts", "a slightly different prompt")


def test_the_starting_facts_quote_the_old_contract():
    contract = (ROOT / "demo" / "data" / "old_contract.txt").read_text(encoding="utf-8")
    assert all(quote_is_in(quote, contract) for _, _, quote in OLD_CONTRACT_FACTS)


def run_demo(*arguments, answer=""):
    # -S leaves out installed packages, so this also proves that the demo needs only Python itself.
    command = [sys.executable, "-S", str(ROOT / "demo" / "run.py"), *arguments]
    return subprocess.run(
        command, input=answer, capture_output=True, text=True, check=True, timeout=120
    ).stdout


def test_the_demo_tells_the_whole_story():
    output = run_demo()
    for line in (
        "No model was called",
        'Thrown out: has risk, because nobody said "The supplier warned us about a delay"',
        'The meeting said: "The new contract is $48,000 a year, up from $42,000"',
        "Same draft again: still refused, with 0 model calls.",
        "Corrected draft: passed, after 2 separate reads.",
        "looked after by: stopped to ask, because the best option leads by only 8 points.",
        "Saved looked after by: harbour operations (5 of 5 checks passed)",
        "The old fee is kept as history: $42,000 until 2031-04-08, then $48,000.",
        "Refused before writing: this is not the change that was approved, so it needs a new approval.",
        "Refused (4 of 5 checks passed):",
        "The file now holds the wrong fee: $42,000.",
        "The next one to open it is told. Undone, and all 16 rows match the copy.",
    ):
        assert line in output
    assert output.count("Undone. All 16 rows match") == 2


def test_the_person_can_choose_the_other_option():
    output = run_demo("--ask", answer="7\n2\n")
    assert "Saved looked after by: ticket office" in output
