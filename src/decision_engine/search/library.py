"""The passages that can be searched, the names they mention, and which version of a statement is in force."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from decision_engine.graph.facts import Source
from decision_engine.graph.versions import outranks


@dataclass(frozen=True)
class Passage:
    """One statement from one source. Passages with the same `clause` are versions of the same statement."""

    passage_id: str
    text: str
    source: Source
    clause: str = ""

    @property
    def is_draft(self) -> bool:
        return self.source.is_draft


@dataclass(frozen=True)
class Library:
    """`names` maps every known name to what it is, such as "Grey Heron" to "boat". Names link passages."""

    passages: tuple[Passage, ...]
    names: Mapping[str, str] = field(default_factory=dict)

    @cached_property
    def names_in(self) -> dict[str, frozenset[str]]:
        """The names each passage mentions, by passage id."""
        return {passage.passage_id: self.names_mentioned(passage.text) for passage in self.passages}

    @cached_property
    def replaced_by(self) -> dict[str, Passage]:
        """For every old version the passage that is in force now. The rule is the one the graph uses."""
        in_force: dict[str, Passage] = {}
        for passage in self.passages:
            best = in_force.get(passage.clause)
            if passage.clause and (best is None or not outranks(best.source, passage.source)):
                in_force[passage.clause] = passage
        return {
            passage.passage_id: in_force[passage.clause]
            for passage in self.passages
            if passage.clause and in_force[passage.clause] is not passage
        }

    @cached_property
    def never_in_force(self) -> frozenset[str]:
        """Unsigned contracts that lost to another version. They never applied, so they are not the past."""
        drafts = {passage.passage_id for passage in self.passages if passage.is_draft}
        return frozenset(drafts & set(self.replaced_by))

    def caution(self, passage: Passage) -> str:
        """What must be said whenever this passage is quoted. Empty when it is signed and in force."""
        newer = self.replaced_by.get(passage.passage_id)
        if not newer and not passage.is_draft:
            return ""
        what = "is an unsigned draft" if passage.is_draft else "is no longer in force"
        instead = f". {newer.passage_id}, dated {newer.source.stated_on}, counts instead" if newer else ""
        return f"{passage.passage_id} {what}{instead}"

    def names_mentioned(self, text: str) -> frozenset[str]:
        return frozenset(name for name in self.names if re.search(rf"\b{re.escape(name)}\b", text, re.I))

    def older_versions(self, passage: Passage) -> list[Passage]:
        return [old for old in self.passages if self.replaced_by.get(old.passage_id) is passage]


def load_library(path: Path) -> Library:
    """Read sources, names and passages from one JSON file."""
    document = json.loads(path.read_text(encoding="utf-8"))
    sources = {source_id: Source(source_id, **details) for source_id, details in document["sources"].items()}
    return Library(tuple(_passages(document["passages"], sources)), document["names"])


def _passages(rows: Iterable[Mapping[str, str]], sources: Mapping[str, Source]) -> Iterable[Passage]:
    for row in rows:
        yield Passage(row["id"], row["text"], sources[row["source"]], row.get("clause", ""))
