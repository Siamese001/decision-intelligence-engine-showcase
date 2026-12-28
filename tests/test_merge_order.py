"""The merge plan, checked on small real git repositories, and the file leases."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from decision_engine.build_side import trial_merges
from decision_engine.build_side.leases import FileLeases, LeaseRefused
from decision_engine.build_side.merge_order import MAX_BRANCHES, Branch, plan_merges
from decision_engine.build_side.trial_merges import GitFailed, TrialMerges, run_git

LINES = [f"line {number}" for number in range(12)]
FORTY = [f"sentence number {number} about something else" for number in range(40)]


def changed(*numbers, lines=LINES, by="x"):
    """The lines, with some of them rewritten."""
    return "\n".join(f"{by} rewrote {n}" if n in numbers else line for n, line in enumerate(lines)) + "\n"


def build(folder: Path, branches, main=None, main_later=None) -> Path:
    """A repository. `branches` maps a name to (the branch it starts from, {file: text, or None to delete}).

    `main_later` is what main gets after all branches have started.
    """
    repo = folder / "repo"
    repo.mkdir()
    run_git(repo, "init", "--quiet", "--initial-branch=main")
    commits = [
        ("main", "", main or {"a.txt": changed()}),
        *((name, *rest) for name, rest in branches.items()),
    ]
    if main_later:
        commits.append(("main", "", main_later))
    commands = ""
    for name, start, files in commits:
        commands += f"commit refs/heads/{name}\ncommitter Test <test@example.invalid> 0 +0000\ndata 0\n"
        commands += f"from refs/heads/{start}\n" if start else ""
        for file, text in files.items():
            size = len((text or "").encode())
            commands += f"D {file}\n" if text is None else f"M 644 inline {file}\ndata {size}\n{text}\n"
    run_git(repo, "fast-import", "--quiet", text=commands)
    return repo


def plan(repo: Path, *queue, leases=None):
    branches = [Branch(entry) if isinstance(entry, str) else entry for entry in queue]
    result = plan_merges(branches, repo, leases or FileLeases(repo.parent / "leases.sqlite"))
    return [v.branch for v in result.lands], {v.branch: v.why for v in result.goes_back}, result


def test_one_big_branch_does_not_send_two_small_ones_back(tmp_path):
    repo = build(
        tmp_path,
        {
            "big": ("main", {"a.txt": changed(*range(12), by="big")}),
            "small-1": ("main", {"a.txt": changed(2)}),
            "small-2": ("main", {"a.txt": changed(8)}),
        },
    )
    lands, goes_back, _ = plan(repo, "big", "small-1", "small-2")
    assert lands == ["small-1", "small-2"]
    assert goes_back["big"].startswith("clashes with small-1 and small-2 in a.txt; landing it first")


def test_between_two_equals_the_one_that_came_first_wins(tmp_path):
    repo = build(tmp_path, {name: ("main", {"a.txt": changed(5, by=name)}) for name in ("first", "second")})
    assert plan(repo, "first", "second")[0] == ["first"]
    assert plan(repo, "second", "first")[0] == ["second"]


def test_branches_that_do_not_clash_keep_the_order_of_the_queue(tmp_path):
    repo = build(tmp_path, {name: ("main", {f"{name}.txt": "new\n"}) for name in "cab"})
    assert plan(repo, *"cab")[0] == ["c", "a", "b"]


def test_a_needed_branch_lands_first(tmp_path):
    repo = build(tmp_path, {name: ("main", {f"{name}.txt": "new\n"}) for name in "ab"})
    lands, _, result = plan(repo, Branch("a", needs=("b",)), "b")
    assert lands == ["b", "a"]
    assert result.lands[1].why == "after b, which it builds on"


def test_a_branch_started_from_another_waits_for_it_without_being_told(tmp_path):
    repo = build(tmp_path, {"base": ("main", {"b.txt": "new\n"}), "top": ("base", {"c.txt": "new\n"})})
    assert plan(repo, "top", "base")[0] == ["base", "top"]


def test_work_cannot_slip_in_with_a_branch_built_on_refused_work(tmp_path):
    repo = build(tmp_path, {"base": ("main", {"b.txt": "new\n"}), "top": ("base", {"c.txt": "new\n"})})
    leases = FileLeases(tmp_path / "leases.sqlite")
    leases.take("somebody-else", ["b.txt"])
    lands, goes_back, _ = plan(repo, "top", "base", leases=leases)
    assert lands == []
    assert goes_back["base"] == "b.txt is leased by somebody-else"
    assert "b.txt" in goes_back["top"] or "base" in goes_back["top"]


@pytest.mark.parametrize("needs", [("a",), ("unknown",)])
def test_a_need_that_can_never_be_met_is_refused(tmp_path, needs):
    repo = build(tmp_path, {name: ("main", {f"{name}.txt": "new\n"}) for name in "abc"})
    lands, goes_back, _ = plan(repo, Branch("a", needs=("b",)), Branch("b", needs=needs), "c")
    assert lands == ["c"]
    assert set(goes_back) == {"a", "b"}


def test_a_need_that_is_already_on_main_is_met(tmp_path):
    repo = build(tmp_path, {"a": ("main", {"b.txt": "new\n"})})
    run_git(repo, "branch", "done", "main")
    assert plan(repo, Branch("a", needs=("done",)))[0] == ["a"]


def test_a_branch_that_clashes_with_main_goes_back(tmp_path):
    branches = {"old": ("main", {"a.txt": changed(5, by="old")}), "other": ("main", {"b.txt": "new\n"})}
    repo = build(tmp_path, branches, main_later={"a.txt": changed(5, by="main")})
    lands, goes_back, _ = plan(repo, "old", "other")
    assert (lands, goes_back) == (["other"], {"old": "clashes with main in a.txt"})


def test_three_branches_that_clash_only_together_do_not_all_land(tmp_path):
    """One moves a file, two edit it. After two of them git no longer sees that it is the same file."""
    text = changed(lines=FORTY)
    branches = {
        "moves": ("main", {"a.txt": None, "b.txt": changed(*range(0, 14), lines=FORTY)}),
        "edits": ("main", {"a.txt": changed(*range(16, 30), lines=FORTY)}),
        "fixes": ("main", {"a.txt": changed(38, lines=FORTY)}),
    }
    repo = build(tmp_path, branches, main={"a.txt": text})
    git = TrialMerges(repo, list(branches))
    tips = git.tips
    pairs = [("moves", "edits"), ("moves", "fixes"), ("edits", "fixes")]
    assert not any(trial.clashes for trial in git.try_pairs([(tips[a], tips[b]) for a, b in pairs]))
    lands, goes_back, _ = plan(repo, "moves", "edits", "fixes")
    assert lands == ["moves", "edits"]
    assert "several branches together" in goes_back["fixes"]
    # Known gap: another order would have saved it, and the plan does not go looking for that order.
    assert plan(repo, "moves", "fixes", "edits")[0] == ["moves", "fixes", "edits"]


def test_the_plan_moves_nothing(tmp_path):
    repo = build(tmp_path, {"a": ("main", {"a.txt": changed(1)}), "b": ("main", {"a.txt": changed(9)})})
    before = run_git(repo, "for-each-ref")
    result = plan(repo, "a", "b")[2]
    assert run_git(repo, "for-each-ref") == before
    assert result.main in before[1]
    assert not (repo / "a.txt").exists()  # nothing was checked out either


def test_a_branch_that_does_not_exist_is_an_error_and_not_a_clean_merge(tmp_path):
    with pytest.raises(GitFailed):
        plan(build(tmp_path, {}), "missing")


def test_a_git_command_that_fails_raises(tmp_path):
    with pytest.raises(GitFailed, match="merge-tree"):
        run_git(build(tmp_path, {}), "merge-tree", "--write-tree", "main", "missing")


@pytest.mark.parametrize("answer", ["", "0\0some-tree\0\0"])
def test_an_answer_from_git_that_does_not_add_up_is_not_a_clean_merge(tmp_path, monkeypatch, answer):
    """No answer at all, or a failed merge that names no file."""
    git = TrialMerges(build(tmp_path, {}), [])
    monkeypatch.setattr(trial_merges, "run_git", lambda *arguments, **options: (0, answer))
    with pytest.raises(GitFailed):
        git.try_pairs([(git.main, git.main)])


def test_a_hook_that_points_git_elsewhere_changes_nothing(tmp_path, monkeypatch):
    repo = build(tmp_path, {"a": ("main", {"a.txt": changed(1)})})
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "another-repository"))
    assert plan(repo, "a")[0] == ["a"]


def test_queues_that_are_too_long_or_name_a_branch_twice_are_refused(tmp_path):
    for queue in (["a", "a"], [f"b{number}" for number in range(MAX_BRANCHES + 1)]):
        with pytest.raises(ValueError):
            plan(tmp_path / "never-looked-at", *queue)


# Leases


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def leases(tmp_path, clock):
    return FileLeases(tmp_path / "leases.sqlite", clock)


def test_a_leased_file_is_refused_to_others_with_the_name_of_the_holder(leases):
    leases.take("a", ["core.py"])
    with pytest.raises(LeaseRefused, match=r"core\.py is held by a"):
        leases.take("b", ["core.py"])


def test_all_files_or_none(leases):
    leases.take("a", ["core.py"])
    with pytest.raises(LeaseRefused):
        leases.take("b", ["aaa.py", "core.py", "zzz.py"])
    leases.take("c", ["aaa.py", "zzz.py"])  # b holds neither


def test_a_lease_runs_out(leases, clock):
    leases.take("a", ["core.py"], minutes=15)
    clock.now += 15 * 60 - 1
    assert leases.held_by_others("b", ["core.py"]) == {"core.py": "a"}
    clock.now += 1
    leases.take("b", ["core.py"])


def test_taking_a_lease_again_renews_it(leases, clock):
    leases.take("a", ["core.py"])
    clock.now += 14 * 60
    leases.take("a", ["core.py"])
    clock.now += 14 * 60
    assert leases.held_by_others("b", ["core.py"]) == {"core.py": "a"}


def test_giving_back_frees_only_your_own(leases):
    leases.take("a", ["one.py"])
    leases.take("b", ["two.py"])
    leases.give_back("a")
    assert leases.held_by_others("c", ["one.py", "two.py"]) == {"two.py": "b"}


def test_two_spellings_of_a_file_are_one_file(leases):
    leases.take("a", ["src/core.py"])
    assert leases.held_by_others("b", ["./src/../src/core.py"])


@pytest.mark.parametrize("file", ["/etc/hosts", "../other/core.py", "..", ".", ""])
def test_a_path_outside_the_repository_is_refused(leases, file):
    with pytest.raises(ValueError):
        leases.take("a", [file])


@pytest.mark.parametrize("minutes", [0, -1, float("nan")])
def test_a_lease_needs_a_real_time(leases, minutes):
    with pytest.raises(ValueError):
        leases.take("a", ["core.py"], minutes)


def test_looking_and_taking_is_one_step(tmp_path):
    """While one agent is between looking and taking, another cannot even look."""
    path = tmp_path / "leases.sqlite"
    first, second = FileLeases(path), sqlite3.connect(path, isolation_level=None, timeout=0)
    with first._only_one(), pytest.raises(sqlite3.OperationalError, match="locked"):
        second.execute("BEGIN IMMEDIATE")
    second.close()
