"""What the agent was asked, and what counts as an answer."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    """An answer to one part of the question, in the words of its source. Nothing is retold here."""

    part: str
    quote: str
    source_id: str


@dataclass(frozen=True)
class Question:
    """`parts` maps a short name to what has to be found out."""

    text: str
    parts: Mapping[str, str]

    def __post_init__(self) -> None:
        if not self.parts:
            raise ValueError("a question without parts would count as answered before the first step")

    def open_parts(self, found: Iterable[Finding]) -> list[str]:
        """The parts nobody has answered yet. None left means done; the model is not asked for its opinion."""
        answered = {finding.part for finding in found}
        return [part for part in self.parts if part not in answered]
