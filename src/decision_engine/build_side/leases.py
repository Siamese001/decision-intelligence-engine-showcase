"""File leases: one branch at a time may change a file that many others depend on.

An agent takes a lease before it edits, for all its files or for none. Half a set of leases would let two
agents wait for each other forever. A lease runs out by itself, so an agent that crashed blocks nobody for
long. It is a sign on the door, not a lock: git still lets anybody edit, so the merge plan checks again.
"""

from __future__ import annotations

import posixpath
import sqlite3
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

MINUTES = 15.0


class LeaseRefused(RuntimeError):
    """Another branch holds at least one of the files. Nothing was leased."""


class FileLeases:
    """Kept in a small database outside the working folders, where every agent can see it.

    `BEGIN IMMEDIATE` lets one agent at a time look and take, so two cannot both find a file free.
    """

    def __init__(self, path: Path, clock: Callable[[], float] = time.time) -> None:
        self._path = path
        self._clock = clock
        with self._only_one() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS lease "
                "(file TEXT PRIMARY KEY, branch TEXT NOT NULL, until REAL NOT NULL)"
            )

    def take(self, branch: str, files: Iterable[str], minutes: float = MINUTES) -> None:
        """Lease all `files` or raise. Taking a lease the branch already holds renews it."""
        if not branch.strip() or not minutes > 0:
            raise ValueError("a lease needs a branch and a time above zero")
        wanted = sorted({_plain(file) for file in files})
        with self._only_one() as connection:
            taken = self._holders(connection, branch, wanted)
            if taken:
                raise LeaseRefused("; ".join(f"{file} is held by {holder}" for file, holder in taken.items()))
            until = self._clock() + minutes * 60
            connection.executemany(
                "INSERT OR REPLACE INTO lease VALUES (?, ?, ?)", [(file, branch, until) for file in wanted]
            )

    def give_back(self, branch: str) -> None:
        with self._only_one() as connection:
            connection.execute("DELETE FROM lease WHERE branch = ?", (branch,))

    def held_by_others(self, branch: str, files: Iterable[str]) -> dict[str, str]:
        """Which of `files` another branch holds right now, and who that is."""
        with self._only_one() as connection:
            return self._holders(connection, branch, sorted({_plain(file) for file in files}))

    def _holders(self, connection: sqlite3.Connection, branch: str, files: Iterable[str]) -> dict[str, str]:
        rows = connection.execute(
            "SELECT file, branch FROM lease WHERE branch <> ? AND until > ?", (branch, self._clock())
        )
        holders = dict(rows.fetchall())
        return {file: holders[file] for file in files if file in holders}

    @contextmanager
    def _only_one(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self._path, isolation_level=None, timeout=10)
        try:
            connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.execute("COMMIT")
        finally:
            connection.close()  # without the commit above, closing undoes everything


def _plain(file: str) -> str:
    """One spelling per file, or "./a.py" and "a.py" could be leased by two branches."""
    path = posixpath.normpath(file.replace("\\", "/"))
    if path.startswith(("/", "../")) or path in (".", ".."):
        raise ValueError(f"'{file}' is not a file inside the repository")
    return path
