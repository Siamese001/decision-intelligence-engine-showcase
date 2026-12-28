"""Facts check themselves, and old values are kept."""

from __future__ import annotations

import shutil

import pytest
from conftest import SIGNED_2030, make_fact, save

from decision_engine.graph import database
from decision_engine.graph.approval import ApprovedSave, approve
from decision_engine.graph.facts import Fact, InvalidFact, Source
from decision_engine.graph.versions import history
from decision_engine.graph.writer import carry_out, preview


def versions(path, relation="annual_fee"):
    connection = database.open_for_reading(path)
    try:
        return [
            (v.value, v.status, v.known_from, v.known_until)
            for v in history(connection, "kiosk contract", relation)
        ]
    finally:
        connection.close()


def labels(path):
    connection = database.open_for_reading(path)
    try:
        return [version.label for version in history(connection, "kiosk contract", "annual_fee")]
    finally:
        connection.close()


@pytest.mark.parametrize(
    "relation, value",
    [
        ("annual_fee", "about fifty"),
        ("starts_on", "1 May 2031"),
        ("starts_on", "2031-02-" + "30"),
        ("looked_after_by", "  "),
        ("favourite_colour", "blue"),
    ],
)
def test_a_value_of_the_wrong_type_is_refused(relation, value):
    with pytest.raises(InvalidFact):
        make_fact(relation, value)


def test_a_fact_needs_a_quote():
    with pytest.raises(InvalidFact):
        Fact("kiosk contract", "annual_fee", "$48,000", SIGNED_2030, quote=" ")


def test_a_new_value_closes_the_old_one_and_keeps_it(graph):
    save(graph, make_fact(value="$48,000"))
    assert versions(graph) == [
        ("$48,000", "current", "2031-04-08", None),
        ("$42,000", "past", "2030-05-01", "2031-04-08"),
    ]


SIGNED = Source("contract-april", "contract", "2031-04-08", signed=True)
MEETING_IN_MAY = Source("meeting-may", "meeting", "2031-05-01")
SIGNED_IN_MAY = Source("contract-may", "contract", "2031-05-01", signed=True)
EARLY_DRAFT = Source("draft-early", "contract", "2030-05-01")
LATE_DRAFT = Source("draft-late", "contract", "2031-06-" + "01")


def every_history(path, sources, so_far=()):
    """Save the sources in every possible order. Yields each set of sources with the history it led to."""
    for source in sources:
        if source in so_far:
            continue
        arrived = (*so_far, source)
        copy = path.with_name("-".join(s.source_id for s in arrived))
        shutil.copyfile(path, copy)
        plan = preview(copy, make_fact("looked_after_by", source.source_id, source))
        carry_out(copy, ApprovedSave(plan, approve(plan, by="a person")))  # the proof has its own tests
        yield frozenset(arrived), tuple(versions(copy, "looked_after_by"))
        if len(arrived) < 4:
            yield from every_history(copy, sources, arrived)


def test_in_any_order_one_value_is_current_and_no_periods_overlap(tmp_path):
    """All 205 ways in which one to four of these five sources can arrive."""
    empty = tmp_path / "empty"
    database.create(empty)
    seen = {}
    five = (SIGNED, MEETING_IN_MAY, SIGNED_IN_MAY, EARLY_DRAFT, LATE_DRAFT)
    for sources, found in every_history(empty, five):
        assert seen.setdefault(sources, found) == found  # the order of arrival changed nothing
        assert [status for _, status, *_ in found].count("current") == 1
        in_force = [version for version in found if version[1] != "never in force"]
        for newer, older in zip(in_force, in_force[1:]):
            assert older[2] <= older[3] == newer[2]  # each period ends exactly where the next one begins
        only_drafts = all(source.is_draft for source in sources)
        assert found[0][0].startswith("draft") is only_drafts  # the current value comes first
        assert all(version[2:] == (None, None) for version in found if version not in in_force)
        assert len(in_force) == (1 if only_drafts else sum(not source.is_draft for source in sources))
    assert len(seen) == 30


def test_a_draft_is_shown_as_unsigned_and_loses_its_period_once_something_outranks_it(tmp_path):
    path = tmp_path / "facts.sqlite"
    database.create(path)
    save(path, make_fact(value="$42,000", source=EARLY_DRAFT))
    assert versions(path) == [("$42,000", "current", "2030-05-01", None)]
    assert labels(path) == ["$42,000 (unsigned draft)"]
    save(path, make_fact(value="$48,000", source=SIGNED))
    save(path, make_fact(value="$42,000", source=LATE_DRAFT))
    assert versions(path) == [
        ("$48,000", "current", "2031-04-08", None),
        ("$42,000", "never in force", None, None),
        ("$42,000", "never in force", None, None),
    ]
    assert labels(path) == ["$48,000", "$42,000 (unsigned draft)", "$42,000 (unsigned draft)"]


@pytest.mark.parametrize("date", ["someday", "", "8 April 2031", "2031-02-" + "30"])
def test_a_source_needs_a_real_date(date):
    """Dates decide which version is current. "someday" sorts after every real one."""
    with pytest.raises(InvalidFact, match="needs a YYYY-MM-DD date"):
        Source("meeting", "meeting", date)


def test_a_value_that_arrives_late_gets_its_place_in_the_middle(graph):
    """Before, the fee of 2030 counted as in force until the meeting of May, over a contract of April."""
    save(graph, make_fact(value="$48,000", source=MEETING_IN_MAY))
    save(graph, make_fact(value="$42,000", source=SIGNED))
    assert versions(graph) == [
        ("$48,000", "current", "2031-05-01", None),
        ("$42,000", "past", "2031-04-08", "2031-05-01"),
        ("$42,000", "past", "2030-05-01", "2031-04-08"),
    ]


def test_a_correction_from_the_same_source_replaces_what_it_corrects(graph):
    save(graph, make_fact(value="$42,000"))
    save(graph, make_fact(value="$48,000"))
    save(graph, make_fact(value="$42,000", source=Source("draft", "contract", "2031-05-01")))
    assert [value for value, status, *_ in versions(graph) if status == "current"] == ["$48,000"]


def test_risks_add_up_instead_of_replacing_each_other(graph):
    save(graph, make_fact("has_risk", "untested card readers"))
    save(graph, make_fact("has_risk", "slippery piers"))
    assert {status for _, status, *_ in versions(graph, "has_risk")} == {"current"}


def test_an_unsigned_draft_that_arrives_late_does_not_replace_the_signed_contract(graph):
    draft = Source("draft-found-later", "contract", "2031-04-08", signed=False)
    save(graph, make_fact(value="$48,000", source=draft))
    assert [(value, status) for value, status, *_ in versions(graph)] == [
        ("$42,000", "current"),
        ("$48,000", "never in force"),
    ]


def test_an_older_document_loaded_after_the_meeting_does_not_bring_the_old_fee_back(graph):
    save(graph, make_fact(value="$48,000"))
    save(
        graph, make_fact(value="$42,000", source=Source("copy-of-2030", "contract", "2030-05-01", True))
    )
    assert versions(graph)[0] == ("$48,000", "current", "2031-04-08", None)


def test_the_later_of_two_signed_contracts_wins(graph):
    renewal = Source("contract-2031", "contract", "2031-05-01", signed=True)
    save(graph, make_fact(value="$48,000", source=renewal))
    assert versions(graph)[0][:2] == ("$48,000", "current")


def test_the_same_fact_cannot_be_saved_twice(graph):
    with pytest.raises(InvalidFact, match="already saved"):
        save(graph, make_fact(value="$42,000", source=SIGNED_2030))


def test_a_known_source_cannot_come_back_with_other_details(graph):
    with pytest.raises(InvalidFact, match="other details"):
        save(graph, make_fact(source=Source("contract-2030", "contract", "2031-05-01", signed=True)))
