"""Turns text into words that can be compared: small words dropped, endings trimmed, synonyms grouped."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import NamedTuple

_TOKEN = re.compile(r"\d[\d,.:]*\d|[^\W_]+")
_ENDINGS = ("ings", "ing", "ed", "es", "s")
_SMALL_WORDS = frozenset(
    "a about after all also am an and any anyone are as at be been before by can cannot could did do does "
    "each for from get gets give given go goes had has have he her his how i if in into is it its just "
    "may me much must my need needs no not of on one onto or our out she should so somebody someone "
    "something than that the their them then there these they this those to under until up us was we were "
    "what when where which while who whom whose why will with within without would you your".split()
)


class Word(NamedTuple):
    """`form` is the word without its ending. `group` is shared by its synonyms, if the list has any."""

    form: str
    group: str
    written: str


def tokens(text: str) -> list[str]:
    """Lower case, without accents, and without the small words that occur in every question."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return [token for token in _TOKEN.findall(plain.lower()) if token not in _SMALL_WORDS]


def words(text: str) -> list[Word]:
    return [Word(form, _GROUPS.get(form, form), token) for token in tokens(text) for form in [_trim(token)]]


def _trim(token: str) -> str:
    """Cut the ending so that repairs, repaired and repairing match. Crude: irregular words are lost."""
    if not token.isalpha():
        return token  # figures, times and dates stay whole
    for ending in _ENDINGS:
        if token.endswith(ending) and not token.endswith("ss") and len(token) - len(ending) >= 3:
            token = token[: -len(ending)]
            break
    if len(token) > 3 and token[-1] == token[-2]:
        token = token[:-1]  # cancelled, cancel
    if len(token) > 3 and token[-1] in "ey":
        token = token[:-1]  # service and servicing, carry and carries
    return token[:-1] if len(token) > 3 and token[-1] == "i" else token


def _load_groups() -> dict[str, str]:
    """The first group that lists a word wins."""
    groups: dict[str, str] = {}
    for line in (Path(__file__).parent / "synonyms.txt").read_text(encoding="utf-8").splitlines():
        members = [] if line.startswith("#") else [_trim(word) for word in line.split()]
        for member in members:
            groups.setdefault(member, members[0])
    return groups


_GROUPS = _load_groups()


class Rarity:
    """How much a word tells: one that is in every passage tells nothing, one that is in none tells most."""

    def __init__(self, texts: Sequence[Iterable[Word]]) -> None:
        self._texts = len(texts)
        self._seen_in = Counter(group for text in texts for group in {word.group for word in text})

    def __getitem__(self, group: str) -> float:
        return math.log(1 + (self._texts + 1) / (self._seen_in[group] + 0.5))
