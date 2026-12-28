"""Stands in for a language model by replaying replies from a file.

A reply is stored under the hash of the exact prompt it answers. If a prompt or its input changes, the
replay stops with an error; it can never hand back an answer to a different question.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Callable

# Any model fits here: a function from (name of the read, prompt) to a parsed JSON reply.
Model = Callable[[str, str], Mapping[str, Any]]


class NoSavedReply(LookupError):
    """No reply was saved for this exact prompt."""


def prompt_key(prompt: str) -> str:
    """The key a saved reply is stored under."""
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


class SavedReplies:
    """A `Model` that reads its answers from disk and counts how often it was asked."""

    def __init__(self, path: Path) -> None:
        document = json.loads(path.read_text(encoding="utf-8"))
        self.about: str = document["about"]
        self.calls: list[str] = []
        self._replies = {(r["read"], r["prompt_sha256"]): r["reply"] for r in document["replies"]}

    def __call__(self, read: str, prompt: str) -> Mapping[str, Any]:
        key = prompt_key(prompt)
        if (read, key) not in self._replies:
            raise NoSavedReply(f"No saved reply for the '{read}' prompt with sha256 {key}.")
        self.calls.append(read)
        return self._replies[(read, key)]
