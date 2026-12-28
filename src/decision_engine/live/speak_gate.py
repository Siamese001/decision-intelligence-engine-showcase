"""Decides whether a line may be said in a live meeting. Silence beats a weak line.

A line is spoken only when it says word for word what one current statement says, from start to end. It may
also join several statements, one sentence each. The first version had a list of words that change a claim,
such as "not" and "until". "Has yet to be signed" was not covered by it and came out as "is signed". Now any
word that was dropped, added or moved means silence, also one nobody thought of.

The price is that a correct line in other words is held back. The model picks what to say, not how.

Known gaps. A statement that is wrong on file is repeated. A contradiction is noticed only when the other
statement uses the same main words. The words that commit somebody are a list, so it is not complete.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

from decision_engine.live.wording import read_words, sentences, word_list

MIN_HEARD = 0.60
MAX_WORDS = 35

# A helper informs. It never commits anybody, not even when a source has the same words.
_COMMITS_SOMEBODY = re.compile(
    r"\b(?:promis(?:e|es|ed)|guarantee[sd]?|commit(?:s|ted)?|agree[sd]? to|sign(?:s|ed)? off|on behalf of)\b",
    re.IGNORECASE,
)
# Used to explain a silence and to notice a contradiction, never to let a line through.
_SMALL_WORDS = frozenset(
    word_list(
        "a an and are as at be been being by for from had has have in is it its of on or our that the "
        "their there these this those to was we were with dollars percent january february "
        "march april may june july august september october november december"
    )
)


class Silence(Enum):
    NOTHING_TO_SAY = "nothing to say"
    NOT_HEARD = "not sure what was said"
    TOO_LONG = "too long to say out loud"
    COMMITS_SOMEBODY = "it would commit somebody"
    NO_SOURCE = "no source says this"
    WRONG_FIGURE = "the source has another figure"
    LEFT_OUT = "it leaves out part of the source"
    OTHER_ORDER = "the source has the same words in another order"
    OUT_OF_DATE = "the source has been replaced"
    SOURCES_DIFFER = "current sources do not say the same"


@dataclass(frozen=True)
class Statement:
    """One claim on file that makes sense on its own, with every doubt and condition it has.

    It is spoken whole or not at all.

    `replaced_by` names the source that made it out of date, if there is one.
    """

    source_id: str
    text: str
    replaced_by: str = ""


@dataclass(frozen=True)
class Decision:
    """`say` is empty when the helper stays silent, so nobody can read out a refused line by accident."""

    say: str = ""
    sources: tuple[str, ...] = ()
    silence: Silence | None = None
    detail: str = ""


@dataclass(frozen=True)
class _Mismatch:
    kind: Silence
    detail: str
    distance: tuple[int, int] = (0, 0)


def decide_to_speak(line: str, statements: Sequence[Statement], heard: float) -> Decision:
    """`heard` is how sure the speech recognition is of what was said, from 0 to 1."""
    if not heard >= MIN_HEARD:  # this way round, a value that is not a number means silence too
        return Decision(silence=Silence.NOT_HEARD, detail=f"{heard:.0%} sure, needs {MIN_HEARD:.0%}")
    if not read_words(line):
        return Decision(silence=Silence.NOTHING_TO_SAY)
    if len(line.split()) > MAX_WORDS:
        return Decision(silence=Silence.TOO_LONG, detail=f"{len(line.split())} words, at most {MAX_WORDS}")
    commitment = _COMMITS_SOMEBODY.search(line)
    if commitment:
        return Decision(silence=Silence.COMMITS_SOMEBODY, detail=f"'{commitment.group()}'")
    whole = _back_up(line, statements)
    parts = [whole] if isinstance(whole, list) else [_back_up(part, statements) for part in sentences(line)]
    sources: list[str] = []
    for part in parts:
        if isinstance(part, _Mismatch):
            return Decision(silence=part.kind, detail=part.detail)
        sources += part
    return Decision(line.strip(), tuple(dict.fromkeys(sources)))


def _back_up(claim: str, statements: Iterable[Statement]) -> list[str] | _Mismatch:
    """The current sources that say this, or the reason that comes closest to why none does."""
    backed_by: list[str] = []
    replaced: list[_Mismatch] = []
    mismatches: list[_Mismatch] = []
    other_versions: list[str] = []
    for statement in statements:
        mismatch = _compare(claim, statement)
        if statement.replaced_by:
            if mismatch is None:
                detail = f"{statement.source_id} said so, {statement.replaced_by} replaced it"
                replaced.append(_Mismatch(Silence.OUT_OF_DATE, detail))
        elif mismatch is None:
            backed_by.append(statement.source_id)
        else:
            mismatches.append(mismatch)
            if _same_subject(claim, statement.text):
                other_versions.append(_quote(statement))
    if backed_by and other_versions:
        return _Mismatch(Silence.SOURCES_DIFFER, f"{backed_by[0]} backs it, but {other_versions[0]}")
    if backed_by:
        return backed_by
    nothing_on_file = _Mismatch(Silence.NO_SOURCE, "there is nothing on file")
    return replaced[0] if replaced else min(mismatches, key=lambda m: m.distance, default=nothing_on_file)


def _compare(claim: str, statement: Statement) -> _Mismatch | None:
    """None when both say the same, word for word. Everything after that only explains the silence."""
    said, on_file = read_words(claim), read_words(statement.text)
    if said == on_file:
        return None
    added = list((Counter(said) - Counter(on_file)).elements())
    left_out = list((Counter(on_file) - Counter(said)).elements())
    main_added = [word for word in added if word.isalpha() and word.lower() not in _SMALL_WORDS]
    distance = (len(main_added), len(added) + len(left_out))
    if not main_added and any(word[0].isdigit() for word in added):
        return _Mismatch(Silence.WRONG_FIGURE, _quote(statement), distance)
    if not main_added and left_out:
        return _Mismatch(Silence.LEFT_OUT, f"{_listed(left_out)}. {_quote(statement)}", distance)
    if added:
        lacks = _listed(main_added or added)
        detail = f"no single statement backs it, the closest one lacks: {lacks}"
        return _Mismatch(Silence.NO_SOURCE, detail, distance)
    return _Mismatch(Silence.OTHER_ORDER, _quote(statement), distance)


def _same_subject(claim: str, text: str) -> bool:
    """Do all main words of one sentence occur in the other? Then they should say the same."""
    one, other = (
        {word.lower() for word in read_words(sentence) if word.isalpha()} - _SMALL_WORDS
        for sentence in (claim, text)
    )
    return bool(one and other) and (one <= other or other <= one)


def _quote(statement: Statement) -> str:
    return f'{statement.source_id} says "{statement.text}"'


def _listed(words: Iterable[str]) -> str:
    """The words, without the punctuation unless that is all there is."""
    unique = list(dict.fromkeys(words))
    return ", ".join([word for word in unique if word[0].isalnum()] or unique)
