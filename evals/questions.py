"""The questions and their split into a tuning part and a held-out part.

The questions of each kind are sorted by the checksum of their text, and every second one is held out.
Nobody picks them by hand, but the choice is not beyond influence: rewording one question can move others of
its kind. So split.json also holds the checksum of the whole file. An edit is noticed until the split is
drawn again.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).parent / "data"
TUNING, HELD_OUT = "tuning", "held_out"


@dataclass(frozen=True)
class Question:
    """`grades` says how useful each passage is: 3 holds the answer, 1 is needed along with it."""

    question_id: str
    kind: str
    text: str
    expect: str
    grades: dict[str, int]
    traps: frozenset[str]

    @property
    def answers(self) -> set[str]:
        return {passage_id for passage_id, grade in self.grades.items() if grade == 3}


class SplitBroken(ValueError):
    """The questions are no longer the ones the split was drawn for, so its promise is void."""


def load_questions(part: str, folder: Path = DATA) -> list[Question]:
    """The questions of one part. There is no way to load both at once, on purpose."""
    content = (folder / "questions.json").read_bytes()
    split = json.loads((folder / "split.json").read_text(encoding="utf-8"))
    if hashlib.sha256(content).hexdigest() != split["questions_sha256"]:
        raise SplitBroken("questions.json changed after the split was drawn")
    wanted = set(split[part])
    rows = json.loads(content)["questions"]
    return [_question(row) for row in rows if row["id"] in wanted]


def draw_split(content: bytes) -> dict:
    """Half of every kind, in an order nobody chose: sorted by the checksum of the question's text."""
    by_kind = defaultdict(list)
    for row in json.loads(content)["questions"]:
        by_kind[row["kind"]].append((hashlib.sha256(row["question"].encode("utf-8")).hexdigest(), row["id"]))
    parts: dict[str, list[str]] = {TUNING: [], HELD_OUT: []}
    for rows in by_kind.values():
        for position, (_, question_id) in enumerate(sorted(rows)):
            parts[TUNING if position % 2 == 0 else HELD_OUT].append(question_id)
    return {
        "about": "Drawn once by evals/questions.py, before the search had been run on any question.",
        "questions_sha256": hashlib.sha256(content).hexdigest(),
        **{name: sorted(ids) for name, ids in parts.items()},
    }


def _question(row: dict) -> Question:
    grades = {**dict.fromkeys(row.get("helps", ()), 1), **dict.fromkeys(row.get("answer", ()), 3)}
    return Question(
        row["id"], row["kind"], row["question"], row["expect"], grades, frozenset(row.get("trap", ()))
    )
