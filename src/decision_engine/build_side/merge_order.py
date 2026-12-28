"""Finds an order in which finished branches can land, and says why each one lands or goes back.

The goal is to send as few branches back as possible. When one large branch clashes with two small ones,
landing the large one first costs two agents their work, landing it last costs one. Among equally good
orders the one closest to the queue wins, so nobody is overtaken without a reason.

That holds for branches that clash in pairs. When three clash although each two of them fit, the last of them
goes back, even if some other order might have saved it.

This is a plan. It moves no branch, and it only holds while main and the branches stay where they were. A
merge without clashes says nothing about whether the code still works; tests have to run after every landing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from pathlib import Path

from decision_engine.build_side.leases import FileLeases
from decision_engine.build_side.trial_merges import Trial, TrialMerges

# Every possible set of landed branches is looked at, and their number doubles with each branch.
MAX_BRANCHES = 12

Clashes = Mapping[str, Mapping[str, tuple[str, ...]]]  # branch, the other branch, the files


@dataclass(frozen=True)
class Branch:
    """`needs` names branches that have to be on main first."""

    name: str
    needs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Verdict:
    branch: str
    why: str


@dataclass(frozen=True)
class Plan:
    """`main` and `tips` are the commits this plan was made for."""

    main: str
    tips: Mapping[str, str]
    lands: tuple[Verdict, ...]
    goes_back: tuple[Verdict, ...]


def plan_merges(queue: Sequence[Branch], repo: Path, leases: FileLeases, main: str = "main") -> Plan:
    names = [branch.name for branch in queue]
    if len(names) > MAX_BRANCHES or len(set(names)) < len(names):
        raise ValueError(f"plan at most {MAX_BRANCHES} branches at a time, each of them once")
    git = TrialMerges(repo, names, main)
    onto_main = git.try_pairs([(git.main, tip) for tip in git.tips.values()])
    files = dict(zip(names, git.changed_files(onto_main)))
    # A branch started from another one brings that one's work along, whether it says so or not.
    ready = [Branch(b.name, tuple(dict.fromkeys((*b.needs, *git.started_from(b.name))))) for b in queue]
    refused = _refused_whatever_the_order(dict(zip(names, onto_main)), files, leases)
    ready = _without(refused, ready, git)
    clashes = _clashes_between_two([branch.name for branch in ready], git)
    while True:
        order = _best_order(ready, clashes)
        clash = _rehearse(order, git)
        if clash is None:
            break
        refused[clash.branch] = clash.why
        ready = _without(refused, ready, git)
    landed = [branch.name for branch in order]
    refused.update({b.name: _why_not_now(b, landed, clashes) for b in ready if b.name not in landed})
    return Plan(
        git.main,
        git.tips,
        tuple(Verdict(b.name, _why_now(b, landed[:number], files)) for number, b in enumerate(order)),
        tuple(Verdict(name, refused[name]) for name in names if name in refused),
    )


def _refused_whatever_the_order(
    onto_main: Mapping[str, Trial], files: Mapping[str, frozenset[str]], leases: FileLeases
) -> dict[str, str]:
    refused: dict[str, str] = {}
    for name, trial in onto_main.items():
        held = leases.held_by_others(name, files[name])
        if trial.clashes:
            refused[name] = f"clashes with main in {_listed(trial.clashes)}"
        elif held:
            refused[name] = "; ".join(f"{file} is leased by {holder}" for file, holder in held.items())
        elif not files[name]:
            refused[name] = "changes nothing compared with main"
    return refused


def _without(refused: dict[str, str], queue: Sequence[Branch], git: TrialMerges) -> list[Branch]:
    """The branches that can still land. Whatever needs a refused or unknown branch is refused too."""
    can_land: list[Branch] = []
    waiting = [branch for branch in queue if branch.name not in refused]
    queued = {branch.name for branch in queue}
    while True:
        there = {branch.name for branch in can_land}
        next_ones = [
            branch
            for branch in waiting
            if all(need in there or (need not in queued and git.is_on_main(need)) for need in branch.needs)
        ]
        if not next_ones:
            break
        can_land += next_ones
        waiting = [branch for branch in waiting if branch not in next_ones]
    for branch in waiting:
        missing = [need for need in branch.needs if need not in there]
        refused[branch.name] = f"needs {_listed(missing)}, which cannot land before it"
    return [branch for branch in queue if branch in can_land]


def _clashes_between_two(names: Sequence[str], git: TrialMerges) -> Clashes:
    found: dict[str, dict[str, tuple[str, ...]]] = {name: {} for name in names}
    pairs = list(combinations(names, 2))
    for (one, other), trial in zip(pairs, git.try_pairs([(git.tips[a], git.tips[b]) for a, b in pairs])):
        if trial.clashes:
            found[one][other] = found[other][one] = trial.clashes
    return found


def _best_order(ready: Sequence[Branch], clashes: Clashes) -> list[Branch]:
    """The longest order without a clash between two. What can follow a set of branches is worked out once."""
    position = {branch.name: number for number, branch in enumerate(ready)}
    needs = [{position[need] for need in branch.needs if need in position} for branch in ready]
    enemies = [{position[other] for other in clashes[branch.name] if other in position} for branch in ready]

    @cache
    def best_after(landed: frozenset[int]) -> tuple[int, ...]:
        orders = [
            (number, *best_after(landed | {number}))
            for number in range(len(ready))
            if number not in landed and needs[number] <= landed and not enemies[number] & landed
        ]
        return min(orders, key=lambda order: (-len(order), order), default=())

    return [ready[number] for number in best_after(frozenset())]


def _rehearse(order: Sequence[Branch], git: TrialMerges) -> Verdict | None:
    """Merge the whole order in a trial. Three branches can clash although each two of them fit."""
    tip = git.main
    for branch in order:
        trial = git.try_pairs([(tip, git.tips[branch.name])])[0]
        if trial.clashes:
            return Verdict(branch.name, f"clashes in {_listed(trial.clashes)} with several branches together")
        if branch is not order[-1]:  # nothing is tried on top of the last one
            tip = git.commit(trial, onto=tip, branch=branch.name)
    return None


def _why_now(branch: Branch, before: Sequence[str], files: Mapping[str, frozenset[str]]) -> str:
    if branch.needs:
        return f"after {_listed(branch.needs)}, which it builds on"
    if not before:
        return "nothing lands before it"
    sharing = [name for name in before if files[name] & files[branch.name]]
    if not sharing:
        return "shares no file with a branch before it"
    shared = sorted({file for name in sharing for file in files[name] & files[branch.name]})
    return f"also changes {_listed(shared)}, like {_listed(sharing)}, but in another place"


def _why_not_now(branch: Branch, landed: Sequence[str], clashes: Clashes) -> str:
    missing = [need for need in branch.needs if need in clashes and need not in landed]
    if missing:
        return f"needs {_listed(missing)}, which goes back"
    others = [name for name in landed if name in clashes[branch.name]]
    shared = sorted({file for name in others for file in clashes[branch.name][name]})
    why = f"clashes with {_listed(others)} in {_listed(shared)}"
    if len(others) == 1:
        return f"{why}; only one of the two can land now"
    return f"{why}; landing it first would send all of them back"


def _listed(names: Sequence[str]) -> str:
    return " and ".join(part for part in (", ".join(names[:-1]), names[-1]) if part)
