"""An approval is for one exact change. If anything about that change differs later, the approval is void.

"The user said yes" is not enough. Yes to what? Between the yes and the write, a value can be edited, or
the database can move on so that the same write would now replace something else. So an approval carries a
fingerprint of the change: the fact with its value, source and quote, and the value it would replace.

This guards against changes that slip in. It is not a signature: code that runs in the same process could
still make up an approval.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass

from decision_engine.graph.versions import SavePlan


class ApprovalVoid(PermissionError):
    """The change is not the one that was approved. Nothing has been written."""


@dataclass(frozen=True)
class Approval:
    """Who or what said yes, and the fingerprint of the change they said yes to."""

    by: str
    change: str


@dataclass(frozen=True)
class ApprovedSave:
    """A plan with the approval for exactly that plan. It cannot be created for any other combination."""

    plan: SavePlan
    approval: Approval

    def __post_init__(self) -> None:
        if not self.approval.by.strip():
            raise ApprovalVoid("an approval needs to say who or what gave it")
        if self.approval.change != fingerprint(self.plan):
            raise ApprovalVoid("this is not the change that was approved, so it needs a new approval")


def approve(plan: SavePlan, by: str) -> Approval:
    """Record a yes to this plan and to nothing else."""
    return Approval(by, fingerprint(plan))


def fingerprint(plan: SavePlan) -> str:
    """The same for the same change, different as soon as one character of it differs.

    Whether the source is already recorded is left out: that only says if one more row is needed, and it
    changes when another fact from the same meeting is saved first.
    """
    change = {name: value for name, value in asdict(plan).items() if name != "source_is_new"}
    return hashlib.sha256(json.dumps(change, sort_keys=True).encode("utf-8")).hexdigest()
