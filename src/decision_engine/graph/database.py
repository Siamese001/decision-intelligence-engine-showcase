"""The tables, and the two ways to open them: to write, or strictly to read.

Both first look for a write that was cut off by a crash. See `recovery.py` for what happens then.
"""

from __future__ import annotations

import sqlite3
from contextlib import suppress
from pathlib import Path

from decision_engine.graph.recovery import check_for_interrupted_write
from decision_engine.graph.rows import connect_read_only
from decision_engine.graph.undo import Undo

_TABLES = """
CREATE TABLE source (
    source_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('contract', 'meeting')),
    stated_on TEXT NOT NULL,
    signed INTEGER NOT NULL
);
CREATE TABLE fact (
    fact_id TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    relation TEXT NOT NULL,
    value TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES source,
    quote TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    one_at_a_time INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('current', 'past', 'never in force')),
    known_from TEXT CHECK ((known_from IS NULL) = (status = 'never in force')),
    known_until TEXT CHECK ((known_until IS NOT NULL) = (status = 'past')),
    replaced_by TEXT REFERENCES fact DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE audit (
    audit_id TEXT PRIMARY KEY,
    fact_id TEXT NOT NULL REFERENCES fact,
    action TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    approved_change TEXT NOT NULL,
    written_at TEXT NOT NULL
);
-- The database itself refuses two current values where only one makes sense.
CREATE UNIQUE INDEX one_current_value ON fact (subject, relation)
    WHERE status = 'current' AND one_at_a_time = 1;
"""


def create(path: Path) -> None:
    """Create an empty database. Fails if the tables are already there."""
    connection = open_for_writing(path)
    try:
        connection.executescript(_TABLES)
    finally:
        connection.close()


def open_for_writing(path: Path) -> sqlite3.Connection:
    """Transactions are started and committed by hand, so nothing is written half way by accident."""
    check_for_interrupted_write(path)
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def open_for_reading(path: Path) -> sqlite3.Connection:
    """SQLite itself blocks any write on this connection.

    While a write is under way this opens the copy from before it, so nobody reads a value that is not
    proven yet. A connection that was already open when the write began is not protected.
    """
    if check_for_interrupted_write(path):
        with suppress(sqlite3.OperationalError):  # the copy is gone if the write has just ended
            return connect_read_only(Undo(path).copy, finished_copy=True)
    return connect_read_only(path)
