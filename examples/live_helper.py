"""A helper in a live meeting: when it speaks, and six times it had better not.

    python3 examples/live_helper.py

A line is spoken only when it repeats a statement on file word for word. When one word is dropped, such as the
"yet" in "have yet to be tested", the helper stays silent and names it.

There is no sound and no live model here. The remarks are typed below, the model's suggestions come from
data/live_replies.json, and the company is made up.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from decision_engine.live.helper import LiveHelper
from decision_engine.live.speak_gate import Statement
from decision_engine.saved_model import SavedReplies

ON_FILE = (
    Statement("contract-2030", "The kiosk contract costs $42,000 a year.", replaced_by="contract-2031"),
    Statement("contract-2030", "The kiosk contract starts on 1 May 2030.", replaced_by="contract-2031"),
    Statement("contract-2031", "The kiosk contract costs $48,000 a year."),
    Statement("contract-2031", "The kiosk contract starts on 1 May 2031."),
    Statement("handover-note", "Harbour operations looks after the new kiosks."),
    Statement("meeting-2031-04-08", "The card readers have yet to be tested in heavy rain."),
    Statement("meeting-2031-04-08", "The old kiosks stay switched on until that test is done."),
)
# Each remark, and how sure the speech recognition was of it.
REMARKS = (
    ("What do we pay for the kiosks now?", 0.95),
    ("And from when?", 0.91),
    ("Who looks after them?", 0.93),
    ("They passed the rain test, right?", 0.90),
    ("So can the old kiosks go?", 0.92),
    ("What if one breaks, who pays?", 0.94),
    ("Can the supplier count on us for longer?", 0.96),
    ("And the thing with the, you know?", 0.41),
)


def main() -> None:
    model = SavedReplies(ROOT / "examples" / "data" / "live_replies.json")
    helper = LiveHelper(model, ON_FILE)
    print(f"Tarrowmist Ferries is a made-up company.\n{model.about}")
    print("The helper repeats a statement on file word for word, or it says nothing and gives the reason.")
    spoken = 0
    for remark, heard in REMARKS:
        decision = helper.hear(remark, heard)
        print(f'\nSomebody: "{remark}"')
        if decision.silence is None:
            spoken += 1
            print(f'Helper:   "{decision.say}" [{", ".join(decision.sources)}]')
        else:
            detail = f": {decision.detail}" if decision.detail else ""
            print(f"(silent)  {decision.silence.value}{detail}")
    print(f"\nSpoke {spoken} of {len(REMARKS)} times, with {len(model.calls)} model calls.")


if __name__ == "__main__":
    main()
