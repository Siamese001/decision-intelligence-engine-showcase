"""Runs the demo: one made-up meeting, from what was said to proven facts and cited answers.

Needs Python 3.9 or later and nothing else. No keys, no downloads, no model calls: replies come from
data/saved_replies.json. Everything is written to a temporary folder and deleted at the end.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import search_steps  # these two come after the line above, which lets them find the modules in src and evals
import steps

STEPS = (
    ("Read a meeting and propose facts", steps.read_the_meeting),
    ("Let a judge check the recap", steps.judge_the_recap),
    ("Ask a person when it is a close call", steps.ask_a_person),
    ("Save the approved facts and prove it", steps.save_and_prove),
    ("Refuse and undo bad writes", steps.refuse_bad_writes),
    ("Answer from the newer contract, with its source", search_steps.cite_the_newer_contract),
    ("Stay silent when there is no evidence", search_steps.stay_silent),
    ("Show the results, failures included", search_steps.show_the_results),
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ask", action="store_true", help="answer the question in step 3 yourself")
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        story = steps.start(Path(folder), ask_for_real=arguments.ask)
        print(f"Tarrowmist Ferries is a made-up company.\n{story.model.about}")
        for number, (title, step) in enumerate(STEPS, start=1):
            print(f"\n{number}. {title}")
            step(story)


if __name__ == "__main__":
    main()
