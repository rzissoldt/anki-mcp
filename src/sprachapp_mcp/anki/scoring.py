"""Deterministic learning-state scores derived from locally synced Anki cards."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol


class CardProgress(Protocol):
    """The subset of AnkiCard fields needed by the scorer."""

    queue: int
    type: int
    interval_days: int
    ease_factor: int
    reps: int
    lapses: int
    is_active: bool


@dataclass(frozen=True, slots=True)
class LearningState:
    """A normalized word-level learning state."""

    familiarity: float
    card_count: int
    minimum_card_familiarity: float
    mean_card_familiarity: float


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def score_card(card: CardProgress) -> float:
    """Return familiarity in [0, 1] without interpreting Anki's polymorphic due field."""
    if not card.is_active or card.reps <= 0 or card.type == 0:
        return 0.0

    interval = _clamp(math.log1p(max(card.interval_days, 0)) / math.log1p(365))
    repetitions = _clamp(math.log1p(card.reps) / math.log1p(50))
    retention = _clamp(1.0 - card.lapses / max(card.reps, 1))
    ease = _clamp((card.ease_factor - 1300) / 1700) if card.ease_factor else 0.0
    return _clamp(
        0.45 * interval
        + 0.20 * repetitions
        + 0.20 * retention
        + 0.15 * ease
    )


def aggregate_learning_state(cards: Iterable[CardProgress]) -> LearningState:
    """Aggregate card templates conservatively so a weak card remains visible."""
    scores = [score_card(card) for card in cards if card.is_active]
    if not scores:
        return LearningState(
            familiarity=0.0,
            card_count=0,
            minimum_card_familiarity=0.0,
            mean_card_familiarity=0.0,
        )

    minimum = min(scores)
    mean = sum(scores) / len(scores)
    return LearningState(
        familiarity=_clamp(0.70 * minimum + 0.30 * mean),
        card_count=len(scores),
        minimum_card_familiarity=minimum,
        mean_card_familiarity=mean,
    )
