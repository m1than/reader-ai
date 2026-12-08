"""SRV-RECALL FR-RECALL-2: the FSRS scheduler (py-fsrs 6.3.4, REF-RECALL-1) and the replay of a card's
ratings."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Final

import fsrs
from fsrs.scheduler import DEFAULT_PARAMETERS

MAXIMUM_INTERVAL_DAYS: Final = 36500  # bounds.maximum_interval_days (py-fsrs's default)
RATINGS: Final = {
    "again": fsrs.Rating.Again,
    "hard": fsrs.Rating.Hard,
    "good": fsrs.Rating.Good,
    "easy": fsrs.Rating.Easy,
}


def scheduler(retention_percent: int) -> fsrs.Scheduler:
    """Whole-day steps only (no learning or relearning steps) and no fuzz, so a replay is a function of the
    log."""
    return fsrs.Scheduler(
        parameters=DEFAULT_PARAMETERS,
        desired_retention=retention_percent / 100,
        learning_steps=(),
        relearning_steps=(),
        maximum_interval=MAXIMUM_INTERVAL_DAYS,
        enable_fuzzing=False,
    )


def replay(ratings: Iterable[tuple[datetime, str]], schedule: fsrs.Scheduler) -> fsrs.Card | None:
    """Fold (recorded_at, rating) pairs in order through `review_card`; an unknown rating is skipped."""
    card: fsrs.Card | None = None
    for moment, name in ratings:
        rating = RATINGS.get(name)
        if rating is None:
            continue
        # card_id 0: py-fsrs's default id reads the clock and sleeps 1 ms per card
        start = card if card is not None else fsrs.Card(card_id=0)
        card, _ = schedule.review_card(start, rating, review_datetime=moment.astimezone(UTC))
    return card
