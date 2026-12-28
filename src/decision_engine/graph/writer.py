"""The way facts get into the database: approve, promise, write, prove. If the proof fails, undo.

The function that writes is never asked whether it worked. Only the file on disk is.
"""

from __future__ import annotations

import datetime
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import Callable

from decision_engine.graph.approval import Approval, ApprovedSave
from decision_engine.graph.database import open_for_reading, open_for_writing
from decision_engine.graph.facts import RELATIONS, Fact, Source
from decision_engine.graph.lock import only_writer
from decision_engine.graph.proof import Receipt, RowChange, prove, take_snapshot
from decision_engine.graph.recovery import undo_interrupted_write
from decision_engine.graph.rows import Row
from decision_engine.graph.undo import Undo
from decision_engine.graph.versions import SavePlan, plan_save


class WriteRefused(RuntimeError):
    """The write was not proven. Everything it did has been undone."""

    def __init__(self, receipt: Receipt, rows_restored: int) -> None:
        super().__init__("; ".join(f"{c.name}: no ({c.detail})" for c in receipt.failed))
        self.receipt = receipt
        self.rows_restored = rows_restored


def preview(path: Path, fact: Fact) -> SavePlan:
    """What saving this fact would do right now. This is what gets approved."""
    connection = open_for_reading(path)
    try:
        return plan_save(connection, fact)
    finally:
        connection.close()


def save_fact(
    path: Path, fact: Fact, approval: Approval, write: Callable[[Path, ApprovedSave], object] | None = None
) -> Receipt:
    """Save an approved fact, close the value it replaces, and return the proof.

    The plan is made again here, from the database as it is now, and has to match the approval. That
    happens under the lock: a save that slips in after the plan would make it wrong, and the checks would
    not notice, because they compare the file with the plan.

    `write` lets another tool do the writing, such as one an agent wrote. It is held to the same promise.
    """
    write = write or carry_out
    with only_writer(path):
        undo_interrupted_write(path)
        save = ApprovedSave(preview(path, fact), approval)
        return _write_and_prove(path, promised_changes(save), lambda target: write(target, save))


def write_with_proof(path: Path, promised: Sequence[RowChange], write: Callable[[Path], object]) -> Receipt:
    """Run `write`, then compare the file with the promise. Raises `WriteRefused` after undoing."""
    with only_writer(path):
        undo_interrupted_write(path)
        return _write_and_prove(path, promised, write)


def _write_and_prove(path: Path, promised: Sequence[RowChange], write: Callable[[Path], object]) -> Receipt:
    """For the holder of the lock. If the process dies in here, the next one to open the file undoes it."""
    before = take_snapshot(path)
    undo = Undo(path)
    undo.prepare([f"{row.table} {row.row_id} {row.action}" for row in promised])
    try:
        write(path)
        receipt = prove(path, before, promised)
    except BaseException:  # also Ctrl+C: a half-finished write must not stay behind
        undo.restore()
        raise
    if not receipt.proven:
        raise WriteRefused(receipt, rows_restored=undo.restore())
    undo.finish()
    return receipt


def promised_changes(save: ApprovedSave) -> list[RowChange]:
    """Every row that saving this fact may touch."""
    plan, fact, source = save.plan, save.plan.fact, save.plan.fact.source
    changes = [
        RowChange("fact", fact.fact_id, "added", _fact_row(save)),
        RowChange("audit", _audit_id(fact), "added", _audit_row(save)),
    ]
    if plan.source_is_new:
        changes.append(RowChange("source", source.source_id, "added", _source_row(fact)))
    if plan.closes:
        changes.append(RowChange("fact", plan.closes.fact_id, "changed", _closing_values(plan)))
    return changes


def carry_out(path: Path, save: ApprovedSave) -> None:
    """Do what the approved plan says, in one transaction."""
    plan = save.plan
    connection = open_for_writing(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        if plan.source_is_new:
            _insert(connection, "source", _source_row(plan.fact))
        if plan.closes:
            _close(connection, plan)
        _insert(connection, "fact", _fact_row(save))
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        _insert(connection, "audit", {**_audit_row(save), "written_at": now})
        connection.execute("COMMIT")
    finally:
        connection.close()  # without a COMMIT, SQLite drops the transaction here


def _insert(connection: sqlite3.Connection, table: str, row: Row) -> None:
    columns, marks = ", ".join(row), ", ".join("?" for _ in row)
    connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(row.values()))


def _close(connection: sqlite3.Connection, plan: SavePlan) -> None:
    values = _closing_values(plan)
    connection.execute(
        "UPDATE fact SET status = :status, known_from = :known_from, known_until = :known_until, "
        "replaced_by = :replaced_by WHERE fact_id = :fact_id",
        {**values, "fact_id": plan.closes.fact_id},
    )


def _closing_values(plan: SavePlan) -> Row:
    return _place(plan.closes.source, plan.fact.source, plan.fact.fact_id)


def _place(source: Source, above: Source | None, above_id: str | None) -> Row:
    """The columns that say when a value applied, given the source directly above it, if there is one."""
    status = "current" if above is None else "never in force" if source.is_draft else "past"
    return {
        "status": status,
        "known_from": None if status == "never in force" else source.stated_on,
        "known_until": above.stated_on if status == "past" else None,
        "replaced_by": above_id,
    }


def _fact_row(save: ApprovedSave) -> Row:
    fact, winner = save.plan.fact, save.plan.outranked_by
    return {
        "fact_id": fact.fact_id,
        "subject": fact.subject,
        "relation": fact.relation,
        "value": fact.value,
        "source_id": fact.source.source_id,
        "quote": fact.quote,
        "approved_by": save.approval.by,
        "one_at_a_time": int(RELATIONS[fact.relation].one_at_a_time),
        **_place(fact.source, winner.source if winner else None, winner.fact_id if winner else None),
    }


def _source_row(fact: Fact) -> Row:
    source = fact.source
    return {
        "source_id": source.source_id,
        "kind": source.kind,
        "stated_on": source.stated_on,
        "signed": int(source.signed),
    }


def _audit_id(fact: Fact) -> str:
    return f"audit_{fact.fact_id}"


def _audit_row(save: ApprovedSave) -> Row:
    plan = save.plan
    fact = plan.fact
    action = "recorded as history" if plan.outranked_by else "replaced" if plan.closes else "added"
    return {
        "audit_id": _audit_id(fact),
        "fact_id": fact.fact_id,
        "action": action,
        "approved_by": save.approval.by,
        "approved_change": save.approval.change,
    }
