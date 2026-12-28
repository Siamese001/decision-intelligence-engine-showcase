"""The steps of the demo. Each one calls the real modules in `src` and prints what they returned."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from decision_engine.graph import database
from decision_engine.graph.approval import Approval, ApprovalVoid, ApprovedSave, approve
from decision_engine.graph.facts import Fact, Source
from decision_engine.graph.proof import Check, Receipt
from decision_engine.graph.recovery import WriteInterrupted
from decision_engine.graph.rows import connect_read_only
from decision_engine.graph.versions import history
from decision_engine.graph.writer import WriteRefused, carry_out, preview, save_fact
from decision_engine.human_gate.past_answers import Answer, adjust
from decision_engine.human_gate.when_to_ask import Decision, Option, decide
from decision_engine.judge.judge import Judge
from decision_engine.meeting import Proposal, corrected_recap_prompt, read_facts, recap_prompt
from decision_engine.saved_model import SavedReplies

DATA = Path(__file__).parent / "data"
MEETING = Source("meeting-2031-04-08", "meeting", stated_on="2031-04-08")
OLD_CONTRACT = Source("contract-2030", "contract", stated_on="2030-05-01", signed=True)
KIOSKS = "kiosk contract"
# What data/old_contract.txt says: relation, value and quote.
OLD_CONTRACT_FACTS = (
    ("annual_fee", "$42,000", "for $42,000 a year"),
    ("starts_on", "2030-05-01", "starts on 1 May 2030"),
    ("looked_after_by", "ticket office", "The ticket office looks after the kiosks"),
)
# The fact that the bad writes in step 5 try to save.
LATE_RISK = Fact(
    KIOSKS,
    "has_risk",
    "old kiosks must stay on until the rain test",
    MEETING,
    "the old kiosks stay switched on until that test is done",
)


@dataclass
class Story:
    """What the steps hand on to each other."""

    model: SavedReplies
    judge: Judge
    database: Path
    meeting: str
    ask_for_real: bool
    proposals: list[Proposal] = field(default_factory=list)
    approved: list[tuple[Fact, Approval]] = field(default_factory=list)


def start(folder: Path, ask_for_real: bool) -> Story:
    """Create the database with what the old contract said, before the meeting took place."""
    path = folder / "facts.sqlite"
    database.create(path)
    for relation, value, quote in OLD_CONTRACT_FACTS:
        fact = Fact(KIOSKS, relation, value, OLD_CONTRACT, quote)
        save_fact(path, fact, approve(preview(path, fact), by="demo set-up"))
    model = SavedReplies(DATA / "saved_replies.json")
    meeting = (DATA / "meeting.txt").read_text(encoding="utf-8")
    return Story(model, Judge(model, folder / "verdicts.jsonl"), path, meeting, ask_for_real)


def read_the_meeting(story: Story) -> None:
    story.proposals, dropped = read_facts(story.model, story.meeting)
    for proposal in story.proposals:
        options = " or ".join(f"{o.value} ({o.confidence:.0%})" for o in proposal.options)
        print(f"   {_plain(proposal.relation)}: {options}")
    for item in dropped:
        print(f"   Thrown out: {_plain(item.relation)}, because {item.why}.")


def judge_the_recap(story: Story) -> None:
    draft = story.model("recap", recap_prompt(story.meeting))["recap"]
    first = story.judge.review(draft, story.meeting)
    error, unproven = first.proven[0], first.ignored[0]
    print(f'   The recap says:   "{error.draft_quote}"')
    print(f'   The meeting said: "{error.source_quote}"')
    print(f"   Stopped: {error.problem}. The second read was skipped, since this draft had already failed.")
    print(f'   One objection was ignored. It quotes "{unproven.source_quote}", which nobody said.')

    calls_so_far = len(story.model.calls)
    again = story.judge.review(draft, story.meeting)
    new_calls = len(story.model.calls) - calls_so_far
    print(f"   Same draft again: {_verdict(again.passed)}, with {new_calls} model calls.")

    prompt = corrected_recap_prompt(story.meeting, draft, first.reasons)
    corrected = story.model("corrected_recap", prompt)["recap"]
    second = story.judge.review(corrected, story.meeting)
    print(f"   Corrected draft: {_verdict(second.passed)}, after {len(second.calls)} separate reads.")


def ask_a_person(story: Story) -> None:
    for proposal in story.proposals:
        decision = decide(proposal.options)
        if decision.ask:
            choice, by = _question(proposal, decision, story.ask_for_real), "a person"
        else:
            choice, by = decision.options[0], f"confidence rule: {decision.why}"
            print(f"   {_plain(proposal.relation)}: no question needed, {decision.why}.")
        fact = Fact(proposal.subject, proposal.relation, choice.value, MEETING, choice.quote)
        story.approved.append((fact, approve(preview(story.database, fact), by)))


def _question(proposal: Proposal, decision: Decision, ask_for_real: bool) -> Option:
    print(f"   {_plain(proposal.relation)}: stopped to ask, because {decision.why}.")
    for number, option in enumerate(decision.options, start=1):
        print(f'      {number}. {option.value} ({option.confidence:.0%}): "{option.quote}"')
    chosen = decision.options[_reply(len(decision.options), ask_for_real) - 1]
    others = tuple(o.value for o in decision.options if o is not chosen)
    answer = Answer("question-1", proposal.relation, chosen.value, others, by_person=True)
    next_time = adjust(decision.options, [answer], topic=proposal.relation)
    scores = ", ".join(f"{o.value} {o.confidence:.0%}" for o in next_time)
    print(f"      With this answer on file, the same question would start at: {scores}.")
    return chosen


def _reply(highest: int, ask_for_real: bool) -> int:
    if not ask_for_real:
        print("      Answer: 1 (scripted; run with --ask to choose yourself)")
        return 1
    valid = [str(number) for number in range(1, highest + 1)]
    while (reply := input("      Your choice: ").strip()) not in valid:
        print(f"      Please type {' or '.join(valid)}.")
    return int(reply)


def save_and_prove(story: Story) -> None:
    for fact, approval in story.approved:
        receipt = save_fact(story.database, fact, approval)
        print(f"   Saved {_plain(fact.relation)}: {fact.value} ({_score(receipt)})")
    print("   The checks, from the last one saved:")
    _print_checks(receipt.checks)
    connection = database.open_for_reading(story.database)
    try:
        now, before = history(connection, KIOSKS, "annual_fee")
    finally:
        connection.close()
    print(f"   The old fee is kept as history: {before.label} until {before.known_until}, then {now.label}.")


def spoil_the_fee(path: Path, approved: ApprovedSave) -> str:
    carry_out(path, approved)
    connection = database.open_for_writing(path)
    connection.execute("UPDATE fact SET value = '$42,000' WHERE value = '$48,000'")
    connection.close()
    return "Saved!"


def refuse_bad_writes(story: Story) -> None:
    approval = approve(preview(story.database, LATE_RISK), by="a person")

    print("   A tool changes the wording after the person said yes.")
    try:
        save_fact(story.database, replace(LATE_RISK, value="old kiosks can go"), approval)
    except ApprovalVoid as void:
        print(f"   Refused before writing: {void}.")

    def writes_nothing(path: Path, approved: ApprovedSave) -> str:
        return "Saved!"

    for description, tool in (
        ('A tool answers "Saved!" but wrote nothing.', writes_nothing),
        ("A tool saves the fact, and quietly puts the old fee back.", spoil_the_fee),
    ):
        print(f"   {description}")
        try:
            save_fact(story.database, LATE_RISK, approval, write=tool)
        except WriteRefused as refusal:
            print(f"   Refused ({_score(refusal.receipt)}):")
            _print_checks(refusal.receipt.failed)
            print(f"   Undone. All {refusal.rows_restored} rows match the copy taken before the write.")
    _survive_a_crash(story.database)


def _survive_a_crash(path: Path) -> None:
    subprocess.run([sys.executable, str(Path(__file__).with_name("crash.py")), str(path)], check=False)
    connection = connect_read_only(path)  # looks at the file as it is, without the check for a crash
    query = "SELECT value FROM fact WHERE relation = 'annual_fee' AND status = 'current'"
    print("   Another program does the same, and dies before anything is checked.")
    print(f"   The file now holds the wrong fee: {connection.execute(query).fetchone()[0]}.")
    connection.close()
    try:
        database.open_for_reading(path).close()
    except WriteInterrupted as told:
        rows = told.rows_restored
        print(f"   The next one to open it is told. Undone, and all {rows} rows match the copy.")


def _score(receipt: Receipt) -> str:
    passed = sum(check.passed for check in receipt.checks)
    return f"{passed} of {len(receipt.checks)} checks passed"


def _print_checks(checks: Iterable[Check]) -> None:
    for check in checks:
        detail = f" ({check.detail})" if check.detail and not check.passed else ""
        print(f"      {'yes' if check.passed else 'NO':<4}{check.name}{detail}")


def _plain(relation: str) -> str:
    return relation.replace("_", " ")


def _verdict(passed: bool) -> str:
    return "passed" if passed else "still refused"
