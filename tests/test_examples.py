"""The three examples run as a reader would run them, and tell the story they promise."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STORIES = {
    "bounded_agent": [
        "Ended: done.",
        "Ended: tool limit reached. 'read_contract' would be call 4, the limit is 3.",
        "Ended: no progress.",
        "Ended: tool not allowed. 'send_message'",
        "Ended: hand-off refused.",
        "Ended: not the change that was approved.",
    ],
    "live_helper": [
        "forty-eight thousand dollars a year.",
        "contract-2030 said so, contract-2031 replaced it",
        "it leaves out part of the source: have, yet, to, be. meeting-2031-04-08 says",
        "it leaves out part of the source: until, that, test, is, done. meeting-2031-04-08 says",
        "no source says this: no single statement backs it, the closest one lacks: supplier, pays, repairs",
        "it would commit somebody",
        "not sure what was said",
        "Spoke 2 of 8 times, with 7 model calls.",
    ],
    "merge_order": [
        "It gets neither: settings.txt is held by night-mode.",
        "1. family-price:",
        "2. family-price-hint: after family-price",
        "3. summer-hours:",
        "goes back: new-design: clashes with family-price, family-price-hint and summer-hours",
        "goes back: more-languages: settings.txt is leased by night-mode",
        "Main is where it was.",
    ],
}


@pytest.mark.parametrize("name", STORIES)
def test_example_tells_its_story(name, tmp_path):
    # -S leaves out installed packages, which proves that plain Python is enough.
    command = [sys.executable, "-S", str(ROOT / "examples" / f"{name}.py")]
    result = subprocess.run(command, capture_output=True, text=True, cwd=tmp_path, timeout=60)
    assert result.returncode == 0, result.stderr
    at = 0
    for part in STORIES[name]:
        at = result.stdout.find(part, at)
        assert at >= 0, f"'{part}' is missing or in the wrong place:\n{result.stdout}"
