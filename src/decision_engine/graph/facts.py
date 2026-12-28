"""What a fact is: a subject, a known relation, a value of the right type, and the words it rests on."""

from __future__ import annotations

import datetime
import hashlib
import re
from dataclasses import dataclass
from enum import Enum


class InvalidFact(ValueError):
    """The fact breaks its own rules and must not reach the database."""


class ValueType(Enum):
    MONEY = "money"
    DATE = "date"
    TEXT = "text"


@dataclass(frozen=True)
class Relation:
    """`one_at_a_time` means a new value replaces the current one. Risks add up; an annual fee does not."""

    name: str
    value_type: ValueType
    one_at_a_time: bool


RELATIONS = {
    relation.name: relation
    for relation in (
        Relation("annual_fee", ValueType.MONEY, one_at_a_time=True),
        Relation("starts_on", ValueType.DATE, one_at_a_time=True),
        Relation("looked_after_by", ValueType.TEXT, one_at_a_time=True),
        Relation("has_risk", ValueType.TEXT, one_at_a_time=False),
    )
}

_WHOLE_DOLLARS = re.compile(r"\$\d{1,3}(,\d{3})*")


def check_value(relation_name: str, value: str) -> None:
    """Raise `InvalidFact` unless the relation is known and the value has its type."""
    relation = RELATIONS.get(relation_name)
    if relation is None:
        raise InvalidFact(f"unknown relation '{relation_name}'")
    if not value.strip():
        raise InvalidFact(f"{relation_name} has no value")
    if relation.value_type is ValueType.MONEY and not _WHOLE_DOLLARS.fullmatch(value):
        raise InvalidFact(f"{relation_name} needs whole dollars, got '{value}'")
    if relation.value_type is ValueType.DATE and not _is_iso_date(value):
        raise InvalidFact(f"{relation_name} needs a YYYY-MM-DD date, got '{value}'")


def _is_iso_date(value: str) -> bool:
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


@dataclass(frozen=True)
class Source:
    """Where a fact came from. `kind` is "contract" or "meeting"; `signed` only matters for contracts."""

    source_id: str
    kind: str
    stated_on: str
    signed: bool = False

    def __post_init__(self) -> None:
        if not _is_iso_date(self.stated_on):
            raise InvalidFact(f"source '{self.source_id}' needs a YYYY-MM-DD date, got '{self.stated_on}'")

    @property
    def is_draft(self) -> bool:
        """An unsigned contract. What it says never applied, unless a signed one says it too."""
        return self.kind == "contract" and not self.signed


@dataclass(frozen=True)
class Fact:
    """One statement. It checks itself when created, so an invalid fact cannot be passed around."""

    subject: str
    relation: str
    value: str
    source: Source
    quote: str

    def __post_init__(self) -> None:
        check_value(self.relation, self.value)
        if not self.quote.strip():
            raise InvalidFact("a fact needs the words it rests on")

    @property
    def fact_id(self) -> str:
        """The same statement from the same source always gets the same id, so it cannot be saved twice."""
        parts = (self.subject, self.relation, self.value, self.source.source_id)
        return "fact_" + hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:12]
