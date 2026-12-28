"""Five checks that a write really happened, and that nothing else did.

An agent that says "saved" may have saved nothing, saved the wrong value, or changed something it never
mentioned. So the writer states in advance which rows it will add or change, and these checks compare
that promise with the file on disk. They do not reuse the writer's connection or trust its return value.
They open the file directly, because `open_for_reading` shows other readers the state before the write.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from decision_engine.graph.rows import Row, RowKey, connect_read_only, read_rows

_BLOCK = 1024 * 1024


@dataclass(frozen=True)
class RowChange:
    """A promise: this row will be "added" or "changed", and these columns will then hold these values."""

    table: str
    row_id: str
    action: str
    values: Row


@dataclass(frozen=True)
class Snapshot:
    """The database at one moment: the file's hash and every row in it."""

    sha256: str
    rows: Mapping[RowKey, Row]


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass(frozen=True)
class Receipt:
    checks: tuple[Check, ...]

    @property
    def proven(self) -> bool:
        return len(self.checks) == 5 and all(check.passed for check in self.checks)

    @property
    def failed(self) -> tuple[Check, ...]:
        return tuple(check for check in self.checks if not check.passed)


def take_snapshot(path: Path) -> Snapshot:
    connection = connect_read_only(path)
    try:
        return Snapshot(hashlib.sha256(path.read_bytes()).hexdigest(), read_rows(connection))
    finally:
        connection.close()


def find_in_file(path: Path, ids: Iterable[str]) -> dict[str, int | None]:
    """The byte position of each id in the file, or None. Reads plain bytes, without SQLite.

    SQLite can keep a committed write in a side file (`-wal`). That file is left out on purpose: until the
    main file holds the row, copying or moving the database would lose it.
    """
    wanted = {text: text.encode("utf-8") for text in ids}
    found: dict[str, int | None] = {text: None for text in wanted}
    overlap = max((len(raw) for raw in wanted.values()), default=1)
    tail, offset = b"", 0
    with path.open("rb") as file:
        while block := file.read(_BLOCK):
            window = tail + block  # keep the end of the last block, or an id across the border is missed
            for text, raw in wanted.items():
                position = window.find(raw)
                if found[text] is None and position != -1:
                    found[text] = offset - len(tail) + position
            tail = window[-overlap:]
            offset += len(block)
    return found


def prove(path: Path, before: Snapshot, promised: Iterable[RowChange]) -> Receipt:
    """Run all five checks, even after one fails, so the receipt shows everything that is wrong."""
    promises = tuple(promised)
    after = take_snapshot(path)
    return Receipt(
        (
            Check("the file on disk changed", before.sha256 != after.sha256),
            _new_ids_are_in_the_file(path, promises),
            _database_is_sound(path),
            _fresh_connection_reads_the_values(path, promises),
            _only_promised_rows_changed(before, after, promises),
        )
    )


def _new_ids_are_in_the_file(path: Path, promises: tuple[RowChange, ...]) -> Check:
    positions = find_in_file(path, [p.row_id for p in promises if p.action == "added"])
    missing = [row_id for row_id, position in positions.items() if position is None]
    passed = bool(positions) and not missing
    return Check("the new ids are in the raw bytes of the file", passed, ", ".join(missing))


def _database_is_sound(path: Path) -> Check:
    connection = connect_read_only(path)
    try:
        state = str(connection.execute("PRAGMA integrity_check").fetchone()[0])
        broken_links = connection.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        connection.close()
    if broken_links:
        state = f"{len(broken_links)} broken links between tables"
    return Check("the database is intact and every link leads somewhere", state == "ok", state)


def _fresh_connection_reads_the_values(path: Path, promises: tuple[RowChange, ...]) -> Check:
    connection = connect_read_only(path)
    try:
        wrong = [_label(p.table, p.row_id) for p in promises if not _holds(connection, p)]
    finally:
        connection.close()
    passed = bool(promises) and not wrong
    return Check("a fresh connection reads back the promised values", passed, ", ".join(wrong))


def _label(table: str, row_id: str) -> str:
    return row_id if row_id.startswith(table) else f"{table} {row_id}"


def _holds(connection: sqlite3.Connection, promise: RowChange) -> bool:
    table, columns = promise.table, list(promise.values)
    query = f"SELECT {', '.join(columns)} FROM {table} WHERE {table}_id = ?"
    row = connection.execute(query, (promise.row_id,)).fetchone()
    return row is not None and dict(zip(columns, row)) == dict(promise.values)


def _only_promised_rows_changed(before: Snapshot, after: Snapshot, promises: tuple[RowChange, ...]) -> Check:
    promised = {(p.table, p.row_id): p for p in promises}
    surprises = []
    for key in sorted(before.rows.keys() | after.rows.keys() | promised.keys()):
        problem = _surprise(before.rows.get(key), after.rows.get(key), promised.get(key))
        if problem:
            surprises.append(f"{_label(*key)} {problem}")
    return Check("only the promised rows changed", not surprises, "; ".join(surprises))


def _surprise(old: Row | None, new: Row | None, promise: RowChange | None) -> str:
    """What happened to this row that nobody announced, or was announced and did not happen."""
    if old == new:
        return f"was not {promise.action}" if promise else ""
    action = "added" if old is None else "deleted" if new is None else "changed"
    if promise is None or promise.action != action:
        return f"was {action}"
    if action == "changed":
        also = sorted(name for name in new if new[name] != old[name] and name not in promise.values)
        return f"was also changed in {', '.join(also)}" if also else ""
    return ""
