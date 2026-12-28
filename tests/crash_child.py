"""A writer that is killed at a chosen moment. `test_crash.py` starts it as a process of its own.

SIGKILL cannot be caught: no `finally`, no clean-up, nothing after it runs. Like a crash.
"""

from __future__ import annotations

import os
import signal
import sqlite3
import sys
import time
from pathlib import Path

from conftest import make_fact, save

from decision_engine.graph import database, undo
from decision_engine.graph.rows import connect_read_only
from decision_engine.graph.undo import Undo
from decision_engine.graph.writer import carry_out


def die(*_: object) -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def wrong_fee(path: Path, approved) -> None:
    carry_out(path, approved)
    connection = sqlite3.connect(path)
    connection.execute("UPDATE fact SET value = '$42,000' WHERE value = '$48,000'")
    connection.commit()
    connection.close()


def wrong_fee_then_die(path: Path, approved) -> None:
    wrong_fee(path, approved)
    die()


def wreck_the_file(path: Path, approved) -> None:
    path.write_bytes(b"not a database" * 1000)


def wait_in_the_middle(path: Path, approved) -> None:
    wrong_fee(path, approved)
    print("ready", flush=True)
    time.sleep(600)


def copy_one_page_then_die(source: sqlite3.Connection, target_path: Path) -> None:
    source.backup(sqlite3.connect(target_path), pages=1, progress=die)


def die_half_way_back(self: Undo) -> None:
    copy_one_page_then_die(connect_read_only(self.copy, finished_copy=True), self._path)


def die_once_the_file_is_gone(self: Undo, write_back=Undo._write_back) -> None:
    if not self._path.exists():
        die()
    write_back(self)


def save_then_die_at_the_next_deletion(path: Path, approved, unlink=Path.unlink) -> None:
    carry_out(path, approved)
    Path.unlink = lambda file: (unlink(file), die())


def main(path: Path, moment: str) -> None:
    write = carry_out
    if moment == "while the copy is made":
        undo._copy_database = copy_one_page_then_die
    elif moment == "before the write":
        write = die
    elif moment == "after the write, before the checks":
        write = wrong_fee_then_die
    elif moment == "during the undo":
        write, Undo._write_back = wrong_fee, die_half_way_back
    elif moment == "during the undo of a wrecked file":
        write, Undo._write_back = wreck_the_file, die_once_the_file_is_gone
    elif moment == "after the checks, before the clean-up":
        Undo.finish = die
    elif moment == "during the clean-up":
        write = save_then_die_at_the_next_deletion
    elif moment == "never, it waits":
        write = wait_in_the_middle
    elif moment == "during the recovery":
        Undo._write_back = die_half_way_back
        database.open_for_reading(path)
    save(path, make_fact(), write)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
