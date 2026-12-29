import sqlite3
from datetime import datetime
from typing import Any

import chess
import pytest
from chess.engine import Cp, Score
from fastapi.testclient import TestClient

from chess_trainer import engines, scheduling
from chess_trainer.clock import get_now
from chess_trainer.main import app
from chess_trainer.mistakes import store
from chess_trainer.mistakes.bank import game_mistakes
from chess_trainer.mistakes.routes import NEW_CARDS_PER_DAY
from chess_trainer.mistakes.store import NewCard
from chess_trainer.puzzles.calculation import Evaluation
from chess_trainer.review import store as review_store
from chess_trainer.review.labels import LabeledMove
from chess_trainer.review.routes import get_review_worker
from chess_trainer.review.store import GameKey, PositionRecord
from chess_trainer.review.think_first_routes import get_move_evaluator
from tests.test_review import (
    SCHOLARS_MATE,
    SCHOLARS_MATE_SCORES,
    FakeStockfish,
    WakeCounter,
    add_bot_game,
    worker_with,
)
from tests.test_review_think_first import FakeEvaluator, ok, reviewed_game

Message = dict[str, Any]

DAY = 86_400
HOUR = 3600

# Noon, local time, so a few hours either way stay inside the day.
NOON = int(datetime(2027, 1, 4, 12).timestamp())

# In the reviewed game I play Black, and 3... Nf6 walks into mate. Stockfish
# wanted 3... g6.
BLUNDER_PLY = 6
BLUNDER = "g8f6"
BEST = "g7g6"


class Clock:
    def __init__(self) -> None:
        self.now = NOON


@pytest.fixture
def clock(api_client: TestClient) -> Clock:
    fake = Clock()
    app.dependency_overrides[get_now] = lambda: fake.now
    return fake


@pytest.fixture
def waker(api_client: TestClient) -> WakeCounter:
    counter = WakeCounter()
    app.dependency_overrides[get_review_worker] = lambda: counter
    return counter


@pytest.fixture
def evaluator(api_client: TestClient) -> FakeEvaluator:
    fake = FakeEvaluator()
    app.dependency_overrides[get_move_evaluator] = lambda: fake
    return fake


def reveal(client: TestClient, game_id: int) -> None:
    ok(client.post(f"/api/review/games/bot/{game_id}/think-first/reveal"))


def revealed_game(client: TestClient, connection: sqlite3.Connection) -> int:
    """A reviewed game with one mistake of mine, the blunder."""
    game_id = reviewed_game(client, connection)
    reveal(client, game_id)
    return game_id


def summary(client: TestClient) -> Message:
    return ok(client.get("/api/mistakes"))


def next_card(client: TestClient) -> Message | None:
    response = client.get("/api/mistakes/next")
    assert response.status_code == 200, response.text
    card: Message | None = response.json()
    return card


def the_card(client: TestClient) -> Message:
    card = next_card(client)
    assert card is not None
    return card


def answer(client: TestClient, card_id: int, move: str | None) -> Any:
    return client.post(f"/api/mistakes/cards/{card_id}/answer", json={"move": move})


def rate(client: TestClient, card_id: int, rating: str) -> Any:
    return client.post(f"/api/mistakes/cards/{card_id}/rating", json={"rating": rating})


def answer_count(connection: sqlite3.Connection) -> int:
    (count,) = connection.execute("SELECT count(*) FROM mistake_answer").fetchone()
    assert isinstance(count, int)
    return count


def add_cards(connection: sqlite3.Connection, game_id: int, count: int) -> None:
    """More cards for a banked game, copies of its first at later plies."""
    review = review_store.load_review(connection, GameKey("bot", str(game_id)))
    assert review is not None
    row = connection.execute(
        "SELECT * FROM mistake_card WHERE bot_game_id = ?", (game_id,)
    ).fetchone()
    first = NewCard.model_validate(dict(row))
    cards = [
        first.model_copy(update={"ply": first.ply + 2 * step})
        for step in range(1, count + 1)
    ]
    store.bank_review(connection, review, cards, banked_at=NOON)


def test_a_revealed_games_mistakes_become_cards(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
) -> None:
    game_id = revealed_game(api_client, connection)

    counts = summary(api_client)
    card = the_card(api_client)

    assert counts == {
        "due": 0,
        "new": 1,
        "new_later": 0,
        "total": 1,
        "next_due": None,
    }
    board = chess.Board()
    for san in SCHOLARS_MATE[: BLUNDER_PLY - 1]:
        board.push_san(san)
    assert card["fen"] == board.fen()
    assert card["color"] == "black"
    assert card["opponent_move"] == "d1h5"
    assert card["ply"] == BLUNDER_PLY
    assert card["new"] is True
    assert card["game"]["source"] == "bot"
    assert card["game"]["game_id"] == str(game_id)
    # The move I played and Stockfish's move stay hidden until I answer.
    assert set(card) == {
        "id", "game", "ply", "fen", "color", "opponent_move", "new",
    }  # fmt: skip


def test_no_card_is_made_before_i_reveal_the_game(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
) -> None:
    game_id = reviewed_game(api_client, connection)

    before = summary(api_client)
    hidden = next_card(api_client)
    reveal(api_client, game_id)
    after = summary(api_client)

    assert before["total"] == 0
    assert hidden is None
    assert after["total"] == 1


def test_a_game_revealed_early_is_banked_once_its_review_is_done(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    ok(api_client.post(f"/api/review/games/bot/{game_id}/think-first"))
    reveal(api_client, game_id)

    during = summary(api_client)
    engine = FakeStockfish(SCHOLARS_MATE_SCORES, lines={5: BEST})
    worker_with(engine, connection).review_next(connection)
    after = summary(api_client)

    assert during["total"] == 0
    assert after["total"] == 1


def test_a_game_is_banked_only_once(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
) -> None:
    game_id = revealed_game(api_client, connection)
    assert summary(api_client)["total"] == 1

    # A second review finds a second mistake, 1... e5.
    ok(api_client.post(f"/api/review/games/bot/{game_id}/review?again=true"))
    scores: dict[int, Score] = {**SCHOLARS_MATE_SCORES, 1: Cp(-300)}
    engine = FakeStockfish(scores, lines={1: "e7e6", 5: BEST})
    worker_with(engine, connection).review_next(connection)

    assert summary(api_client)["total"] == 1
    assert the_card(api_client)["ply"] == BLUNDER_PLY


def test_stockfishs_move_is_right_and_waits_for_my_rating(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)

    verdict = ok(answer(api_client, card["id"], BEST))

    assert verdict["right"] is True
    assert verdict["answer"] == {
        "move": {"uci": BEST, "san": "g6"},
        "label": "best",
        "win_percent_drop": 0,
    }
    assert verdict["played"] == {
        "move": {"uci": BLUNDER, "san": "Nf6"},
        "label": "blunder",
        "win_percent_drop": pytest.approx(50.3, abs=0.1),
    }
    assert verdict["best_line"] == [{"uci": BEST, "san": "g6"}]
    assert verdict["due"] is None
    assert verdict["choices"] == [
        {"rating": "hard", "due": NOON + DAY},
        {"rating": "good", "due": NOON + 2 * DAY},
        {"rating": "easy", "due": NOON + 8 * DAY},
    ]
    # Stockfish's own move needs no search, and the card stays put.
    assert evaluator.boards == []
    assert verdict["summary"]["new"] == 1
    assert the_card(api_client)["id"] == card["id"]


def test_my_rating_sets_when_the_card_comes_back(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)
    ok(answer(api_client, card["id"], BEST))

    rated = ok(rate(api_client, card["id"], "good"))
    today = next_card(api_client)
    clock.now = NOON + 2 * DAY
    later = the_card(api_client)

    assert rated == {
        "due": NOON + 2 * DAY,
        "summary": {
            "due": 0,
            "new": 0,
            "new_later": 0,
            "total": 1,
            "next_due": NOON + 2 * DAY,
        },
    }
    assert today is None
    assert later["id"] == card["id"]
    assert later["new"] is False
    assert summary(api_client)["due"] == 1


def test_the_move_i_played_in_the_game_is_wrong_and_counts_as_again(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)

    verdict = ok(answer(api_client, card["id"], BLUNDER))
    rating = rate(api_client, card["id"], "easy")

    assert verdict["right"] is False
    assert verdict["answer"] == verdict["played"]
    assert verdict["due"] == NOON + DAY
    assert verdict["choices"] == []
    assert verdict["summary"]["next_due"] == NOON + DAY
    # It keeps the label the review gave it, without a search.
    assert evaluator.boards == []
    assert rating.status_code == 409
    assert rating.json()["detail"] == "Answer this card before rating it."
    assert next_card(api_client) is None


@pytest.mark.parametrize(
    ("score", "label", "right"),
    [
        # From White's side. Before the move I stood at about 53%.
        (Cp(-10), "excellent", True),
        (Cp(20), "good", True),
        (Cp(60), "inaccuracy", False),
        (Cp(400), "blunder", False),
    ],
)
def test_stockfish_judges_any_other_move_like_a_game_move(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
    score: Score,
    label: str,
    right: bool,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)
    evaluator.score = score

    verdict = ok(answer(api_client, card["id"], "a7a6"))

    (searched,) = evaluator.boards
    assert searched.peek() == chess.Move.from_uci("a7a6")
    assert verdict["answer"]["label"] == label
    assert verdict["right"] is right
    assert (verdict["due"] is None) is right


def test_seeing_the_answer_counts_as_again(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)

    verdict = ok(answer(api_client, card["id"], None))

    assert verdict["right"] is False
    assert verdict["answer"] is None
    assert verdict["best_line"][0]["san"] == "g6"
    assert verdict["due"] == NOON + DAY
    assert evaluator.boards == []


def test_a_card_due_later_today_is_due_now(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)
    ok(answer(api_client, card["id"], None))

    # The next morning, an hour before the card's time.
    clock.now = NOON + DAY - HOUR
    counts = summary(api_client)
    again = the_card(api_client)
    verdict = ok(answer(api_client, again["id"], BEST))

    assert counts["due"] == 1
    assert again["id"] == card["id"]
    assert verdict["right"] is True


def test_a_card_takes_no_answer_until_its_day_comes(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)
    ok(answer(api_client, card["id"], None))

    clock.now = NOON + HOUR
    response = answer(api_client, card["id"], BEST)

    assert response.status_code == 409
    assert response.json()["detail"] == "This card isn't due yet."
    assert answer_count(connection) == 1


def test_an_answer_i_never_rated_is_replaced_by_the_next(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)
    # I close the page before rating this one.
    ok(answer(api_client, card["id"], BEST))

    ok(answer(api_client, card["id"], BEST))
    ok(rate(api_client, card["id"], "hard"))

    rows = connection.execute("SELECT move, rating FROM mistake_answer").fetchall()
    assert [tuple(row) for row in rows] == [(BEST, "hard")]


@pytest.mark.parametrize("move", ["e2e4", "not a move"])
def test_an_illegal_answer_is_refused(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
    move: str,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)

    response = answer(api_client, card["id"], move)

    assert response.status_code == 400
    assert response.json()["detail"] == "That move isn't legal there."
    assert answer_count(connection) == 0


def test_a_missing_stockfish_leaves_the_card_unanswered(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)

    def missing(board: chess.Board) -> Evaluation:
        raise engines.EngineNotFoundError("Install it with: brew install stockfish")

    app.dependency_overrides[get_move_evaluator] = lambda: missing

    response = answer(api_client, card["id"], "a7a6")

    assert response.status_code == 503
    assert response.json()["detail"] == "Install it with: brew install stockfish"
    assert answer_count(connection) == 0
    assert the_card(api_client)["new"] is True


def test_only_so_many_new_cards_start_in_a_day(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    game_id = revealed_game(api_client, connection)
    assert summary(api_client)["total"] == 1
    add_cards(connection, game_id, NEW_CARDS_PER_DAY + 1)

    before = summary(api_client)
    for _ in range(NEW_CARDS_PER_DAY):
        ok(answer(api_client, the_card(api_client)["id"], None))
    after = summary(api_client)
    done_for_today = next_card(api_client)
    clock.now = NOON + DAY
    tomorrow = summary(api_client)
    first_tomorrow = the_card(api_client)

    assert (before["new"], before["new_later"]) == (NEW_CARDS_PER_DAY, 2)
    assert (after["due"], after["new"], after["new_later"]) == (0, 0, 2)
    assert done_for_today is None
    assert (tomorrow["due"], tomorrow["new"]) == (NEW_CARDS_PER_DAY, 2)
    # Cards I've seen come back before any new one starts.
    assert first_tomorrow["new"] is False


def test_new_cards_start_with_my_newest_game(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
) -> None:
    revealed_game(api_client, connection)
    newer = revealed_game(api_client, connection)

    card = the_card(api_client)

    assert summary(api_client)["total"] == 2
    assert card["game"]["game_id"] == str(newer)


def test_a_removed_card_never_comes_back(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)

    removed = ok(api_client.delete(f"/api/mistakes/cards/{card['id']}"))
    response = answer(api_client, card["id"], BEST)

    assert removed["total"] == 0
    assert summary(api_client)["total"] == 0
    assert next_card(api_client) is None
    assert response.status_code == 404
    assert response.json()["detail"] == "That card isn't in the bank."


def test_cards_go_away_with_their_game(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    game_id = revealed_game(api_client, connection)
    ok(answer(api_client, the_card(api_client)["id"], None))

    with connection:
        connection.execute("DELETE FROM bot_game WHERE id = ?", (game_id,))

    for table in ("mistake_card", "mistake_answer"):
        (count,) = connection.execute(f"SELECT count(*) FROM {table}").fetchone()
        assert count == 0
    assert summary(api_client)["total"] == 0


def test_only_my_costly_mistakes_and_missed_mates_become_cards() -> None:
    boards = [chess.Board()]
    for san in ["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d4"]:
        board = boards[-1].copy()
        board.push_san(san)
        boards.append(board)
    positions = [
        PositionRecord(
            ply=ply,
            centipawns=0,
            mate=None,
            best_line=next(iter(board.legal_moves)).uci(),
        )
        for ply, board in enumerate(boards)
    ]
    moves = [
        # White's moves are mine.
        LabeledMove(1, "blunder", None, 25.0),
        # The opponent's blunder.
        LabeledMove(2, "blunder", None, 30.0),
        # Too small a slip.
        LabeledMove(3, "inaccuracy", None, 7.0),
        # I let a mate in, but the game was lost already.
        LabeledMove(5, "mistake", "allowed", 3.0),
        # I gave up a forced mate and stayed far ahead.
        LabeledMove(7, "miss", "missed", 4.4),
        LabeledMove(9, "mistake", None, 12.0),
    ]

    cards = game_mistakes(boards, positions, moves, chess.WHITE)

    assert [(card.ply, card.label) for card in cards] == [
        (1, "blunder"),
        (7, "miss"),
        (9, "mistake"),
    ]
    first, second, _ = cards
    assert first.fen == chess.STARTING_FEN
    assert first.opponent_move is None
    assert first.played == "e2e4"
    assert second.opponent_move == "f8c5"
    assert second.played == "c2c3"


def test_a_right_answer_leaves_the_schedule_alone_until_i_rate_it(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    clock: Clock,
    evaluator: FakeEvaluator,
) -> None:
    revealed_game(api_client, connection)
    card = the_card(api_client)
    ok(answer(api_client, card["id"], BEST))

    row = connection.execute("SELECT * FROM mistake_card").fetchone()

    assert row["last_review"] is None
    assert row["due"] == NOON
    expected = scheduling.review(scheduling.new_schedule(NOON), "easy", NOON)
    assert ok(rate(api_client, card["id"], "easy"))["due"] == expected.due
