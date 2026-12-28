"""Finds the passages for a question, and decides whether they are good enough to answer it."""

from __future__ import annotations

from dataclasses import dataclass

from decision_engine.search.by_graph import Links
from decision_engine.search.by_keyword import KeywordIndex
from decision_engine.search.by_meaning import MeaningIndex
from decision_engine.search.fusion import fuse
from decision_engine.search.library import Library, Passage
from decision_engine.search.question import (
    Wanted,
    about_something_else,
    about_the_past,
    which_person,
    words_to_find,
)
from decision_engine.search.rerank import Asked, Coverage, Reranker
from decision_engine.search.settings import Settings
from decision_engine.search.words import Rarity, Word, words

# Passages the graph search starts from, and passages the reranker reads.
STARTS = 5
CANDIDATES = 30


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float
    coverage: Coverage
    via: Passage | None


@dataclass(frozen=True)
class Answer:
    """The words of a passage, never a paraphrase. `older` lists the versions that lost to it.

    `cautions` names every quoted passage that is out of date or unsigned. Printing the answer prints them
    too, so a rule that is gone cannot pass for the one that counts.
    """

    passage: Passage
    via: Passage | None
    coverage: float
    older: tuple[Passage, ...]
    cautions: tuple[str, ...]

    def __str__(self) -> str:
        cited = f'"{self.passage.text}" ({self.passage.source.source_id}, {self.passage.source.stated_on})'
        return "\n".join([cited, *(f"Careful: {caution}." for caution in self.cautions)])


@dataclass(frozen=True)
class Silence:
    """No answer, and why. `ask_back` lists the people a first name could mean."""

    reason: str
    ask_back: tuple[str, ...] = ()


class Search:
    """An index is built once and never changed. A new one goes live through release_gate.py."""

    def __init__(
        self, library: Library, settings: Settings | None = None, only_in_force: bool = True
    ) -> None:
        self.library = library
        self.settings = settings or Settings()
        self._only_in_force = only_in_force
        self._by_id = {passage.passage_id: passage for passage in library.passages}
        self._texts = {passage.passage_id: self._in_context(passage) for passage in library.passages}
        rarity = Rarity(list(self._texts.values()))
        self._keyword = KeywordIndex(library.passages)
        self._meaning = MeaningIndex(self._texts, rarity)
        self._links = Links(library.names_in)
        self._reranker = Reranker(self._texts, rarity)

    def answer(self, question: str) -> Answer | Silence:
        """The best passage, or a reason for not giving one."""
        unclear = which_person(question, self.library.names)
        if unclear:
            people = " or ".join(unclear.people)
            return Silence(f"{unclear.first_name} could be {people}", unclear.people)
        hits = self.find(question)
        if not hits:
            return Silence("no passage mentions any of this")
        best = hits[0]
        if best.coverage.score < self.settings.min_coverage:
            return Silence(self._too_little(best.coverage))
        older = tuple(self.library.older_versions(best.passage))
        quoted = [best.passage, best.via, *(old for old in older if old.is_draft)]
        cautions = tuple(filter(None, (self.library.caution(passage) for passage in quoted if passage)))
        return Answer(best.passage, best.via, best.coverage.score, older, cautions)

    def find(self, question: str, limit: int = 10) -> list[Hit]:
        """The ranked passages, whether or not they are good enough."""
        allowed = self._allowed(question)
        asked = self._asked(question)
        by_keyword = [p for p in self._keyword.scores(question) if p in allowed]
        by_meaning = [p for p in self._meaning.scores(asked.words) if p in allowed]
        found_first = fuse({"keyword": by_keyword, "meaning": by_meaning}, self._weights())
        links = self._links.from_passages(list(found_first)[:STARTS]) if self.settings.graph else {}
        links = {passage_id: found for passage_id, found in links.items() if passage_id in allowed}
        by_graph = sorted(links, key=lambda p: (-sum(link.strength for link in links[p]), p))
        joined = fuse({"keyword": by_keyword, "meaning": by_meaning, "graph": by_graph}, self._weights())
        candidates = list(joined)[:CANDIDATES]
        return self._rerank(question, asked, {p: joined[p] for p in candidates}, links)[:limit]

    def _rerank(self, question: str, asked: Asked, joined: dict[str, float], links: dict) -> list[Hit]:
        """Blend what the reranker read with the joined ranking, scaled to run from 0 to 1."""
        wanted = Wanted(question, self.library)
        lowest, highest = min(joined.values(), default=0.0), max(joined.values(), default=0.0)
        share = self.settings.rerank_share
        hits = []
        for passage_id, score in joined.items():
            passage = self._by_id[passage_id]
            linked = [link.start for link in links.get(passage_id, ())]
            right_kind = wanted.is_in(passage, self._texts[passage_id])
            coverage = self._reranker.read(asked, passage_id, linked, right_kind)
            scaled = (score - lowest) / (highest - lowest) if highest > lowest else 1.0
            via = self._by_id[coverage.via] if coverage.via else None
            hits.append(Hit(passage, share * coverage.score + (1 - share) * scaled, coverage, via))
        return sorted(hits, key=lambda hit: (-hit.score, hit.passage.passage_id))

    def _allowed(self, question: str) -> set[str]:
        """Leaves out replaced versions, unless the past is asked for, and passages about something else."""
        library = self.library
        allowed = set(self._by_id)
        if about_the_past(question):
            allowed -= {newer.passage_id for newer in library.replaced_by.values()} | library.never_in_force
        elif self._only_in_force:
            allowed -= set(library.replaced_by)
        names = library.names_mentioned(question)
        return {p for p in allowed if not about_something_else(names, library.names_in[p], library.names)}

    def _asked(self, question: str) -> Asked:
        found = tuple(dict.fromkeys(words_to_find(question)))
        in_names = {word.group for name in self.library.names_mentioned(question) for word in words(name)}
        return Asked(found, frozenset(word.group for word in found) - in_names)

    def _in_context(self, passage: Passage) -> list[Word]:
        """The passage, its source, and what its names stand for, so "which boat" finds the Grey Heron."""
        names = sorted(self.library.names_in[passage.passage_id])
        kinds = [self.library.names[name] for name in names]
        return words(" ".join([passage.text, passage.source.source_id, *kinds]))

    def _weights(self) -> dict[str, float]:
        settings = self.settings
        return {"keyword": settings.keyword, "meaning": settings.meaning, "graph": settings.graph}

    def _too_little(self, coverage: Coverage) -> str:
        reason = f"the closest passage covers {coverage.score:.0%} of the question"
        reason += f", and {self.settings.min_coverage:.0%} is needed"
        return reason + (f". Nothing in it about: {', '.join(coverage.missing)}" if coverage.missing else "")
