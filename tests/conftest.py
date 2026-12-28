"""Shared set-up. Every test works on its own temporary database."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from decision_engine.graph import database
from decision_engine.graph.approval import approve
from decision_engine.graph.facts import Fact, Source
from decision_engine.graph.proof import Receipt
from decision_engine.graph.writer import preview, save_fact

SIGNED_2030 = Source("contract-2030", "contract", "2030-05-01", signed=True)
MEETING = Source("meeting-1", "meeting", "2031-04-08")


def make_fact(relation="annual_fee", value="$48,000", source=MEETING) -> Fact:
    return Fact("kiosk contract", relation, value, source, "the words it rests on")


def save(path: Path, fact: Fact, write=None) -> Receipt:
    """Get a yes for exactly this change and save it straight away."""
    return save_fact(path, fact, approve(preview(path, fact), by="a person"), write)


def dump(path: Path) -> list[str]:
    """The whole database as SQL text. Independent of the code under test, which has its own row reader."""
    connection = sqlite3.connect(path)
    try:
        return list(connection.iterdump())
    finally:
        connection.close()


@pytest.fixture
def graph(tmp_path: Path) -> Path:
    """A database that already holds the old contract's fee and owner."""
    path = tmp_path / "facts.sqlite"
    database.create(path)
    save(path, make_fact(value="$42,000", source=SIGNED_2030))
    save(path, make_fact("looked_after_by", "ticket office", SIGNED_2030))
    return path
