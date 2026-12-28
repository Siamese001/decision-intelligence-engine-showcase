"""Remembers every verdict, so nobody can ask the judge again until it says yes.

A model gives different answers to the same question. Whoever may retry until one of them is a pass has no
judge at all. The way forward after a no is a changed draft, which is a new question.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from decision_engine.judge.reads import CHECKS


def question_key(draft: str, source: str) -> str:
    """Same draft, source and checks: same question. Extra spaces or blank lines do not make a new one."""
    parts = [" ".join(draft.split()), " ".join(source.split()), CHECKS]
    return hashlib.sha256(json.dumps(parts).encode("utf-8")).hexdigest()


class Ledger:
    """One JSON line per verdict, only ever added to. A damaged file raises an error and is never skipped."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def find(self, key: str) -> dict[str, Any] | None:
        """The first verdict given on this question, if there is one."""
        if not self._path.exists():
            return None
        entries = map(json.loads, self._path.read_text(encoding="utf-8").splitlines())
        return next((entry["verdict"] for entry in entries if entry["question"] == key), None)

    def add(self, key: str, verdict: dict[str, Any]) -> None:
        with self._path.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"question": key, "verdict": verdict}) + "\n")
