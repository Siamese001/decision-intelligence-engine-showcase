"""Facts change. The old value is closed and kept, never overwritten.

Arrival order is not the order of events: an old document can be loaded today. So every version gets its
place by its source alone, between the one directly above it and the one directly below. The same sources
give the same history, whatever order they arrive in.

The later date wins. An unsigned contract ranks below everything else. It can be the best answer there is,
and then it is shown as unsigned. Once anything outranks it, it turns out never to have been in force.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from decision_engine.graph.facts import RELATIONS, Fact, InvalidFact, Source


@dataclass(frozen=True)
class Version:
    """One value a fact has had. `known_from` to `known_until` is the period in which it was the answer.

    `status` is "current", "past" or "never in force". The last one is for outranked drafts: no period.
    """

    fact_id: str
    value: str
    status: str
    known_from: str | None
    known_until: str | None
    source: Source

    @property
    def label(self) -> str:
        """The value as people should see it. Use this for display, so that a draft is always marked."""
        return f"{self.value} (unsigned draft)" if self.source.is_draft else self.value


@dataclass(frozen=True)
class SavePlan:
    """What saving a fact will do. `closes` is the version directly below it, `outranked_by` the one above.

    With nothing above it the fact is the current value. With both it goes in the middle of the history.
    """

    fact: Fact
    source_is_new: bool
    closes: Version | None = None
    outranked_by: Version | None = None


def outranks(existing: Source, incoming: Source) -> bool:
    """True when `existing` stays above `incoming`. A second value from the same source is a correction.

    That is the one case where the order of arrival counts: the correction goes above what it corrects.
    """
    return _rank(existing) > _rank(incoming)


def _rank(source: Source) -> tuple[bool, str, bool, str]:
    """On the same day a signature beats a meeting. The id is there so that no two sources ever tie."""
    is_signed = source.kind == "contract" and source.signed
    return not source.is_draft, source.stated_on, is_signed, source.source_id


def history(connection: sqlite3.Connection, subject: str, relation: str) -> list[Version]:
    """Every value this fact has had, from the highest rank to the lowest. The current one comes first."""
    newest_arrival_first = connection.execute(
        "SELECT fact_id, value, status, known_from, known_until, source_id, kind, stated_on, signed "
        "FROM fact JOIN source USING (source_id) WHERE subject = ? AND relation = ? ORDER BY fact.rowid DESC",
        (subject, relation),
    )
    versions = [Version(*row[:5], Source(*row[5:8], signed=bool(row[8]))) for row in newest_arrival_first]
    return sorted(versions, key=lambda version: _rank(version.source), reverse=True)  # keeps ties in order


def plan_save(connection: sqlite3.Connection, fact: Fact) -> SavePlan:
    """Find the place of the new fact in the history, before anything is written."""
    source_is_new = _source_is_new(connection, fact.source)
    versions = history(connection, fact.subject, fact.relation)
    if any(version.fact_id == fact.fact_id for version in versions):
        raise InvalidFact("this fact is already saved")
    if not RELATIONS[fact.relation].one_at_a_time:
        return SavePlan(fact, source_is_new)
    above = [version for version in versions if outranks(version.source, fact.source)]
    below = versions[len(above) :]
    return SavePlan(
        fact, source_is_new, closes=below[0] if below else None, outranked_by=above[-1] if above else None
    )


def _source_is_new(connection: sqlite3.Connection, source: Source) -> bool:
    row = connection.execute(
        "SELECT source_id, kind, stated_on, signed FROM source WHERE source_id = ?", (source.source_id,)
    ).fetchone()
    if row is None:
        return True
    if Source(*row[:3], signed=bool(row[3])) != source:
        raise InvalidFact(f"source '{source.source_id}' is already recorded with other details")
    return False
