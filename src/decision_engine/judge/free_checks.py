"""Checks that need no model. They run first, because a judge should not be paid to look things up."""

from __future__ import annotations

import re

_FIGURE = re.compile(r"\$?\d+(?:[.,:]\d+)*%?")


def figures_not_in_source(draft: str, source: str) -> list[str]:
    """Amounts, dates and counts in the draft that the source never mentions.

    This finds invented figures only. A real figure used in the wrong place passes, and is the judge's job.
    """
    known = set(_FIGURE.findall(source))
    return [figure for figure in dict.fromkeys(_FIGURE.findall(draft)) if figure not in known]
