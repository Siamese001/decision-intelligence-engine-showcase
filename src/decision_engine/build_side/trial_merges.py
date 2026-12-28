"""Tries out merges with git itself, without touching a branch or a working folder.

`git merge-tree` does a real merge and reports the clashes. When a result has to be built upon, it is
stored as a commit that no branch points to. Git clears such commits away later.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

_TRIAL_AUTHOR = ("-c", "user.name=Trial merge", "-c", "user.email=trial@example.invalid")
_MERGE_TREE = ("merge-tree", "--write-tree", "--name-only", "--no-messages")


class GitFailed(RuntimeError):
    """Git could not do what was asked. This is never read as "there is no clash"."""


@dataclass(frozen=True)
class Trial:
    """`tree` is git's id for the merged files. `clashes` are the files git could not merge."""

    tree: str
    clashes: tuple[str, ...] = ()


def run_git(
    repo: Path, *arguments: str, text: str = "", may_return: tuple[int, ...] = (0,)
) -> tuple[int, str]:
    # A git hook sets GIT_DIR and similar for its own repository. They would send this command there.
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    result = subprocess.run(
        ["git", "-C", str(repo), *arguments], input=text.encode("utf-8"), capture_output=True, env=environment
    )
    output = result.stdout.decode("utf-8", "surrogateescape")
    if result.returncode not in may_return:
        raise GitFailed(
            f"git {arguments[0]}: {result.stderr.decode('utf-8', 'replace').strip() or output.strip()}"
        )
    return result.returncode, output


class TrialMerges:
    """A snapshot of main and some branches. Every answer is about the commits they pointed to at the start.

    Needs git 2.39 or later.
    """

    def __init__(self, repo: Path, branches: Sequence[str], main: str = "main") -> None:
        self._repo = repo
        self.main, self._main_tree, *tips = self._ids(
            f"refs/heads/{main}^{{commit}}",
            f"refs/heads/{main}^{{tree}}",
            *(f"refs/heads/{name}^{{commit}}" for name in branches),
        )
        self.tips = dict(zip(branches, tips))
        history = run_git(repo, "rev-list", "--parents", *tips, f"^{self.main}")[1] if tips else ""
        self._parents = {commit: parents for commit, *parents in map(str.split, history.splitlines())}

    def _ids(self, *names: str) -> list[str]:
        return run_git(self._repo, "rev-parse", *names)[1].split()

    def is_on_main(self, name: str) -> bool:
        """False as well for a branch git does not know, since nothing can be built on that."""
        try:
            commit = self._ids(f"refs/heads/{name}^{{commit}}")[0]
        except GitFailed:
            return False
        return (
            run_git(self._repo, "merge-base", "--is-ancestor", commit, self.main, may_return=(0, 1))[0] == 0
        )

    def changed_files(self, trials: Sequence[Trial]) -> list[frozenset[str]]:
        """For each trial merge, the files that would be different on main. One call to git for all."""
        pairs = [f"{self._main_tree} {trial.tree}\n" for trial in trials]
        command = ("diff-tree", "--stdin", "-r", "--name-only", "--no-renames", "-z")
        rest = run_git(self._repo, *command, text="".join(pairs))[1]
        changed = []
        for pair, next_pair in zip(pairs, [*pairs[1:], "\n"]):  # git repeats each pair before its files
            rest = rest.partition(pair)[2]
            changed.append(frozenset(name for name in rest.partition(next_pair)[0].split("\0") if name))
        return changed

    def started_from(self, branch: str) -> list[str]:
        """The other branches whose work this branch contains, so landing it would land them too."""
        inside: set[str] = set()
        to_visit = [self.tips[branch]]
        while to_visit:
            commit = to_visit.pop()
            if commit in self._parents and commit not in inside:
                inside.add(commit)
                to_visit += self._parents[commit]
        return [name for name, tip in self.tips.items() if tip in inside and tip != self.tips[branch]]

    def try_pairs(self, pairs: Sequence[tuple[str, str]]) -> list[Trial]:
        """Merge the two commits of each pair, in one call to git."""
        lines = "".join(f"{one} {other}\n" for one, other in pairs)
        parts = iter(run_git(self._repo, *_MERGE_TREE, "--stdin", text=lines)[1].split("\0"))
        trials = []
        for clean in parts:  # each result is: 1 or 0, the tree, any clashing files, and an empty part
            if clean:
                trials.append(Trial(next(parts), tuple(iter(lambda: next(parts), ""))))
                if (clean == "1") != (not trials[-1].clashes):
                    raise GitFailed("git merge-tree: a merge failed without naming a file")
        if len(trials) != len(pairs):
            raise GitFailed(f"git merge-tree: {len(pairs)} merges asked, {len(trials)} answered")
        return trials

    def commit(self, trial: Trial, onto: str, branch: str) -> str:
        """Store a merge so that the next branch can be tried on top of it."""
        parents = ("-p", onto, "-p", self.tips[branch])
        message = f"Trial merge of {branch}"
        return run_git(self._repo, *_TRIAL_AUTHOR, "commit-tree", trial.tree, *parents, "-m", message)[
            1
        ].strip()
