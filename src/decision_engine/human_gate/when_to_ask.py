"""Ask a person when the best option is weak, or when the runner-up is close behind.

A model can be 80% sure and still be guessing if it is 75% sure of something else. So one threshold is
not enough: the best option needs a decent score of its own and a clear lead.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

MIN_CONFIDENCE = 0.65
MIN_LEAD = 0.20


@dataclass(frozen=True)
class Option:
    value: str
    confidence: float
    quote: str = ""


@dataclass(frozen=True)
class Decision:
    """`options` is ordered from most to least confident; `why` is written for the person who is asked."""

    ask: bool
    why: str
    options: tuple[Option, ...]


def decide(options: Sequence[Option], *, irreversible: bool = False) -> Decision:
    """Say whether the best option may be taken without asking. When in doubt, it says ask."""
    if not options:
        return Decision(True, "there are no options to choose from", ())
    if not all(_is_confidence(option.confidence) for option in options):
        return Decision(True, "at least one option has no usable confidence", tuple(options))
    ranked = tuple(sorted(options, key=lambda option: -option.confidence))
    best = _exact(ranked[0].confidence)
    lead = best - _exact(ranked[1].confidence) if len(ranked) > 1 else best
    if irreversible:
        return Decision(True, "this cannot be taken back", ranked)
    if best < _exact(MIN_CONFIDENCE):
        return Decision(True, f"the best option is only {best:.0%} sure", ranked)
    if len(ranked) > 1 and lead <= _exact(MIN_LEAD):
        return Decision(True, f"the best option leads by only {lead * 100:.0f} points", ranked)
    rival = f"{lead * 100:.0f} points ahead of the next option" if len(ranked) > 1 else "and the only option"
    return Decision(False, f"{best:.0%} sure, {rival}", ranked)


def _is_confidence(value: object) -> bool:
    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    return is_number and math.isfinite(value) and 0 <= value <= 1


def _exact(value: float) -> Decimal:
    """0.90 - 0.70 is slightly more than 0.20 in binary floats, enough to skip a question by accident."""
    return Decimal(str(round(value, 8)))
