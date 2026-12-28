"""What a question asks for, read from its wording with a few plain rules."""

from __future__ import annotations

import re
from collections.abc import Mapping, Set
from dataclasses import dataclass

from decision_engine.search.library import Library, Passage
from decision_engine.search.words import Word, words

# Narrow on purpose. Missing one of these still gives today's rule, with the older ones listed next to it.
# Seeing one where there is none ("20 minutes earlier", "is used to clean") would give a rule that is gone.
_ABOUT_THE_PAST = re.compile(
    r"\b(previously|formerly|(we|you|they|it|there) used to"
    r"|(old(er)?|earlier|previous|former) (contract|version|rule|handbook|timetable|fee|price)s?)\b",
    re.I,
)
_MEASURE = re.compile(r"\bhow (many|much|long|often)\b", re.I)

# Kind of answer, how a question asks for it, and what a passage that has it looks like.
_KINDS_OF_ANSWER = tuple(
    (re.compile(asks, re.I), re.compile(has, re.I))
    for asks, has in (
        (r"\bhow long\b", r"\b(minute|hour|day|week|month|year)s?\b"),
        (r"\bhow often\b", r"\b(every|once|twice|daily|weekly|first|last)\b"),
        (
            r"\bhow (many|much|big|fast|far)\b",
            r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|twelve|no)\b",
        ),
        (
            r"\bwhen\b|\b(what|which) (time|day|date|month)\b",
            r"\d:\d\d|\d{4}-\d\d-\d\d|(mon|tues|wednes|thurs|fri|satur|sun)days?\b|\b(noon|midnight|month"
            r"|spring|summer|autumn|winter|january|february|march|april|june|july|august|september|october"
            r"|november|december)\b",
        ),
    )
)
_WHO = re.compile(r"\bwho(se|m)?\b", re.I)
_THING = re.compile(r"\b(?:which|what) ([a-z]+)", re.I)
_CAN_BE_WHO = {"person", "team", "supplier"}


@dataclass(frozen=True)
class WhichPerson:
    """The question gives only a first name, and more than one person has it."""

    first_name: str
    people: tuple[str, ...]


def which_person(question: str, names: Mapping[str, str]) -> WhichPerson | None:
    """Asks back when a first name alone could mean two people. Picking one of them would be a guess.

    Capitals do not matter, because people type names without them. A first name that is also a word, such
    as Will, would therefore lead to a question too often.
    """
    by_first_name: dict[str, list[str]] = {}
    for name in sorted(name for name, kind in names.items() if kind == "person"):
        by_first_name.setdefault(name.split()[0], []).append(name)
    for first_name, people in by_first_name.items():
        named = re.search(rf"\b{re.escape(first_name)}\b", question, re.I)
        in_full = any(person.lower() in question.lower() for person in people)
        if len(people) > 1 and named and not in_full:
            return WhichPerson(first_name, tuple(people))
    return None


def about_the_past(question: str) -> bool:
    return _ABOUT_THE_PAST.search(question) is not None


def words_to_find(question: str) -> list[Word]:
    """The words an answer should contain. No passage says "how long" or "previously", so those go."""
    return words(_MEASURE.sub("", _ABOUT_THE_PAST.sub("", question)))


def about_something_else(asked: Set[str], mentioned: Set[str], kinds: Mapping[str, str]) -> bool:
    """The question names one boat and the passage only another. The same goes for people, routes and teams.

    Without this rule the nearest neighbour of a missing answer gets returned: another boat's shipyard, or
    the wrong one of two people who share a first name.
    """
    for kind in {kinds[name] for name in asked}:
        others = {name for name in mentioned if kinds[name] == kind}
        if others and not others & asked:
            return True
    return False


class Wanted:
    """The kind of answer a question wants: a number, a time, a person or team, or a certain thing."""

    def __init__(self, question: str, library: Library) -> None:
        self._library = library
        self._names_asked = library.names_mentioned(question)
        self._looks_like = next((has for asks, has in _KINDS_OF_ANSWER if asks.search(question)), None)
        self._who = _WHO.search(question) is not None
        thing = _THING.search(question)
        self._thing = {word.group for word in words(thing.group(1))} if thing else set()

    def is_in(self, passage: Passage, context: list[Word]) -> bool:
        """Whether the passage has that kind of thing in it. True when the question gives no hint."""
        if self._looks_like:
            return self._looks_like.search(passage.text) is not None
        if self._who:
            new_names = self._library.names_in[passage.passage_id] - self._names_asked
            return any(self._library.names[name] in _CAN_BE_WHO for name in new_names)
        return self._thing <= {word.group for word in context}
