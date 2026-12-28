"""Five coding agents finish at the same time. Which branches land, in which order, and which go back?

    python3 examples/merge_order.py

Needs git 2.39 or later. The merges are real, in a temporary repository that is deleted at the end. The
agents are not: this script makes their branches. The company is made up.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from decision_engine.build_side.leases import FileLeases, LeaseRefused
from decision_engine.build_side.merge_order import Branch, plan_merges
from decision_engine.build_side.trial_merges import run_git

SCREEN, SETTINGS = "screen.txt", "settings.txt"
START = {
    SCREEN: [
        "Welcome",
        "",
        "Adult: full price",
        "Child: half price",
        "",
        "",
        "Open from eight to six",
        "",
        "Bye",
    ],
    SETTINGS: ["brightness = low", "", "", "language = English"],
}


# Each agent's branch: where it started, the file it changes, and the new text of some lines.
BRANCHES = {
    "new-design": (
        "main",
        SCREEN,
        {number: f"New design, line {number}" for number in range(len(START[SCREEN]))},
    ),
    "family-price": ("main", SCREEN, {3: "Child: free"}),
    "family-price-hint": ("family-price", SCREEN, {0: "Welcome. Children travel free"}),
    "summer-hours": ("main", SCREEN, {6: "Open from six to ten"}),
    "more-languages": ("main", SETTINGS, {3: "language = English, Welsh"}),
}
FIRST_COME = ("new-design", "family-price-hint", "family-price", "summer-hours", "more-languages")


def make_repository(repo: Path) -> None:
    """Write main and all branches in one go, in the format `git fast-import` reads."""
    run_git(repo, "init", "--quiet", "--initial-branch=main")
    contents = {"main": START}
    commands = [_commit("main", START)]
    for name, (start, file, new_lines) in BRANCHES.items():
        lines = [new_lines.get(number, line) for number, line in enumerate(contents[start][file])]
        contents[name] = {**contents[start], file: lines}
        commands.append(_commit(name, {file: lines}, start))
    run_git(repo, "fast-import", "--quiet", text="".join(commands))


def _commit(branch: str, contents: dict[str, list[str]], start: str = "") -> str:
    files = [
        f"M 644 inline {file}\n{_data(chr(10).join(lines) + chr(10))}" for file, lines in contents.items()
    ]
    return "".join(
        (
            f"commit refs/heads/{branch}\n",
            f"committer Example agent <agent@example.invalid> 0 +0000\n{_data(branch)}",
            f"from refs/heads/{start}\n" if start else "",
            *files,
        )
    )


def _data(text: str) -> str:
    return f"data {len(text.encode('utf-8'))}\n{text}\n"


def main() -> None:
    print("Tarrowmist Ferries is a made-up company. The merges below are real, in a temporary repository.")
    with tempfile.TemporaryDirectory() as folder:
        repo = Path(folder) / "kiosk"
        repo.mkdir()
        make_repository(repo)
        leases = FileLeases(Path(folder) / "leases.sqlite")

        print("\nWhile the agents work")
        leases.take("night-mode", [SETTINGS])
        print(f"   night-mode leases {SETTINGS} and is not finished yet.")
        try:
            leases.take("more-languages", [SCREEN, SETTINGS])
        except LeaseRefused as refusal:
            print(f"   more-languages asks for {SCREEN} and {SETTINGS}. It gets neither: {refusal}.")

        print("\nThe queue, first come first served")
        print(f"   {', '.join(FIRST_COME)}")

        plan = plan_merges([Branch(name) for name in FIRST_COME], repo, leases)
        print("\nThe plan")
        for number, verdict in enumerate(plan.lands, start=1):
            print(f"   {number}. {verdict.branch}: {verdict.why}")
        for verdict in plan.goes_back:
            print(f"   goes back: {verdict.branch}: {verdict.why}")
        same = run_git(repo, "rev-parse", "main")[1].strip() == plan.main
        print(f"\nThis was a rehearsal. Main {'is where it was' if same else 'has moved, so plan again'}.")


if __name__ == "__main__":
    main()
