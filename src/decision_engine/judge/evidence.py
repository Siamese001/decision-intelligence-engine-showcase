"""Decides which of the judge's objections count. Code decides this, not the judge.

An objection is proven if its quotes are really there: from the draft and the source if something is
wrong, from the source if something is missing. A proven one stops the draft, even if the judge ticked the
same check as fine. One of the two is a mistake, and the mistakes do not weigh the same: stopping a good
draft costs one more round, passing a bad one hands the error to a reader.

Without proof the tick decides. A no stops the draft, with one exception: every objection behind it rests
on a quote that appears nowhere. Judges make those up, and counting them would stop good drafts for ever.
They are set aside but kept in the verdict as `ignored`. A check without an answer stops the draft as
well, and so does a yes that cannot quote the draft.

Code checks that quotes are real. Whether two real quotes contradict each other stays the judge's word.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from decision_engine.judge.reads import CHECKS
from decision_engine.quotes import MIN_QUOTE_WORDS, appears_in, quote_is_in

WRONG, MISSING, NOTE = "WRONG", "MISSING", "NOTE"


class UnusableReply(ValueError):
    """The judge did not answer in the agreed form, so there is no verdict to record."""


@dataclass(frozen=True)
class Finding:
    check: str
    kind: str
    draft_quote: str
    source_quote: str
    problem: str


@dataclass(frozen=True)
class ChecksResult:
    """`failed_checks` maps a check to the reason it counts as a no. `ignored` holds unproven objections."""

    failed_checks: Mapping[str, str]
    proven: tuple[Finding, ...]
    ignored: tuple[Finding, ...]

    @property
    def passed(self) -> bool:
        return not self.failed_checks and not self.proven


def weigh(reply: Mapping[str, Any], draft: str, source: str) -> ChecksResult:
    """Turn the judge's reply into a result, after looking up every quote in it."""
    answers, findings = _parse(reply)
    proven = tuple(f for f in findings if _is_proven(f, draft, source))
    ignored = tuple(f for f in findings if f.kind != NOTE and f not in proven)
    failed = {}
    for name in CHECKS:
        answer = answers.get(name)
        if not isinstance(answer, Mapping):
            failed[name] = "the judge did not answer"
        elif answer.get("answer") == "YES":
            if not quote_is_in(str(answer.get("quote", "")), draft):
                failed[name] = "answered yes without a real quote from the draft"
        else:
            filed = [f for f in findings if f.check == name]
            standing = [f for f in filed if not _is_made_up(f, draft, source)]
            if standing or not filed:
                failed[name] = _reason_for_no(standing, proven)
    return ChecksResult(failed, proven, ignored)


def _reason_for_no(standing: Sequence[Finding], proven: Sequence[Finding]) -> str:
    """Goes back to the writer of the draft, so it has to say what the judge had in mind."""
    if not standing or any(finding in proven for finding in standing):
        return "answered no"  # the proven findings are listed next to it
    too_short = f"with quotes under {MIN_QUOTE_WORDS} words"
    problems = (f"{'only a note' if f.kind == NOTE else too_short}: {f.problem}" for f in standing)
    return f"answered no, {'; '.join(problems)}"


def _parse(reply: Mapping[str, Any]) -> tuple[Mapping[str, Any], Sequence[Finding]]:
    answers, raw_findings = reply.get("checks"), reply.get("findings")
    if not isinstance(answers, Mapping) or not isinstance(raw_findings, list):
        raise UnusableReply("the reply needs 'checks' and 'findings'")
    try:
        findings = [Finding(**{k: str(v) for k, v in item.items()}) for item in raw_findings]
    except (AttributeError, TypeError) as error:
        raise UnusableReply(f"a finding is not in the agreed form: {error}") from error
    # An unknown word is not skipped: a real error filed as "Wrong" would disappear without a trace.
    for finding in findings:
        if finding.kind not in (WRONG, MISSING, NOTE) or finding.check not in CHECKS:
            raise UnusableReply(f"unknown kind or check in a finding: {finding.kind}, {finding.check}")
    for name, answer in answers.items():
        if isinstance(answer, Mapping) and answer.get("answer") not in ("YES", "NO"):
            raise UnusableReply(f"the answer to '{name}' is neither YES nor NO")
    return answers, findings


def _is_proven(finding: Finding, draft: str, source: str) -> bool:
    quotes = _quotes_it_rests_on(finding, draft, source)
    return bool(quotes) and all(quote_is_in(quote, text) for quote, text in quotes)


def _is_made_up(finding: Finding, draft: str, source: str) -> bool:
    """A missing quote is not a made-up one: for a claim nobody made, the source has nothing to quote."""
    quotes = _quotes_it_rests_on(finding, draft, source)
    return any(quote.strip() and not appears_in(quote, text) for quote, text in quotes)


def _quotes_it_rests_on(finding: Finding, draft: str, source: str) -> list[tuple[str, str]]:
    """Each quote with the text it has to be in. What the draft leaves out cannot be quoted from it."""
    if finding.kind == NOTE:
        return []
    from_source = (finding.source_quote, source)
    return [from_source] if finding.kind == MISSING else [(finding.draft_quote, draft), from_source]
