"""Graph search: from the passages found first, one step along a shared name to passages nobody searched for.

"Which yard overhauls the boat on the island route?" needs two passages, and the one with the answer never
mentions the route. The boat's name connects them.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# A name that is almost everywhere connects everything with everything, so it is not followed.
MAX_PASSAGES_PER_NAME = 12


@dataclass(frozen=True)
class Link:
    """`start` is the passage the step began from, `strength` grows with the number of shared names."""

    start: str
    strength: float


class Links:
    def __init__(self, names_in: Mapping[str, frozenset[str]]) -> None:
        self._names_in = names_in
        self._passages_with: dict[str, list[str]] = defaultdict(list)
        for passage_id, names in names_in.items():
            for name in names:
                self._passages_with[name].append(passage_id)

    def from_passages(self, starts: Sequence[str]) -> dict[str, list[Link]]:
        """For each passage one step away: the links that lead to it, strongest first."""
        reached: dict[str, list[Link]] = defaultdict(list)
        for start in starts:
            names = [n for n in self._names_in[start] if len(self._passages_with[n]) <= MAX_PASSAGES_PER_NAME]
            shared = defaultdict(int)
            for name in names:
                for passage_id in self._passages_with[name]:
                    shared[passage_id] += passage_id != start
            for passage_id, count in shared.items():
                if count:
                    reached[passage_id].append(Link(start, min(1.0, 0.5 + 0.15 * count)))
        return {
            passage_id: sorted(links, key=lambda link: (-link.strength, starts.index(link.start)))
            for passage_id, links in reached.items()
        }
