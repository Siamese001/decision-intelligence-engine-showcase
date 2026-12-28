"""Reads a sentence as a row of words, so that two sentences can be compared word for word.

Only spelling is evened out: "$48,000" and "forty-eight thousand dollars", "haven't" and "have not", a capital
at the start and a full stop at the end. There is no list of words that do not matter. Every candidate for
one, even "to", "is", "by" and "the", changes the claim in some sentence when it is left out.
"""

from __future__ import annotations

import re
from decimal import Decimal


def word_list(text: str) -> tuple[str, ...]:
    return tuple(text.split())


_ONES = word_list(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen"
)
_TENS = word_list("twenty thirty forty fifty sixty seventy eighty ninety")
_LARGE = {"hundred": 100, "thousand": 1000, "million": 1000**2}
_SPELLINGS = (
    (r"\bcan(?:not|'t)\b", "can not"),
    (r"\bwon't\b", "will not"),
    (r"n't\b", " not"),
    (r"\b\d{1,3}(?:,\d{3})+\b", lambda match: match.group().replace(",", "")),
    (rf"\$ ?(\d+(?:\.\d+)?(?: (?:{'|'.join(_LARGE)})\b)?)", r"\g<1> dollars"),
    (r"(?<=\d)%", " percent"),
    (rf"\b({'|'.join(_TENS)})-({'|'.join(_ONES[:9])})\b", r"\1 \2"),
)
# A number, a word, or any other sign. Signs count: a question mark or a comma can turn a claim around.
_TOKEN = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+|\S")


def read_words(sentence: str) -> tuple[str, ...]:
    text = sentence.strip().removesuffix(".").replace("\u2019", "'")
    text = text[:1].lower() + text[1:]
    for pattern, spelling in _SPELLINGS:
        text = re.sub(pattern, spelling, text)
    words: list[str] = []
    before = ""
    for token in _TOKEN.findall(text):
        if token in _LARGE and _is_number(before):
            words[-1] = str(Decimal(words[-1]) * _LARGE[token])
        elif token in _ONES[:9] and before in _TENS:
            words[-1] = str(int(words[-1]) + _ONES.index(token) + 1)
        elif token in _ONES:
            words.append(str(_ONES.index(token) + 1))
        elif token in _TENS:
            words.append(str(10 * (_TENS.index(token) + 2)))
        else:
            words.append(token)
        before = token
    return tuple(words)


def sentences(line: str) -> list[str]:
    """A wrong cut, as after "Capt.", leaves pieces that match nothing on file. So it ends in silence."""
    return re.split(r"(?<=[.!?])\s+", line.strip())


def _is_number(token: str) -> bool:
    return token[:1].isdigit() or token in _ONES or token in _TENS or token in _LARGE
