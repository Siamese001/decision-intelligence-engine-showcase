"""Keeps a full copy of the database on disk during a write, so the write can be taken back completely.

Two files sit next to the database while a write is under way:

    <database>.before    the whole database as it was
    <database>.pending   what is being written, and the hash of that copy

The second one is the switch. It appears only once the copy is complete, and the write counts only from
the moment it is gone. If the process dies in between, `recovery.py` finds it and undoes the write.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import shutil
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from decision_engine.graph.rows import connect_read_only, rows_in


class UndoFailed(RuntimeError):
    """The database could not be put back. The copy is left where it is; a person has to look at it."""


@dataclass(frozen=True)
class PendingWrite:
    """The small record of a write that is under way."""

    change: tuple[str, ...]
    started_at: str
    copy_sha256: str


class Undo:
    """Call `prepare` before a write, then either `finish` or `restore`. Only for the holder of the lock."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self.copy = Path(f"{path}.before")
        self._record = Path(f"{path}.pending")

    def is_pending(self) -> bool:
        return self._record.exists()

    def pending(self) -> PendingWrite:
        try:
            fields = json.loads(self._record.read_text(encoding="utf-8"))
            return PendingWrite(tuple(fields["change"]), fields["started_at"], fields["copy_sha256"])
        except (ValueError, KeyError, TypeError) as error:
            raise UndoFailed(f"{self._record} cannot be read, so nothing was restored") from error

    def prepare(self, change: Sequence[str]) -> None:
        """Put the copy safely on disk, then the record. Until both are there, nothing may be written."""
        part = _unfinished(self.copy)
        part.unlink(missing_ok=True)
        part.touch()
        shutil.copymode(self._path, part)  # the copy must not be easier to read than the database
        source = connect_read_only(self._path)
        _copy_database(source, part)  # SQLite's own backup, so rows still in a side file are included
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        record = PendingWrite(tuple(change), now, _sha256(part))
        _put_in_place(part, self.copy)
        part = _unfinished(self._record)
        part.write_text(json.dumps(asdict(record)), encoding="utf-8")
        _put_in_place(part, self._record)

    def finish(self) -> None:
        """The write is proven or undone. Removing the record comes first, because that settles it."""
        self._record.unlink()
        _flush_folder(self._path.parent)
        self.copy.unlink()

    def restore(self) -> int:
        """Put every row back, compare each one with the copy, and return how many were compared."""
        if not self.copy.is_file() or _sha256(self.copy) != self.pending().copy_sha256:
            raise UndoFailed(f"{self.copy} is damaged or missing, so nothing was restored")
        try:
            self._write_back()
            restored = rows_in(self._path)
        except sqlite3.DatabaseError:  # the bad write left something that is no longer a database
            self._replace_file()
            restored = rows_in(self._path)
        if restored != rows_in(self.copy, finished_copy=True):
            raise UndoFailed(f"{self._path} differs from the copy taken before the write")
        self.finish()
        return sum(1 for table, _ in restored if table != "sqlite_master")

    def _write_back(self) -> None:
        _copy_database(connect_read_only(self.copy, finished_copy=True), self._path)

    def _replace_file(self) -> None:
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(f"{self._path}{suffix}").unlink(missing_ok=True)
        self._write_back()


def _copy_database(source: sqlite3.Connection, target_path: Path) -> None:
    target = sqlite3.connect(str(target_path))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _unfinished(path: Path) -> Path:
    return Path(f"{path}.part")


def _put_in_place(part: Path, final: Path) -> None:
    """Flush, then rename. Whoever looks finds the whole file or no file, never half of it."""
    with part.open("rb+") as file:
        os.fsync(file.fileno())
    os.replace(part, final)
    _flush_folder(final.parent)


def _flush_folder(folder: Path) -> None:
    if os.name != "posix":
        return  # Windows cannot flush a folder
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
