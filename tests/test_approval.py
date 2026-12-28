"""A yes counts for one exact change. Anything else needs a new yes."""

from __future__ import annotations

from dataclasses import replace

import pytest
from conftest import MEETING, dump, make_fact, save

from decision_engine.graph.approval import Approval, ApprovalVoid, approve
from decision_engine.graph.facts import Source
from decision_engine.graph.writer import preview, save_fact


def refused_without_writing(path, fact, approval):
    before = dump(path)
    with pytest.raises(ApprovalVoid):
        save_fact(path, fact, approval)
    assert dump(path) == before


@pytest.mark.parametrize(
    "edit",
    [
        {"value": "$42,000"},
        {"relation": "looked_after_by"},
        {"subject": "cafe contract"},
        {"quote": "the words it rests on."},
        {"source": replace(MEETING, stated_on="2031-05-01")},
        {"source": Source("meeting-2", "meeting", MEETING.stated_on)},
    ],
    ids=["value", "relation", "subject", "quote", "date of the source", "source"],
)
def test_any_edit_after_the_yes_voids_it(graph, edit):
    fact = make_fact()
    approval = approve(preview(graph, fact), by="a person")
    refused_without_writing(graph, replace(fact, **edit), approval)
    assert save_fact(graph, fact, approval).proven  # the approved version itself is still fine


def test_a_yes_is_void_once_it_would_replace_something_else(graph):
    """Approved as "$42,000 becomes $48,000". By the time of the write, the current fee is another one."""
    fact = make_fact(source=Source("contract-2031", "contract", "2031-05-01", signed=True))
    approval = approve(preview(graph, fact), by="a person")
    save(graph, make_fact(value="$48,000", source=MEETING))
    refused_without_writing(graph, fact, approval)


def test_saving_another_fact_from_the_same_meeting_does_not_void_a_yes(graph):
    fee, risk = make_fact(), make_fact("has_risk", "rain")
    approvals = [approve(preview(graph, fact), by="a person") for fact in (fee, risk)]
    for fact, approval in zip((fee, risk), approvals):
        assert save_fact(graph, fact, approval).proven


def test_an_approval_needs_somebody_who_gave_it(graph):
    refused_without_writing(graph, make_fact(), approve(preview(graph, make_fact()), by=" "))


def test_an_approval_without_a_real_fingerprint_is_void(graph):
    refused_without_writing(graph, make_fact(), Approval("a person", "yes to everything"))


def test_the_audit_row_keeps_what_was_approved(graph):
    approval = approve(preview(graph, make_fact()), by="a person")
    save_fact(graph, make_fact(), approval)
    assert any(approval.change in line and "audit" in line for line in dump(graph))
