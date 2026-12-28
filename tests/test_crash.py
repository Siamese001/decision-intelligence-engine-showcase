"""A writer that dies leaves nothing half done, whatever the moment, and the next one is told about it."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import dump, make_fact, save

from decision_engine.graph import database
from decision_engine.graph.lock import WriterBusy
from decision_engine.graph.recovery import WriteInterrupted
from decision_engine.graph.undo import UndoFailed
from decision_engine.graph.writer import write_with_proof

TESTS = Path(__file__).parent
pytestmark = pytest.mark.skipif(os.name != "posix", reason="SIGKILL exists on macOS and Linux only")


def start(path: Path, moment: str) -> subprocess.Popen:
    environment = {**os.environ, "PYTHONPATH": os.pathsep.join([str(TESTS.parent / "src"), str(TESTS)])}
    command = [sys.executable, str(TESTS / "crash_child.py"), str(path), moment]
    return subprocess.Popen(command, env=environment, stdout=subprocess.PIPE, text=True)


def crash(path: Path, moment: str) -> None:
    child = start(path, moment)
    child.communicate(timeout=120)
    assert child.returncode == -signal.SIGKILL  # it was really killed, and did not end by itself


def side_file(path: Path, ending: str) -> Path:
    return Path(f"{path}{ending}")


def files_left(path: Path) -> set[str]:
    return {file.name[len(path.name) :] for file in path.parent.glob(f"{path.name}*")}


@pytest.mark.parametrize(
    "moment",
    [
        "before the write",
        "after the write, before the checks",
        "during the undo",
        "during the undo of a wrecked file",
        "after the checks, before the clean-up",
    ],
)
def test_a_write_that_was_cut_off_is_undone_and_reported(graph, moment):
    before = dump(graph)
    crash(graph, moment)
    with pytest.raises(WriteInterrupted) as told:
        database.open_for_reading(graph)
    assert dump(graph) == before
    assert told.value.rows_restored == 5  # one source, two facts, two audit rows
    assert f"fact {make_fact().fact_id} added" in str(told.value)
    assert files_left(graph) == {"", ".lock"}
    assert save(graph, make_fact()).proven  # told once, and then everything works again


@pytest.mark.parametrize(
    "use",
    [database.open_for_writing, lambda path: write_with_proof(path, [], lambda _: None)],
    ids=["opening to write", "a write that was already on its way"],
)
def test_the_next_writer_is_told_too(graph, use):
    """The second one matters most: a new copy, taken now, would replace the only good one."""
    before = dump(graph)
    crash(graph, "after the write, before the checks")
    with pytest.raises(WriteInterrupted):
        use(graph)
    assert dump(graph) == before


def test_a_crash_while_the_copy_is_made_changes_nothing(graph):
    before = dump(graph)
    crash(graph, "while the copy is made")
    assert not side_file(graph, ".pending").exists()
    database.open_for_reading(graph).close()
    assert dump(graph) == before
    assert save(graph, make_fact()).proven
    assert files_left(graph) == {"", ".lock"}


def test_a_proven_write_stays_when_only_the_clean_up_was_cut_off(graph):
    crash(graph, "during the clean-up")
    database.open_for_reading(graph).close()
    assert any("$48,000" in line for line in dump(graph))


def test_a_recovery_that_is_cut_off_is_done_again(graph):
    before = dump(graph)
    crash(graph, "after the write, before the checks")
    crash(graph, "during the recovery")
    with pytest.raises(WriteInterrupted):
        database.open_for_reading(graph)
    assert dump(graph) == before


def test_a_writer_that_is_still_alive_is_left_alone(graph):
    before = dump(graph)
    child = start(graph, "never, it waits")
    try:
        assert child.stdout.readline() == "ready\n"
        assert dump(graph) != before
        assert values_read_from(graph) == {"$42,000", "ticket office"}  # a reader gets the last proven state
        assert dump(graph) != before  # and nothing was undone under the hands of the other process
        with pytest.raises(WriterBusy):
            save(graph, make_fact("has_risk", "rain"))
    finally:
        child.kill()
        child.communicate()
    with pytest.raises(WriteInterrupted):
        database.open_for_reading(graph)
    assert dump(graph) == before


def values_read_from(path: Path) -> set[str]:
    connection = database.open_for_reading(path)
    try:
        assert connection.execute("SELECT count(*) FROM fact").fetchone() == (2,)
        return {value for (value,) in connection.execute("SELECT value FROM fact")}
    finally:
        connection.close()


def cut_in_half(path: Path) -> None:
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])


def change_one_byte(path: Path) -> None:
    content = bytearray(path.read_bytes())
    content[-1] ^= 1
    path.write_bytes(bytes(content))


@pytest.mark.parametrize(
    "ending, damage",
    [
        (".before", cut_in_half),
        (".before", change_one_byte),
        (".before", Path.unlink),
        (".pending", cut_in_half),
    ],
    ids=["half a copy", "one changed byte", "no copy", "half a record"],
)
def test_a_damaged_copy_is_refused_and_everything_stays_for_a_person(graph, ending, damage):
    crash(graph, "after the write, before the checks")
    damage(side_file(graph, ending))
    untouched = graph.read_bytes(), files_left(graph)
    for _ in range(2):  # it does not give up its refusal the second time
        with pytest.raises(UndoFailed, match="nothing was restored"):
            database.open_for_reading(graph)
    assert (graph.read_bytes(), files_left(graph)) == untouched


def test_the_copy_is_not_easier_to_read_than_the_database(graph):
    graph.chmod(0o600)
    crash(graph, "before the write")
    assert side_file(graph, ".before").stat().st_mode & 0o777 == 0o600
