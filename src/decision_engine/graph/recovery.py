"""Notices a write that was cut off by a crash, undoes it, and says so.

Nobody was told that such a write succeeded, so taking it back is always the honest outcome, even if the
process died one moment before it would have reported success.
"""

from __future__ import annotations

from pathlib import Path

from decision_engine.graph.lock import WriterBusy, only_writer
from decision_engine.graph.undo import PendingWrite, Undo


class WriteInterrupted(RuntimeError):
    """An earlier write was cut off and has been undone. The database is fine; repeat your call.

    This is an error and not a log line, because whoever started that write may think it was saved.
    """

    def __init__(self, write: PendingWrite, rows_restored: int) -> None:
        super().__init__(
            f"a write that began at {write.started_at} was cut off ({', '.join(write.change)}). It has been "
            f"undone: all {rows_restored} rows match the copy taken before it. Please repeat your call"
        )
        self.write = write
        self.rows_restored = rows_restored


def check_for_interrupted_write(path: Path) -> bool:
    """Called each time a database is opened. True means that a write is under way by a living writer."""
    if not Undo(path).is_pending():
        return False
    try:
        with only_writer(path):
            undo_interrupted_write(path)
    except WriterBusy:
        return True
    return False


def undo_interrupted_write(path: Path) -> None:
    """For the holder of the lock. Raises `WriteInterrupted` if there was something to undo."""
    undo = Undo(path)
    if undo.is_pending():
        write = undo.pending()
        raise WriteInterrupted(write, undo.restore())
