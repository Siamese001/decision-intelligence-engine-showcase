"""Lets past answers move the confidence of the same options next time.

Each option starts with the model's own confidence, worth four answers. A person picking it counts as one
answer for it, and as one against each option they passed over (a Beta-binomial update). So an answer that
agrees with the model can settle a close call the next time. One that goes against the model first makes it
less sure, and it keeps asking until enough people have said the same.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from decision_engine.human_gate.when_to_ask import Option

MODEL_CONFIDENCE_COUNTS_AS = 4.0
# History alone can never make an option certain or impossible.
LOWEST, HIGHEST = 0.05, 0.95


@dataclass(frozen=True)
class Answer:
    """`by_person` is False when the agent decided alone; such answers teach nothing (see `adjust`)."""

    question_id: str
    topic: str
    chosen: str
    passed_over: tuple[str, ...]
    by_person: bool


def adjust(
    options: Sequence[Option], answers: Iterable[Answer], *, topic: str, question_id: str | None = None
) -> list[Option]:
    """Return the options with confidences updated by what people chose before on this topic.

    Three things are left out, because each would let the agent talk itself into confidence: its own
    automatic decisions, the same answer recorded twice, and the answer to the question being asked now.
    """
    usable = {
        answer.question_id: answer
        for answer in answers
        if answer.by_person and answer.topic == topic and answer.question_id != question_id
    }
    return [_adjust_one(option, list(usable.values())) for option in options]


def _adjust_one(option: Option, answers: list[Answer]) -> Option:
    chosen = sum(option.value == answer.chosen for answer in answers)
    passed_over = sum(option.value in answer.passed_over for answer in answers)
    if not chosen + passed_over:
        return option
    weight = MODEL_CONFIDENCE_COUNTS_AS
    confidence = (option.confidence * weight + chosen) / (weight + chosen + passed_over)
    return replace(option, confidence=round(min(HIGHEST, max(LOWEST, confidence)), 4))
