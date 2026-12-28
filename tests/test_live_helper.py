"""When the live helper speaks, when it stays silent, and that it names the right reason."""

from __future__ import annotations

import pytest

from decision_engine.live.helper import LiveHelper
from decision_engine.live.speak_gate import Silence, Statement, decide_to_speak
from decision_engine.live.wording import read_words, sentences

ON_FILE = (
    Statement("old", "The contract starts on 1 May 2030.", replaced_by="new"),
    Statement("new", "The contract starts on 1 May 2031."),
    Statement("new", "The contract costs $48,000 a year."),
    Statement("test", "The card readers have not been tested in rain."),
    Statement("test", "The old kiosks stay on until June."),
    Statement("team", "Harbour operations looks after the kiosks."),
)


def decide(line, statements=ON_FILE, heard=0.95):
    return decide_to_speak(line, statements, heard)


@pytest.mark.parametrize(
    ("line", "source"),
    [
        ("Harbour operations looks after the kiosks.", "team"),
        ("harbour operations looks after the kiosks", "team"),
        ("The contract costs $48,000 a year.", "new"),
        ("The contract costs forty-eight thousand dollars a year.", "new"),
        ("The contract starts on 1 May 2031.", "new"),
        ("The card readers haven't been tested in rain.", "test"),
        ("The card readers haven\u2019t been tested in rain.", "test"),
        ("The old kiosks stay on until June.", "test"),
    ],
)
def test_speaks_when_a_source_says_the_same(line, source):
    decision = decide(line)
    assert (decision.say, decision.sources, decision.silence) == (line, (source,), None)


# The dropped words are named, so that a reader sees at once what the line would have hidden.
@pytest.mark.parametrize(
    ("on_file", "dropped"),
    [
        ("The contract has yet to be signed.", "has, yet, to, be"),
        ("The contract is hardly signed.", "hardly"),
        ("The contract isnt signed.", "isnt"),
        ("The contract is not signed.", "not"),
        ("The contract is almost signed.", "almost"),
        ("The contract is signed unless the price changes.", "the, unless, price, changes"),
        ("The contract was supposed to be signed.", "was, supposed, to, be"),
        ("The contract is no longer signed.", "no, longer"),
        ("The supplier denies that the contract is signed.", "the, supplier, denies, that"),
        ("The contract is signed without a price.", "without, a, price"),
        ("The contract is signed only if the test passes.", "the, only, if, test, passes"),
        ("The contract is rumoured to be signed.", "rumoured, to, be"),
        ("The contract is falsely called signed.", "falsely, called"),
        ("The contract is signed, says a passenger.", "says, a, passenger"),
        ("The contract is signed in a draft.", "in, a, draft"),
        ("The contract is to be signed.", "to, be"),
        ("The contract is half signed.", "half"),
        ("Nobody says the contract is signed.", "nobody, says"),
        ("If the test passes, the contract is signed.", "if, the, test, passes"),
        ("The contract is anything but signed.", "anything, but"),
        ("The contract is zorgly signed.", "zorgly"),  # not a word at all, so on nobody's list
    ],
)
def test_a_dropped_word_means_silence_and_is_named(on_file, dropped):
    decision = decide("The contract is signed.", [Statement("mail", on_file)])
    assert (decision.say, decision.sources, decision.silence) == ("", (), Silence.LEFT_OUT)
    assert decision.detail == f'{dropped}. mail says "{on_file}"'


@pytest.mark.parametrize(
    ("on_file", "line"),
    [
        ("The supplier failed to sign the contract.", "The supplier did sign the contract."),
        ("The supplier failed to sign the contract.", "The supplier signed the contract."),
        ("The supplier refuses to sign the contract.", "The supplier will sign the contract."),
        ("The supplier refuses to sign the contract.", "The supplier signs the contract."),
    ],
)
def test_a_failure_or_a_refusal_does_not_come_out_as_done(on_file, line):
    decision = decide(line, [Statement("mail", on_file)])
    assert (decision.say, decision.silence) == ("", Silence.NO_SOURCE)


# Each pair differs only in words, order or signs that look harmless. That is why no word is on a free list.
@pytest.mark.parametrize(
    ("on_file", "line"),
    [
        ("The supplier is to be paid.", "The supplier is paid."),
        ("The supplier is paid for repairs.", "The supplier has paid for repairs."),
        ("The captain is paid by the supplier.", "The captain paid the supplier."),
        ("Our office sold the most kiosks.", "Our office sold most kiosks."),
        ("The contract ends that year.", "The contract ends a year."),
        ("A kiosk is broken.", "The kiosks are broken."),
        ("The kiosks were open.", "The kiosks are open."),
        ("The contract is not signed and not paid.", "The contract is not signed and paid."),
        ("Is the contract signed?", "The contract is signed."),
        ("The contract is signed?", "The contract is signed."),
        ("The supplier, says the captain, has signed.", "The supplier says the captain has signed."),
        ("The contract is waiting for Capt. Nobody has signed.", "Nobody has signed."),
        ("Unconfirmed. The contract is signed.", "The contract is signed."),
        ("The supplier calls the ferry company.", "The ferry company calls the supplier."),
        ("Two kiosks and five card readers arrive.", "Five kiosks and two card readers arrive."),
        ("The supplier repairs kiosks at our expense.", "The supplier repairs kiosks."),
    ],
)
def test_no_word_order_or_sign_is_harmless(on_file, line):
    decision = decide(line, [Statement("mail", on_file)])
    assert decision.say == "" and decision.silence is not None


@pytest.mark.parametrize(
    ("line", "reason", "detail"),
    [
        ("", Silence.NOTHING_TO_SAY, ""),
        (".", Silence.NOTHING_TO_SAY, ""),
        ("The supplier pays for repairs.", Silence.NO_SOURCE, "lacks: supplier, pays, repairs"),
        ("Harbour operations never looks after the kiosks.", Silence.NO_SOURCE, "lacks: never"),
        ("Harbour operations looks after the kiosks!", Silence.NO_SOURCE, "lacks: !"),
        ("The contract costs $42,000 a year.", Silence.WRONG_FIGURE, '"The contract costs $48,000 a year."'),
        ("The contract costs forty-eight dollars a year.", Silence.WRONG_FIGURE, "$48,000"),
        ("The contract costs 48,000 a year.", Silence.LEFT_OUT, "dollars. new says"),
        ("The card readers have been tested in rain.", Silence.LEFT_OUT, "not. test says"),
        ("The old kiosks stay on.", Silence.LEFT_OUT, "until, June. test says"),
        ("The kiosks looks after Harbour operations.", Silence.NO_SOURCE, "lacks: Harbour"),
        ("The contract starts on 1 May 2030.", Silence.OUT_OF_DATE, "old said so, new replaced it"),
        ("We guarantee the contract starts on 1 May 2031.", Silence.COMMITS_SOMEBODY, "'guarantee'"),
        ("Harbour operations looks after the kiosks. " * 6, Silence.TOO_LONG, "36 words, at most 35"),
    ],
)
def test_stays_silent_and_names_the_reason(line, reason, detail):
    decision = decide(line)
    assert (decision.say, decision.sources, decision.silence) == ("", (), reason)
    assert detail in decision.detail


def test_the_same_words_in_another_order_are_called_that():
    on_file = [Statement("mail", "The supplier calls the captain.")]
    assert decide("The captain calls the supplier.", on_file).silence is Silence.OTHER_ORDER


def test_a_promise_is_held_back_even_when_a_source_has_the_same_words():
    line = "We promise a second year."
    assert decide(line, [Statement("mail", line)]).silence is Silence.COMMITS_SOMEBODY


@pytest.mark.parametrize("heard", [0.0, 0.59, float("nan")])
def test_a_remark_that_was_not_heard_well_gets_no_answer(heard):
    assert decide("Harbour operations looks after the kiosks.", heard=heard).silence is Silence.NOT_HEARD


def test_a_line_can_join_statements_sentence_by_sentence():
    line = "Harbour operations looks after the kiosks. The contract starts on 1 May 2031."
    assert decide(line).sources == ("team", "new")


def test_one_unproven_sentence_holds_back_the_whole_line():
    line = "Harbour operations looks after the kiosks. The supplier pays for repairs."
    assert (decide(line).say, decide(line).silence) == ("", Silence.NO_SOURCE)


def test_a_statement_of_two_sentences_is_spoken_whole():
    text = "The test is unconfirmed. The card readers passed."
    assert decide(text, [Statement("mail", text)]).sources == ("mail",)
    assert decide("The card readers passed.", [Statement("mail", text)]).silence is Silence.LEFT_OUT


def test_one_claim_cannot_be_stitched_together_from_two_sources():
    decision = decide("Harbour operations tested the card readers in rain.")
    assert decision.silence is Silence.NO_SOURCE


@pytest.mark.parametrize(
    "other",
    ["The contract is not signed.", "The contract has yet to be signed.", "The contract is signed in part."],
)
def test_silent_when_another_current_source_says_something_else(other):
    line = "The contract is signed."
    decision = decide(line, [Statement("a", line), Statement("b", other)])
    assert (decision.say, decision.silence) == ("", Silence.SOURCES_DIFFER)
    assert decision.detail == f'a backs it, but b says "{other}"'


def test_a_replaced_source_does_not_count_as_a_difference():
    assert decide("The contract starts on 1 May 2031.").sources == ("new",)


def test_nothing_on_file_means_silence():
    assert decide("Harbour operations looks after the kiosks.", []).silence is Silence.NO_SOURCE


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("It costs $48,000.", "It costs forty-eight thousand dollars."),
        ("It can't move.", "It cannot move."),
        ("It won't move.", "It will not move."),
        ("Twenty-one kiosks", "21 kiosks"),
    ],
)
def test_two_spellings_of_the_same_words_are_equal(one, other):
    assert read_words(one) == read_words(other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("It costs $48,000.", "It costs forty-eight thousand euros."),
        ("It costs $48,000.", "It costs forty-eight thousand."),
        ("Twenty, one of them new", "Twenty-one of them new"),
        ("It takes 4.5 days.", "It takes 45 days."),
        ("It stays on.", "It stays on..."),
    ],
)
def test_words_that_differ_stay_different(one, other):
    assert read_words(one) != read_words(other)


def test_a_line_is_cut_after_a_full_stop_a_question_and_an_exclamation():
    assert sentences(" It is on. Is it? It is! ") == ["It is on.", "Is it?", "It is!"]


class Model:
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def __call__(self, name, prompt):
        self.prompts.append(prompt)
        return self.reply


def test_the_model_cannot_talk_its_way_past_the_check():
    reply = {"line": "The supplier pays for repairs.", "backed": True, "confidence": 1.0}
    assert LiveHelper(Model(reply), ON_FILE).hear("Who pays?", 0.95).silence is Silence.NO_SOURCE


def test_the_model_is_not_asked_about_a_remark_nobody_is_sure_of():
    model = Model({"line": "Harbour operations looks after the kiosks."})
    assert LiveHelper(model, ON_FILE).hear("Who, eh?", 0.4).silence is Silence.NOT_HEARD
    assert model.prompts == []


@pytest.mark.parametrize("reply", [{}, {"line": None}, {"line": 7}, {"line": "  "}])
def test_a_reply_without_a_line_is_silence(reply):
    assert LiveHelper(Model(reply), ON_FILE).hear("Who?", 0.95).silence is Silence.NOTHING_TO_SAY


def test_the_model_is_told_which_source_was_replaced():
    model = Model({"line": ""})
    LiveHelper(model, ON_FILE).hear("From when?", 0.95)
    assert "- [old] The contract starts on 1 May 2030. (replaced)" in model.prompts[0]


def test_known_price_a_correct_line_in_other_words_is_held_back():
    assert decide("The kiosks are looked after by harbour operations.").say == ""


def test_known_gap_a_contradiction_in_other_words_is_not_noticed():
    on_file = [Statement("a", "The contract is signed."), Statement("b", "The supplier tore it up.")]
    assert decide("The contract is signed.", on_file).silence is None


def test_known_gap_a_promise_in_other_words_is_not_noticed():
    line = "You have our word."
    assert decide(line, [Statement("mail", line)]).silence is None
