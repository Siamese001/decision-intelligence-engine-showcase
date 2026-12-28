"""The judge has to prove its objections, is asked in the right order, and only once."""

from __future__ import annotations

import pytest

from decision_engine.judge.evidence import UnusableReply, weigh
from decision_engine.judge.judge import Judge
from decision_engine.judge.reads import CHECKS, checks_prompt, first_time_reader_prompt
from decision_engine.quotes import MIN_QUOTE_WORDS, quote_is_in

SOURCE = (
    "Finance lead: The new contract is $48,000 a year, up from $42,000.\n"
    "Harbour manager: We decide on the owner later."
)
GOOD = "The new contract costs $48,000 a year. The owner is still open."
BAD = "The new contract costs $42,000 a year. The owner is still open."

OMISSION = {
    "check": "open_points",
    "kind": "MISSING",
    "draft_quote": "",
    "problem": "not mentioned",
    "source_quote": "We decide on the owner later",
}
OLD_PRICE = {
    "check": "figures",
    "kind": "WRONG",
    "problem": "old price",
    "draft_quote": "costs $42,000 a year",
    "source_quote": "The new contract is $48,000 a year",
}
READER_OK = {"verdict": "FIT", "understood": "the price went up"}


def reply(draft, findings=(), **answers):
    """A judge reply that says yes to everything, with a real quote, except where told otherwise."""
    yes = {"answer": "YES", "quote": " ".join(draft.split()[:4])}
    checks = {name: answers.get(name, yes) for name in CHECKS}
    return {"checks": {k: v for k, v in checks.items() if v is not None}, "findings": list(findings)}


NO = {"answer": "NO", "quote": ""}


class ScriptedModel:
    """Answers each read from a list and remembers what it was shown."""

    def __init__(self, checks, first_time_reader=()):
        self.replies = {"checks": list(checks), "first_time_reader": list(first_time_reader)}
        self.seen = []

    def __call__(self, read, prompt):
        self.seen.append((read, prompt))
        return self.replies[read].pop(0)


@pytest.fixture
def judge_with(tmp_path):
    return lambda model: Judge(model, tmp_path / "verdicts.jsonl")


def test_a_planted_error_is_caught_with_both_quotes(judge_with):
    verdict = judge_with(ScriptedModel([reply(BAD, [OLD_PRICE], figures=NO)])).review(BAD, SOURCE)
    assert not verdict.passed
    assert (verdict.proven[0].draft_quote, verdict.proven[0].source_quote) == (
        "costs $42,000 a year",
        "The new contract is $48,000 a year",
    )


@pytest.mark.parametrize("finding", [OLD_PRICE, OMISSION], ids=["error", "omission"])
def test_a_proven_objection_counts_even_when_the_judge_ticked_the_check(judge_with, finding):
    verdict = judge_with(ScriptedModel([reply(BAD, [finding])])).review(BAD, SOURCE)
    assert not verdict.passed
    assert verdict.reasons == (f"{finding['check']}: {finding['problem']}",)


def test_a_draft_that_denies_the_source_in_the_sources_own_words_is_stopped():
    draft = "Nobody confirmed that the new contract is $48,000 a year. The owner is still open."
    denial = {**OLD_PRICE, "draft_quote": "Nobody confirmed that the new contract is $48,000 a year"}
    assert not weigh(reply(draft, [denial], figures=NO), draft, SOURCE).passed


@pytest.mark.parametrize(
    "finding",
    [
        {**OLD_PRICE, "source_quote": "The new contract is half price"},
        {**OLD_PRICE, "draft_quote": "costs nothing at all"},
        {**OLD_PRICE, "source_quote": "half price"},
        {**OMISSION, "source_quote": "The supplier warned us about a delay"},
    ],
    ids=["not in the source", "not in the draft", "short and made up", "omission nobody mentioned"],
)
def test_an_objection_with_a_made_up_quote_is_set_aside_but_kept(finding):
    result = weigh(reply(BAD, [finding], **{finding["check"]: NO}), BAD, SOURCE)
    assert result.passed and len(result.ignored) == 1


@pytest.mark.parametrize(
    "change, why",
    [
        ({"kind": "NOTE"}, "only a note"),
        ({"draft_quote": "$42,000", "source_quote": "$48,000"}, "with quotes under 3 words"),
        ({"source_quote": ""}, "with quotes under 3 words"),
    ],
    ids=["only a note", "real but short", "nothing to quote from the source"],
)
def test_a_no_with_weak_evidence_still_stops_the_draft_and_says_why(change, why):
    """Only a made-up quote discredits a no. Each of these three once let the wrong price through."""
    result = weigh(reply(BAD, [{**OLD_PRICE, **change}], figures=NO), BAD, SOURCE)
    assert not result.passed and result.failed_checks == {"figures": f"answered no, {why}: old price"}


def test_a_made_up_quote_does_not_cancel_the_other_reasons_for_a_no():
    made_up = {**OLD_PRICE, "source_quote": "The new contract is half price"}
    result = weigh(reply(BAD, [made_up, {**OLD_PRICE, "kind": "NOTE"}], figures=NO), BAD, SOURCE)
    assert not result.passed and len(result.ignored) == 1


def test_a_short_quote_alone_does_not_overrule_a_yes():
    short = {**OLD_PRICE, "draft_quote": "$42,000", "source_quote": "$48,000"}
    result = weigh(reply(BAD, [short]), BAD, SOURCE)
    assert result.passed and len(result.ignored) == 1


def test_the_judge_is_told_how_long_a_quote_has_to_be():
    assert f"at least {MIN_QUOTE_WORDS} words" in checks_prompt(GOOD, SOURCE)


def test_a_no_without_any_finding_still_counts():
    """The judge may have a reason it failed to write down, so this one is not waved through."""
    assert weigh(reply(GOOD, figures=NO), GOOD, SOURCE).failed_checks == {"figures": "answered no"}


def test_a_no_backed_by_a_quoted_omission_counts():
    assert "open_points" in weigh(reply(GOOD, [OMISSION], open_points=NO), GOOD, SOURCE).failed_checks


@pytest.mark.parametrize(
    "answer", [None, {"answer": "YES", "quote": "words that are not there"}, {"answer": "YES"}]
)
def test_a_yes_needs_a_real_quote_and_silence_is_a_no(answer):
    assert "decisions" in weigh(reply(GOOD, decisions=answer), GOOD, SOURCE).failed_checks


@pytest.mark.parametrize(
    "broken",
    [
        {},
        {"checks": {}},
        {"checks": {}, "findings": [{"check": "figures"}]},
        reply(BAD, [{**OLD_PRICE, "kind": "Wrong"}], figures=NO),
        reply(BAD, [{**OMISSION, "check": "open points"}], open_points=NO),
        reply(BAD, [{**OLD_PRICE, "kind": "NOTE"}], figures={"answer": "PARTLY", "quote": ""}),
    ],
    ids=["empty", "no findings", "half a finding", "unknown kind", "unknown check", "unknown answer"],
)
def test_a_reply_in_the_wrong_form_is_no_verdict_at_all(judge_with, broken, tmp_path):
    with pytest.raises(UnusableReply):
        judge_with(ScriptedModel([broken])).review(GOOD, SOURCE)
    assert not (tmp_path / "verdicts.jsonl").exists()


def test_an_invented_figure_is_stopped_without_paying_for_a_model(judge_with):
    model = ScriptedModel([])
    verdict = judge_with(model).review("The contract costs 12% more.", SOURCE)
    assert not verdict.passed and "12%" in verdict.reasons[0] and model.seen == []


def test_the_second_read_only_runs_when_the_first_found_nothing(judge_with):
    failing = ScriptedModel([reply(BAD, [OLD_PRICE], figures=NO)], [READER_OK])
    passing = ScriptedModel([reply(GOOD)], [READER_OK])
    assert judge_with(failing).review(BAD, SOURCE).calls == ("checks",)
    assert judge_with(passing).review(GOOD, SOURCE).calls == ("checks", "first_time_reader")


def test_the_first_time_reader_sees_the_draft_and_nothing_else(judge_with):
    model = ScriptedModel([reply(GOOD)], [READER_OK])
    judge_with(model).review(GOOD, SOURCE)
    prompt = model.seen[1][1]
    assert prompt == first_time_reader_prompt(GOOD)
    assert "Finance lead" not in prompt and "figures" not in prompt


@pytest.mark.parametrize("verdict, outcome", [("NOT_FIT", "fails"), (None, "no verdict")])
def test_the_first_time_reader_can_stop_a_draft(judge_with, verdict, outcome):
    judge = judge_with(ScriptedModel([reply(GOOD)], [{"verdict": verdict, "reason": "unclear"}]))
    if outcome == "fails":
        assert not judge.review(GOOD, SOURCE).passed
    else:
        with pytest.raises(UnusableReply):
            judge.review(GOOD, SOURCE)


def test_asking_again_gets_the_first_answer_and_no_model_call(judge_with):
    """The second reply in the script is a yes. It must never be reached."""
    model = ScriptedModel([reply(BAD, [OLD_PRICE], figures=NO), reply(BAD)], [READER_OK])
    first = judge_with(model).review(BAD, SOURCE)
    again = judge_with(model).review(BAD + "  \n", SOURCE)  # a new Judge, and only extra spaces in the draft
    assert (again.passed, again.repeated, len(model.seen)) == (False, True, 1)
    assert again.proven == first.proven


def test_a_changed_draft_is_a_new_question(judge_with):
    model = ScriptedModel([reply(BAD, [OLD_PRICE], figures=NO), reply(GOOD)], [READER_OK])
    judge = judge_with(model)
    assert not judge.review(BAD, SOURCE).passed
    assert judge.review(GOOD, SOURCE).passed


@pytest.mark.parametrize(
    "quote, found",
    [
        ("the new  contract\nis $48,000", True),
        ("new contract is $48,000", True),
        ("contract is $" + "48,0", False),
        ("new contract", False),
        ("", False),
    ],
)
def test_a_quote_has_to_be_there_word_for_word(quote, found):
    assert quote_is_in(quote, SOURCE) is found
