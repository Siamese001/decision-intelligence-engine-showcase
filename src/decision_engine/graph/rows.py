"""Reads a whole database as plain data, so that two moments can be compared row by row."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from pathlib import Path

Row = Mapping[str, object]
RowKey = tuple[str, str]  # (table, primary key); the key is the first column, named <table>_id


def connect_read_only(path: Path, *, finished_copy: bool = False) -> sqlite3.Connection:
    """SQLite itself blocks any write. A finished copy never changes, so it needs no locks or side files."""
    options = "?mode=ro&immutable=1" if finished_copy else "?mode=ro"
    return sqlite3.connect(path.resolve().as_uri() + options, uri=True)


def read_rows(connection: sqlite3.Connection) -> dict[RowKey, Row]:
    """Every row of every table. The table definitions count as rows too, so a new trigger is noticed.

    Reading everything is fine at this size. A large graph needs row counts or change tracking instead.
    """
    rows: dict[RowKey, Row] = {}
    for table in ("sqlite_master", *_table_names(connection)):
        cursor = connection.execute(f'SELECT * FROM "{table}"')
        columns = [column[0] for column in cursor.description]
        id_column = 1 if table == "sqlite_master" else 0
        for values in cursor:
            row = dict(zip(columns, values))
            row.pop("rootpage", None)  # where SQLite stores a table; not part of its meaning
            rows[(table, str(values[id_column]))] = row
    return rows


def rows_in(path: Path, *, finished_copy: bool = False) -> dict[RowKey, Row]:
    connection = connect_read_only(path, finished_copy=finished_copy)
    try:
        return read_rows(connection)
    finally:
        connection.close()


def _table_names(connection: sqlite3.Connection) -> list[str]:
    query = "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    return [name for (name,) in connection.execute(query)]
