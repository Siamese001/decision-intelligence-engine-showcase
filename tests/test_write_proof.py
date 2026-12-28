"""Bad writes are refused, each by the check that exists for it, and undone row for row."""

from __future__ import annotations

import hashlib
import sqlite3

import pytest
from conftest import dump, make_fact, save

from decision_engine.graph import database, proof, undo, writer
from decision_engine.graph.approval import approve
from decision_engine.graph.lock import WriterBusy, only_writer
from decision_engine.graph.proof import RowChange, Snapshot, prove, take_snapshot
from decision_engine.graph.recovery import WriteInterrupted
from decision_engine.graph.writer import WriteRefused, carry_out, write_with_proof

FILE_CHANGED = "the file on disk changed"
IDS_IN_FILE = "the new ids are in the raw bytes of the file"
DATABASE_SOUND = "the database is intact and every link leads somewhere"
VALUES_READ_BACK = "a fresh connection reads back the promised values"
NOTHING_ELSE = "only the promised rows changed"


def also_run(sql):
    """A tool that does the work it was given, and then something nobody asked for."""

    def tool(path, approved):
        carry_out(path, approved)
        connection = sqlite3.connect(path)
        connection.execute(sql)
        connection.commit()
        connection.close()

    return tool


def refusal(path, tool):
    """Save with a bad tool, check that it is refused and undone, and return which checks failed."""
    before = dump(path)
    with pytest.raises(WriteRefused) as error:
        save(path, make_fact(), write=tool)
    assert dump(path) == before
    return [check.name for check in error.value.receipt.failed]


def test_a_good_write_passes_all_five_checks(graph):
    receipt = save(graph, make_fact())
    names = [check.name for check in receipt.checks]
    assert names == [FILE_CHANGED, IDS_IN_FILE, DATABASE_SOUND, VALUES_READ_BACK, NOTHING_ELSE]
    assert receipt.proven


def test_a_tool_that_only_says_it_saved_is_refused(graph):
    failed = refusal(graph, lambda path, approved: "Saved!")
    assert failed == [FILE_CHANGED, IDS_IN_FILE, VALUES_READ_BACK, NOTHING_ELSE]


def test_an_unchanged_file_is_refused_even_if_everything_else_looks_right(graph):
    """For example when the row was already there and the tool takes credit for it."""
    row = RowChange("fact", "fact_new", "added", {"value": "$48,000"})
    before = take_snapshot(graph)
    add = (
        "INSERT INTO fact SELECT 'fact_new', subject, 'has_risk', '$48,000', source_id, quote, "
        "approved_by, 0, status, known_from, NULL, NULL FROM fact LIMIT 1"
    )
    connection = sqlite3.connect(graph)
    connection.execute(add)
    connection.commit()
    connection.close()
    same_file = Snapshot(hashlib.sha256(graph.read_bytes()).hexdigest(), before.rows)
    assert [check.name for check in prove(graph, same_file, [row]).failed] == [FILE_CHANGED]


def test_a_row_that_only_reached_a_side_file_is_refused(graph):
    """SQLite would show the row, and the file did change, but copying the file would lose the row."""
    other_program = sqlite3.connect(graph)

    def leaves_the_row_in_the_side_file(path, approved):
        other_program.execute("PRAGMA journal_mode = WAL")
        other_program.execute("SELECT count(*) FROM fact").fetchone()  # a reader keeps the files from merging
        carry_out(path, approved)

    try:
        assert refusal(graph, leaves_the_row_in_the_side_file) == [IDS_IN_FILE]
    finally:
        other_program.close()


def test_a_link_to_a_missing_source_is_refused(graph):
    values = {
        "fact_id": "fact_new",
        "subject": "kiosk contract",
        "relation": "has_risk",
        "value": "rain",
        "source_id": "no-such-source",
        "quote": "words",
        "approved_by": "a person",
        "one_at_a_time": 0,
        "status": "current",
        "known_from": "2031-04-08",
        "known_until": None,
        "replaced_by": None,
    }

    def insert_without_link_checks(path):
        connection = sqlite3.connect(path)
        marks = ", ".join("?" for _ in values)
        connection.execute(f"INSERT INTO fact ({', '.join(values)}) VALUES ({marks})", tuple(values.values()))
        connection.commit()
        connection.close()

    with pytest.raises(WriteRefused) as error:
        write_with_proof(graph, [RowChange("fact", "fact_new", "added", values)], insert_without_link_checks)
    assert [check.name for check in error.value.receipt.failed] == [DATABASE_SOUND]


def test_a_wrong_value_in_the_right_row_is_refused(graph):
    tool = also_run("UPDATE fact SET value = '$42,000' WHERE value = '$48,000'")
    assert refusal(graph, tool) == [VALUES_READ_BACK]


@pytest.mark.parametrize(
    "extra",
    [
        "UPDATE fact SET value = 'harbour operations' WHERE value = 'ticket office'",
        "DELETE FROM audit WHERE fact_id = (SELECT fact_id FROM fact WHERE value = 'ticket office')",
        "INSERT INTO source VALUES ('surprise', 'meeting', '2031-04-08', 0)",
        "UPDATE fact SET quote = 'other words' WHERE status = 'past'",
        "CREATE TRIGGER surprise AFTER INSERT ON fact BEGIN DELETE FROM audit; END",
    ],
    ids=[
        "changes a neighbour",
        "deletes a row",
        "adds a row",
        "changes more of a promised row",
        "adds a trigger",
    ],
)
def test_anything_beyond_the_promise_is_refused(graph, extra):
    assert refusal(graph, also_run(extra)) == [NOTHING_ELSE]


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_a_write_that_is_cut_off_is_undone(graph, error):
    def half_done(path, approved):
        carry_out(path, approved)
        raise error

    before = dump(graph)
    with pytest.raises(error):
        save(graph, make_fact(), write=half_done)
    assert dump(graph) == before
    save(graph, make_fact())  # and the database is free for the next write


def test_undo_works_when_the_file_is_no_longer_a_database(graph):
    before = dump(graph)
    with pytest.raises(sqlite3.DatabaseError):
        save(graph, make_fact(), write=lambda path, approved: path.write_bytes(b"not a database" * 1000))
    assert dump(graph) == before


def test_an_undo_that_did_not_work_is_reported_until_it_does(graph, monkeypatch):
    before = dump(graph)
    with monkeypatch.context() as broken:
        broken.setattr(undo.Undo, "_write_back", lambda self: None)
        with pytest.raises(undo.UndoFailed):
            save(graph, make_fact(), write=also_run("DELETE FROM audit"))
        with pytest.raises(undo.UndoFailed):
            save(graph, make_fact("has_risk", "rain"))
    with pytest.raises(WriteInterrupted):
        database.open_for_reading(graph)
    assert dump(graph) == before


def test_two_writers_cannot_overlap(graph):
    def writes_again(path, approved):
        save(path, make_fact("has_risk", "rain"))

    with pytest.raises(WriterBusy):
        save(graph, make_fact(), write=writes_again)


def test_no_other_save_can_slip_in_between_the_plan_and_the_write(graph, monkeypatch):
    """It did once: the plan was made before the lock was taken, and two periods overlapped in the end."""
    fact, tried = make_fact(), []
    approval = approve(writer.preview(graph, fact), by="a person")

    def plan_while_another_writer_tries(connection, fact, plan_save=writer.plan_save):
        with pytest.raises(WriterBusy), only_writer(graph):
            pass
        tried.append(fact)
        return plan_save(connection, fact)

    monkeypatch.setattr(writer, "plan_save", plan_while_another_writer_tries)
    assert writer.save_fact(graph, fact, approval).proven and tried


def test_the_database_itself_refuses_two_current_fees(graph):
    second_fee = (
        "INSERT INTO fact SELECT 'fact_new', subject, relation, '$48,000', source_id, quote, approved_by, "
        "one_at_a_time, status, known_from, NULL, NULL FROM fact WHERE relation = 'annual_fee'"
    )
    connection = database.open_for_writing(graph)
    with pytest.raises(sqlite3.IntegrityError, match=r"fact\.subject, fact\.relation"):
        connection.execute(second_fee)
    connection.close()


def test_an_id_across_two_blocks_is_still_found(tmp_path, monkeypatch):
    monkeypatch.setattr(proof, "_BLOCK", 8)
    file = tmp_path / "bytes"
    file.write_bytes(b"......fact_123......")
    assert proof.find_in_file(file, ["fact_123", "fact_999"]) == {"fact_123": 6, "fact_999": None}


def test_a_receipt_with_a_check_missing_proves_nothing(graph):
    receipt = save(graph, make_fact())
    assert receipt.proven
    assert not proof.Receipt(receipt.checks[:4]).proven
