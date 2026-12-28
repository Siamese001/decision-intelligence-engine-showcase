"""Each way an agent run can end, and that a safeguard stops the tool before it runs, not after."""

from __future__ import annotations

import pytest
from conftest import make_fact

from decision_engine.agent.handoff import HandBack, HandOff, hand_off
from decision_engine.agent.limits import Halt, Limits, Stop
from decision_engine.agent.loop import run_agent
from decision_engine.agent.planner import Action, ModelPlanner
from decision_engine.agent.question import Finding, Question
from decision_engine.agent.toolbox import ToolBox
from decision_engine.agent.trace import as_text
from decision_engine.graph.approval import approve
from decision_engine.graph.writer import preview, save_fact

QUESTION = Question("Who looks after the kiosks, and since when?", {"who": "the team", "when": "the date"})
WHO = Finding("who", "Harbour operations looks after the kiosks", "note")
WHEN = Finding("when", "since the first of May", "note")
SOURCES = {
    "note": "Harbour operations looks after the kiosks since the first of May.",
    "diary": "Nothing much.",
}


def planner(*steps):
    """Takes the given steps in order. It fails when it is asked once more than planned."""
    left = iter(steps)

    def choose(question, found):
        step = next(left)
        if isinstance(step, Exception):
            raise step
        return step if isinstance(step, list) else [Action(step, "", 0.95)]

    return choose


class Recorder:
    """A tool that counts how often it really ran."""

    def __init__(self, *findings, error=None):
        self.runs = 0
        self._findings = findings
        self._error = error

    def __call__(self, argument, box):
        self.runs += 1
        if self._error:
            raise self._error
        return list(self._findings)


def endless():
    """A tool that finds something new every time, so only a limit can end the run."""
    count = iter(range(1000))
    return lambda argument, box: [Finding("other", f"finding number {next(count)}", "note")]


def test_ends_when_every_part_has_a_source():
    run = run_agent(QUESTION, planner("a", "b"), {"a": Recorder(WHO), "b": Recorder(WHEN)})
    assert (run.stop, run.found, len(run.steps), run.tool_calls) == (Stop.DONE, (WHO, WHEN), 2, 2)


def test_the_step_limit_ends_a_run_that_keeps_finding_things():
    run = run_agent(QUESTION, planner(*"aaaaa"), {"a": endless()}, Limits(steps=3, tool_calls=9))
    assert (run.stop, len(run.steps), run.tool_calls) == (Stop.OUT_OF_STEPS, 3, 3)


def test_the_tool_limit_stops_the_call_before_it_runs():
    first, second = Recorder(WHO), Recorder(WHEN)
    run = run_agent(QUESTION, planner("a", "b"), {"a": first, "b": second}, Limits(tool_calls=1))
    assert (run.stop, second.runs, run.tool_calls) == (Stop.OUT_OF_CALLS, 0, 1)
    assert run.steps[-1].stopped_by  # the step that hit the limit is still in the trace


def test_the_time_limit_is_checked_before_the_next_step():
    times = iter([0.0, 1.0, 31.0])
    second = Recorder(WHEN)
    run = run_agent(QUESTION, planner("a", "b"), {"a": Recorder(WHO), "b": second}, clock=lambda: next(times))
    assert (run.stop, second.runs, run.found) == (Stop.OUT_OF_TIME, 0, (WHO,))


def test_known_gap_a_slow_tool_is_not_cut_off_only_the_next_step_is():
    now = [0.0]
    second = Recorder(WHEN)

    def slow(argument, box):
        now[0] = 500.0
        return [WHO]

    run = run_agent(QUESTION, planner("slow", "b"), {"slow": slow, "b": second}, clock=lambda: now[0])
    assert (run.stop, run.found, second.runs) == (Stop.OUT_OF_TIME, (WHO,), 0)
    assert "checked between steps, was over before step 2" in run.why


def test_finding_the_same_thing_again_is_no_progress():
    tool = Recorder(WHO)
    run = run_agent(QUESTION, planner(*"aaaa"), {"a": tool})
    assert (run.stop, tool.runs) == (Stop.NO_PROGRESS, 2)


def test_a_tool_the_agent_was_not_given_is_refused():
    run = run_agent(QUESTION, planner("delete_everything"), {"a": Recorder(WHO)})
    assert (run.stop, run.tool_calls) == (Stop.NOT_ALLOWED, 0)


def test_a_failing_tool_is_not_tried_again():
    tool = Recorder(error=ConnectionError("no network"))
    run = run_agent(QUESTION, planner(*"aaaa"), {"a": tool})
    assert (run.stop, tool.runs) == (Stop.TOOL_FAILED, 1)
    assert "no network" in run.why


def test_a_tool_that_returns_something_else_is_a_failure():
    run = run_agent(QUESTION, planner("a"), {"a": lambda argument, box: ["Harbour operations"]})
    assert run.stop is Stop.TOOL_FAILED


@pytest.mark.parametrize(
    "reply",
    [{}, {"next": "look_up"}, {"next": [{"tool": "a"}]}, {"next": [{"tool": "a", "confidence": "high"}]}],
)
def test_an_unusable_reply_ends_the_run_and_the_model_is_asked_once(reply):
    asked = []
    tool = Recorder(WHO)
    model = ModelPlanner(lambda name, prompt: asked.append(prompt) or reply, {"a": "a tool"})
    run = run_agent(QUESTION, model, {"a": tool})
    assert (run.stop, len(asked), tool.runs) == (Stop.NO_USABLE_REPLY, 1, 0)


@pytest.mark.parametrize("confidences", [(0.80, 0.70), (0.60, 0.10), ()])
def test_without_a_clear_favourite_a_person_chooses(confidences):
    tool = Recorder(WHO)
    steps = [Action("a", str(number), confidence) for number, confidence in enumerate(confidences)]
    run = run_agent(QUESTION, planner(steps), {"a": tool})
    assert (run.stop, tool.runs) == (Stop.ASK_A_PERSON, 0)


def test_the_favourite_is_taken_wherever_it_stands_in_the_list():
    wrong, right = Recorder(WHEN), Recorder(WHO)
    steps = [Action("wrong", "", 0.05), Action("right", "", 0.90)]
    run_agent(QUESTION, planner(steps), {"wrong": wrong, "right": right}, Limits(steps=1))
    assert (wrong.runs, right.runs) == (0, 1)


def test_limits_have_to_be_above_zero():
    for wrong in ({"steps": 0}, {"tool_calls": -1}, {"seconds": float("nan")}):
        with pytest.raises(ValueError):
            Limits(**wrong)


def test_a_question_without_parts_is_refused():
    with pytest.raises(ValueError):
        Question("Anything?", {})


def test_the_trace_shows_the_quotes_the_reason_and_what_is_still_open():
    text = as_text(run_agent(QUESTION, planner(*"ab"), {"a": Recorder(WHO)}))
    assert '"Harbour operations looks after the kiosks" [note]' in text
    assert "tool not allowed" in text
    assert "Still open: when." in text


# Handing work to a helper


def ask_helper(helper, tools=("read",), may_read=("note",), limits=None, extra=None):
    """Run an agent whose only step is to hand the part "who" to `helper`."""
    task = HandOff("who", "Find the team.", may_read, tools)
    box = {
        "read": Recorder(WHO),
        **(extra or {}),
        "ask": lambda argument, box: hand_off(task, helper, box, SOURCES),
    }
    question = Question("Who?", {"who": "the team"})
    return run_agent(question, planner("ask"), box, limits or Limits())


def test_a_helper_with_a_real_quote_is_believed():
    assert ask_helper(lambda task, box: HandBack((WHO,))).stop is Stop.DONE


@pytest.mark.parametrize(
    "back",
    [
        HandBack((Finding("who", "The ticket office looks after them", "note"),)),  # made up
        HandBack((Finding("who", "Harbour operations looks", "diary"),)),  # not in the source it names
        HandBack((Finding("when", "since the first of May", "note"),)),  # another part of the question
        HandBack(),  # nothing, and no reason
        {"findings": [WHO]},  # not the agreed form
    ],
)
def test_a_bad_answer_from_a_helper_is_refused(back):
    run = ask_helper(lambda task, box: back)
    assert (run.stop, run.found) == (Stop.BAD_HANDOFF, ())


def test_a_real_quote_from_a_source_outside_the_task_is_refused():
    back = HandBack((Finding("who", "Nothing much", "diary"), WHO))
    run = ask_helper(lambda task, box: back)
    assert run.stop is Stop.BAD_HANDOFF
    assert "not told to read" in run.why


def test_a_helper_may_find_nothing_if_it_says_why():
    run = ask_helper(lambda task, box: HandBack(why_nothing="the note does not say"))
    assert run.stop is Stop.NO_PROGRESS
    assert "the note does not say" in run.why


def test_a_helper_shares_the_tool_limit_of_its_caller():
    read = Recorder(WHO)

    def greedy(task, box):
        while True:
            box.use("read", "")

    run = ask_helper(greedy, limits=Limits(tool_calls=4), extra={"read": read})
    assert (run.stop, read.runs) == (Stop.OUT_OF_CALLS, 3)  # the hand-off itself was the first call


def test_a_helper_gets_only_the_tools_named_in_its_task():
    delete = Recorder(WHO)

    def nosy(task, box):
        return HandBack(tuple(box.use("delete", "")))

    run = ask_helper(nosy, extra={"delete": delete})
    assert (run.stop, delete.runs) == (Stop.NOT_ALLOWED, 0)


def test_nobody_can_pass_on_a_tool_they_do_not_have():
    run = ask_helper(lambda task, box: HandBack((WHO,)), tools=("send_money",))
    assert run.stop is Stop.BAD_HANDOFF


def test_helpers_of_helpers_end_at_two_levels():
    box = ToolBox({"read": Recorder(WHO)}, max_calls=9)
    second_level = box.only(["read"]).only(["read"])
    with pytest.raises(Halt) as refused:
        second_level.only(["read"])
    assert refused.value.stop is Stop.BAD_HANDOFF


@pytest.mark.parametrize("missing", ["part", "job", "may_read", "tools"])
def test_an_incomplete_hand_off_is_refused(missing):
    task = {"part": "who", "job": "Find it.", "may_read": ("note",), "tools": ("read",)}
    with pytest.raises(Halt, match=missing):
        HandOff(**{**task, missing: type(task[missing])()})


def test_known_gap_a_real_quote_that_does_not_answer_the_question_is_accepted():
    beside_the_point = HandBack((Finding("who", "since the first of May", "note"),))
    assert ask_helper(lambda task, box: beside_the_point).stop is Stop.DONE


# Saving something


def run_with_save(graph, saved_value):
    """A person approved saving "harbour operations". The tool then saves `saved_value`."""
    approval = approve(preview(graph, make_fact("looked_after_by", "harbour operations")), by="a person")

    def save_tool(argument, box):
        save_fact(graph, make_fact("looked_after_by", saved_value), approval)
        return [Finding("saved", "all checks passed", "receipt")]

    return run_agent(Question("Save it.", {"saved": "proof"}), planner("save"), {"save": save_tool})


def test_an_approved_change_is_saved(graph):
    assert run_with_save(graph, "harbour operations").stop is Stop.DONE


def test_a_change_nobody_approved_ends_the_run_and_saves_nothing(graph):
    before = graph.read_bytes()
    assert run_with_save(graph, "engine room").stop is Stop.NOT_APPROVED
    assert graph.read_bytes() == before
