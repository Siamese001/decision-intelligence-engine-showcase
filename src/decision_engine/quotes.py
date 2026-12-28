"""Is this quote really in the text?

Models invent quotes. Every claim in this project that rests on a quote goes through here first, so a
made-up one is caught by code and not by another model.
"""

from __future__ import annotations

import re

# One or two words can be found in almost any text, so they prove nothing.
MIN_QUOTE_WORDS = 3
_CURLY_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def flatten(text: str) -> str:
    """Drop the differences that do not change what was said: line breaks, case and curly quotes."""
    return " ".join(text.translate(_CURLY_QUOTES).split()).lower()


def quote_is_in(quote: str, text: str) -> bool:
    """True when `quote` appears word for word in `text`, starting and ending on whole words."""
    return len(quote.split()) >= MIN_QUOTE_WORDS and appears_in(quote, text)


def appears_in(words: str, text: str) -> bool:
    """The same without the minimum length: enough to say that the words are not made up."""
    needle = flatten(words)
    return bool(needle) and re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", flatten(text)) is not None
