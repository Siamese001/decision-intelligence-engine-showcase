"""Saves a fact, spoils the fee, and dies before anything is checked. Step 5 runs it as a separate process."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import steps  # after the line above, which lets it find the modules in src

from decision_engine.graph.approval import ApprovedSave, approve
from decision_engine.graph.writer import preview, save_fact


def spoil_and_die(path: Path, approved: ApprovedSave) -> None:
    steps.spoil_the_fee(path, approved)
    os._exit(1)  # ends the process on the spot: no error handling and no clean-up, like a crash


if __name__ == "__main__":
    database = Path(sys.argv[1])
    approval = approve(preview(database, steps.LATE_RISK), by="a person")
    save_fact(database, steps.LATE_RISK, approval, write=spoil_and_die)
