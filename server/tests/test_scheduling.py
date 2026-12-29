from datetime import UTC, datetime

import fsrs
import pytest

from chess_trainer import scheduling
from chess_trainer.scheduling import Rating, new_schedule, review

DAY = 86_400
HOUR = 3600

# Noon, local time, so a few hours either way stay inside the day.
NOON = int(datetime(2027, 1, 4, 12).timestamp())

FSRS_RATINGS: dict[Rating, fsrs.Rating] = {
    "again": fsrs.Rating.Again,
    "hard": fsrs.Rating.Hard,
    "good": fsrs.Rating.Good,
    "easy": fsrs.Rating.Easy,
}


def test_a_new_card_is_due_at_once() -> None:
    schedule = new_schedule(NOON)

    assert schedule.due == NOON
    assert schedule.last_review is None


@pytest.mark.parametrize(
    ("rating", "days"), [("again", 1), ("hard", 1), ("good", 2), ("easy", 8)]
)
def test_a_first_answer_brings_the_card_back_in_whole_days(
    rating: Rating, days: int
) -> None:
    schedule = review(new_schedule(NOON), rating, NOON)

    assert schedule.due == NOON + days * DAY
    assert schedule.last_review == NOON


def test_the_gap_grows_with_each_good_answer() -> None:
    schedule = new_schedule(NOON)
    gaps: list[int] = []
    for _ in range(4):
        answered_at = schedule.due
        schedule = review(schedule, "good", answered_at)
        gaps.append((schedule.due - answered_at) // DAY)

    assert gaps == [2, 11, 46, 163]


def test_forgetting_a_card_cuts_the_gap_but_not_to_nothing() -> None:
    schedule = new_schedule(NOON)
    for _ in range(3):
        schedule = review(schedule, "good", schedule.due)
    # It was due after 46 days.
    forgotten_at = schedule.due

    schedule = review(schedule, "again", forgotten_at)

    assert schedule.due == forgotten_at + 3 * DAY


def test_the_saved_numbers_are_all_py_fsrs_needs() -> None:
    # py-fsrs carries a card's state from answer to answer. A schedule drops
    # it and must still come out the same.
    scheduler = fsrs.Scheduler(
        learning_steps=(), relearning_steps=(), enable_fuzzing=False
    )
    card = fsrs.Card(card_id=1, due=datetime.fromtimestamp(NOON, UTC))
    schedule = new_schedule(NOON)
    ratings: list[Rating] = ["good", "again", "hard", "good", "easy", "again", "good"]

    for rating in ratings:
        # An hour late each time.
        now = schedule.due + HOUR
        card, _ = scheduler.review_card(
            card, FSRS_RATINGS[rating], datetime.fromtimestamp(now, UTC)
        )
        schedule = review(schedule, rating, now)

        assert schedule.due == int(card.due.timestamp())
        assert schedule.stability == card.stability
        assert schedule.difficulty == card.difficulty


def test_a_day_runs_from_midnight_to_midnight_local_time() -> None:
    assert scheduling.start_of_day(NOON) == NOON - 12 * HOUR
    assert scheduling.end_of_day(NOON) == NOON + 12 * HOUR
    assert scheduling.end_of_day(NOON + 11 * HOUR) == NOON + 12 * HOUR
