"""Spaced repetition: when a card comes back, from how I rated my answers.

FSRS does the scheduling, through py-fsrs. It keeps two numbers for a card:
stability, the days until my chance of recalling it falls to 90%, and
difficulty, from 1 to 10. Times here are Unix seconds.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import fsrs

Rating = Literal["again", "hard", "good", "easy"]

_FSRS_RATINGS: dict[Rating, fsrs.Rating] = {
    "again": fsrs.Rating.Again,
    "hard": fsrs.Rating.Hard,
    "good": fsrs.Rating.Good,
    "easy": fsrs.Rating.Easy,
}

# FSRS's defaults, but for two things. There are no same-day steps, so a card
# comes back in whole days. And no gap gets random fuzz, so the page can say
# exactly when each rating brings a card back.
_scheduler = fsrs.Scheduler(
    learning_steps=(), relearning_steps=(), enable_fuzzing=False
)


@dataclass(frozen=True)
class Schedule:
    # When the card comes back.
    due: int
    # All three are None until my first answer.
    stability: float | None
    difficulty: float | None
    last_review: int | None


def new_schedule(now: int) -> Schedule:
    """A new card is due at once."""
    return Schedule(due=now, stability=None, difficulty=None, last_review=None)


def review(schedule: Schedule, rating: Rating, now: int) -> Schedule:
    """The card's schedule after I rate an answer at `now`."""
    last_review = schedule.last_review
    card = fsrs.Card(
        # py-fsrs only copies the id into its own log, which isn't kept.
        card_id=0,
        # Without steps, a card is in FSRS's review state once it's answered,
        # so the state needs no column of its own.
        state=fsrs.State.Learning if last_review is None else fsrs.State.Review,
        stability=schedule.stability,
        difficulty=schedule.difficulty,
        due=_utc(schedule.due),
        last_review=None if last_review is None else _utc(last_review),
    )
    card, _ = _scheduler.review_card(card, _FSRS_RATINGS[rating], _utc(now))
    return Schedule(
        due=int(card.due.timestamp()),
        stability=card.stability,
        difficulty=card.difficulty,
        last_review=now,
    )


def start_of_day(now: int) -> int:
    """The last midnight, local time."""
    return int(_midnight(now).timestamp())


def end_of_day(now: int) -> int:
    """The next midnight, local time. A card due before it is due today,
    whatever the hour. Otherwise a card answered at 9 one morning would miss
    the next morning's session at 8."""
    return int((_midnight(now) + timedelta(days=1)).timestamp())


def _midnight(now: int) -> datetime:
    # Without a time zone, so adding a day stays at midnight when the clocks
    # change.
    local = datetime.fromtimestamp(now)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def _utc(unix_seconds: int) -> datetime:
    return datetime.fromtimestamp(unix_seconds, UTC)
