"""Judges a draft in up to three steps and stops at the first one that fails it.

Checks in code come first because they are free. The comparison with the source comes next because it is
the read that stops most bad drafts in the full system. The first-time reader is paid for only when both
found nothing: on a draft that already failed, a second opinion changes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from decision_engine.judge.evidence import Finding, UnusableReply, weigh
from decision_engine.judge.free_checks import figures_not_in_source
from decision_engine.judge.ledger import Ledger, question_key
from decision_engine.judge.reads import checks_prompt, first_time_reader_prompt
from decision_engine.saved_model import Model


@dataclass(frozen=True)
class Verdict:
    """`calls` lists the model reads that ran. `repeated` means the judge was not asked this time."""

    passed: bool
    reasons: tuple[str, ...]
    proven: tuple[Finding, ...] = ()
    ignored: tuple[Finding, ...] = ()
    calls: tuple[str, ...] = ()
    repeated: bool = False


class Judge:
    def __init__(self, model: Model, ledger_path: Path) -> None:
        self._model = model
        self._ledger = Ledger(ledger_path)

    def review(self, draft: str, source: str) -> Verdict:
        """Judge a draft once. The same draft and source get the first verdict back, without a model call."""
        key = question_key(draft, source)
        earlier = self._ledger.find(key)
        if earlier is not None:
            return replace(_from_record(earlier), calls=(), repeated=True)
        verdict = self._ask(draft, source)
        self._ledger.add(key, _to_record(verdict))
        return verdict

    def _ask(self, draft: str, source: str) -> Verdict:
        unknown = figures_not_in_source(draft, source)
        if unknown:
            return Verdict(False, (f"figures the meeting never mentions: {', '.join(unknown)}",))
        result = weigh(self._model("checks", checks_prompt(draft, source)), draft, source)
        if not result.passed:
            reasons = tuple(f"{name}: {why}" for name, why in result.failed_checks.items())
            proven = tuple(f"{f.check}: {f.problem}" for f in result.proven)
            return Verdict(False, reasons + proven, result.proven, result.ignored, ("checks",))
        reader = self._model("first_time_reader", first_time_reader_prompt(draft))
        calls = ("checks", "first_time_reader")
        if reader.get("verdict") not in ("FIT", "NOT_FIT"):
            raise UnusableReply("the first-time reader gave no verdict")
        passed = reader["verdict"] == "FIT"
        reasons = () if passed else (f"a first-time reader could not act on it: {reader.get('reason')}",)
        return Verdict(passed, reasons, (), result.ignored, calls)


def _to_record(verdict: Verdict) -> dict:
    findings = {name: [vars(f) for f in getattr(verdict, name)] for name in ("proven", "ignored")}
    return {"passed": verdict.passed, "reasons": verdict.reasons, "calls": verdict.calls, **findings}


def _from_record(record: dict) -> Verdict:
    proven, ignored = (tuple(Finding(**f) for f in record[name]) for name in ("proven", "ignored"))
    return Verdict(record["passed"], tuple(record["reasons"]), proven, ignored)
