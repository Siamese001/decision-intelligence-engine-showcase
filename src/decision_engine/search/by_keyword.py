"""Keyword search: the exact words, ranked by how rare they are (BM25). SQLite has it built in."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable

from decision_engine.search.library import Passage
from decision_engine.search.words import tokens


class KeywordIndex:
    def __init__(self, passages: Iterable[Passage]) -> None:
        self._connection = sqlite3.connect(":memory:")
        self._connection.execute(
            "CREATE VIRTUAL TABLE passage "
            "USING fts5(id UNINDEXED, text, tokenize='unicode61 remove_diacritics 2')"
        )
        rows = [(passage.passage_id, passage.text) for passage in passages]
        self._connection.executemany("INSERT INTO passage VALUES (?, ?)", rows)

    def scores(self, question: str) -> dict[str, float]:
        """Every passage that has at least one word of the question, best first."""
        any_word = " OR ".join(f'"{token}"' for token in dict.fromkeys(tokens(question)))
        if not any_word:
            return {}
        rows = self._connection.execute(
            "SELECT id, -bm25(passage) AS score FROM passage WHERE passage MATCH ? ORDER BY score DESC, id",
            (any_word,),
        )
        return dict(rows.fetchall())
