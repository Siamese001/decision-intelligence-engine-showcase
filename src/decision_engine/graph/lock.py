"""One writer at a time, across processes.

The lock is an open SQLite transaction on an empty file next to the database. The operating system drops
it when the process ends, however it ends. So a crash cannot leave the lock behind, and a lock that is
held always belongs to a writer that is still alive. The empty file stays; deleting it would let two
writers each lock a file of their own.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class WriterBusy(RuntimeError):
    """Another write is in progress right now."""


@contextmanager
def only_writer(path: Path) -> Iterator[None]:
    """Hold the lock, or raise `WriterBusy` at once instead of waiting."""
    lock = sqlite3.connect(f"{path}.lock", timeout=0, isolation_level=None)
    try:
        try:
            lock.execute("PRAGMA journal_mode = MEMORY")  # otherwise a crash leaves one more file
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            if "locked" not in str(error):
                raise
            raise WriterBusy(f"another writer is busy with {path}") from error
        yield
    finally:
        lock.close()
