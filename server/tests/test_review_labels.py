import sqlite3
from pathlib import Path

import chess
import pytest
from chess.engine import Cp, Mate, Score

from chess_trainer.openings.build import build_openings_database, parse_row
from chess_trainer.review.labels import (
    Label,
    book_move_count,
    drop_label,
    is_sacrifice,
    label_moves,
)
from chess_trainer.review.store import PositionRecord

# Scores in these tests are made up. Only the rules that read them are tested.


def boards_after(sans: list[str], fen: str = chess.STARTING_FEN) -> list[chess.Board]:
    board = chess.Board(fen)
    boards = [board.copy()]
    for san in sans:
        board.push_san(san)
        boards.append(board.copy())
    return boards


def scored(
    ply: int,
    score: Score,
    best_line: str = "",
    runner_up: Score | None = None,
) -> PositionRecord:
    """A stored position. Scores are from White's side."""
    return PositionRecord(
        ply=ply,
        centipawns=score.score(),
        mate=score.mate(),
        best_line=best_line,
        runner_up_centipawns=None if runner_up is None else runner_up.score(),
        runner_up_mate=None if runner_up is None else runner_up.mate(),
    )


def labels_of(
    boards: list[chess.Board], positions: list[PositionRecord], book_moves: int = 0
) -> dict[int, Label]:
    return {move.ply: move.label for move in label_moves(boards, positions, book_moves)}


@pytest.mark.parametrize(
    ("drop", "label"),
    [
        (-4, "excellent"),
        (0, "excellent"),
        (1.9, "excellent"),
        (2, "good"),
        (4.9, "good"),
        (5, "inaccuracy"),
        (9.9, "inaccuracy"),
        (10, "mistake"),
        (19.9, "mistake"),
        (20, "blunder"),
    ],
)
def test_drops_follow_chesscoms_cutoffs(drop: float, label: Label) -> None:
    assert drop_label(drop) == label


def test_stockfishs_own_move_is_best_and_others_are_judged_by_their_drop() -> None:
    boards = boards_after(["e4", "e5", "Qh5"])
    positions = [
        scored(0, Cp(30), "e2e4"),
        scored(1, Cp(30), "c7c5"),
        # Qh5 drops from about 53% to 25%.
        scored(2, Cp(30), "g1f3"),
        scored(3, Cp(-300)),
    ]

    assert labels_of(boards, positions) == {1: "best", 2: "excellent", 3: "blunder"}


def test_black_moves_are_judged_from_blacks_side() -> None:
    boards = boards_after(["e4", "f6"])
    positions = [scored(0, Cp(0), "e2e4"), scored(1, Cp(0)), scored(2, Cp(170))]

    assert labels_of(boards, positions)[2] == "mistake"


def test_a_move_after_an_unscored_position_has_no_label() -> None:
    boards = boards_after(["e4", "e5"])

    assert labels_of(boards, [scored(0, Cp(0)), scored(1, Cp(0))]) == {1: "excellent"}


def test_allowing_mate_in_a_lost_game_is_still_a_mistake() -> None:
    # Already lost by eight pawns, the drop alone is small.
    boards = boards_after(["e4", "e5"])
    positions = [scored(0, Cp(-800)), scored(1, Mate(-3)), scored(2, Mate(-3))]

    assert labels_of(boards, positions)[1] == "mistake"


def test_checkmate_is_best_even_when_stockfish_preferred_another_mate() -> None:
    boards = boards_after(["f3", "e5", "g4", "Qh4#"])
    positions = [
        scored(0, Cp(0)),
        scored(1, Cp(-50)),
        scored(2, Cp(-50)),
        # Stockfish's line names some other move.
        scored(3, Mate(-1), "d8e7"),
        PositionRecord(ply=4, centipawns=None, mate=None, best_line=""),
    ]

    assert labels_of(boards, positions)[4] == "best"


def test_book_moves_come_first_whatever_stockfish_says() -> None:
    boards = boards_after(["e4", "e5", "Nf3"])
    positions = [scored(ply, Cp(0)) for ply in range(3)] + [scored(3, Cp(-500))]

    labels = labels_of(boards, positions, book_moves=2)

    assert [labels[1], labels[2], labels[3]] == ["book", "book", "blunder"]


def test_failing_to_punish_a_mistake_is_a_miss() -> None:
    boards = boards_after(["e4", "f6", "Nf3"])
    positions = [
        scored(0, Cp(0)),
        scored(1, Cp(0)),
        # f6 hands White a winning position, and Nf3 hands it back.
        scored(2, Cp(500)),
        scored(3, Cp(0)),
    ]

    labels = labels_of(boards, positions)

    assert [labels[2], labels[3]] == ["blunder", "miss"]


def test_giving_back_more_than_the_opponent_gave_is_a_blunder() -> None:
    boards = boards_after(["e4", "f6", "Nf3"])
    positions = [
        scored(0, Cp(0)),
        scored(1, Cp(0)),
        scored(2, Cp(500)),
        # White was level before f6, and is now losing.
        scored(3, Cp(-500)),
    ]

    assert labels_of(boards, positions)[3] == "blunder"


def test_letting_a_forced_mate_go_is_a_miss() -> None:
    boards = boards_after(["e4"])
    positions = [scored(0, Mate(2)), scored(1, Cp(300))]

    (move,) = label_moves(boards, positions, book_moves=0)

    assert move.label == "miss"
    assert move.mate == "missed"


def test_letting_a_forced_mate_go_and_the_game_with_it_is_a_blunder() -> None:
    boards = boards_after(["e4"])
    positions = [scored(0, Mate(2)), scored(1, Cp(-300))]

    assert labels_of(boards, positions)[1] == "blunder"


def test_the_best_move_is_great_when_every_other_move_costs_a_lot() -> None:
    boards = boards_after(["e4"])
    positions = [
        scored(0, Cp(0), "e2e4", runner_up=Cp(-300)),
        scored(1, Cp(0)),
    ]

    assert labels_of(boards, positions)[1] == "great"


def test_the_best_move_is_only_best_when_another_is_nearly_as_good() -> None:
    boards = boards_after(["e4"])
    positions = [
        scored(0, Cp(0), "e2e4", runner_up=Cp(-100)),
        scored(1, Cp(0)),
    ]

    assert labels_of(boards, positions)[1] == "best"


def test_a_capture_is_never_great() -> None:
    # Taking back on d5 is the only good move, but an obvious one.
    boards = boards_after(["e4", "d5", "exd5"])
    positions = [
        scored(0, Cp(0)),
        scored(1, Cp(0)),
        scored(2, Cp(0), "e4d5", runner_up=Cp(-300)),
        scored(3, Cp(0)),
    ]

    assert labels_of(boards, positions)[3] == "best"


# Ne5 puts White's knight where Black's d-pawn takes it.
KNIGHT_OFFER = "6k1/8/3p4/8/8/5N2/P7/6K1 w - - 0 1"
# White's knight on e5 is already attacked by Black's d-pawn.
HANGING_KNIGHT = "6k1/8/3p4/4N3/8/8/P7/6K1 w - - 0 1"
# Black's bishop can take White's knight, and White's g-pawn takes back.
DEFENDED_KNIGHT = "6k1/8/8/8/6b1/5N2/P5P1/6K1 w - - 0 1"
# e4 puts White's pawn where Black's d-pawn takes it.
PAWN_OFFER = "6k1/8/8/3p4/8/4P3/P7/6K1 w - - 0 1"


def line(board: chess.Board, sans: list[str]) -> list[chess.Move]:
    replay = board.copy()
    moves = []
    for san in sans:
        moves.append(replay.push_san(san))
    return moves


@pytest.mark.parametrize(
    ("fen", "played", "reply_line", "expected"),
    [
        (KNIGHT_OFFER, "Ne5", ["dxe5", "Kf2"], True),
        (HANGING_KNIGHT, "a3", ["dxe5", "Kf2"], False),
        (DEFENDED_KNIGHT, "a3", ["Bxf3", "gxf3"], False),
        (PAWN_OFFER, "e4", ["dxe4", "Kf2"], False),
        (KNIGHT_OFFER, "Ne5", [], False),
    ],
    ids=["piece", "already-hanging", "trade", "pawn", "no-reply"],
)
def test_a_sacrifice_offers_a_piece_that_is_not_won_straight_back(
    fen: str, played: str, reply_line: list[str], expected: bool
) -> None:
    before, after = boards_after([played], fen)

    assert is_sacrifice(before, after, line(after, reply_line)) is expected


def test_a_best_move_that_sacrifices_a_piece_is_brilliant() -> None:
    boards = boards_after(["Ne5"], KNIGHT_OFFER)
    positions = [
        scored(0, Cp(100), "f3e5", runner_up=Cp(0)),
        scored(1, Cp(100), "d6e5 g1f2"),
    ]

    assert labels_of(boards, positions)[1] == "brilliant"


def test_an_excellent_sacrifice_is_brilliant_too() -> None:
    boards = boards_after(["Ne5"], KNIGHT_OFFER)
    # Kf2 was a little better: a drop from about 60.4% to 59.1%.
    positions = [scored(0, Cp(115), "g1f2"), scored(1, Cp(100), "d6e5 g1f2")]

    assert labels_of(boards, positions)[1] == "brilliant"


@pytest.mark.parametrize(
    ("runner_up", "after", "expected"),
    [
        # Another move wins easily, so the sacrifice isn't needed.
        (Cp(1200), Cp(1300), "best"),
        # The sacrifice leaves White worse.
        (Cp(-400), Cp(-100), "great"),
    ],
    ids=["won-anyway", "worse-after"],
)
def test_a_sacrifice_is_not_brilliant_when_it_is_not_needed_or_does_not_work(
    runner_up: Score, after: Score, expected: Label
) -> None:
    boards = boards_after(["Ne5"], KNIGHT_OFFER)
    positions = [
        scored(0, after, "f3e5", runner_up=runner_up),
        scored(1, after, "d6e5 g1f2"),
    ]

    assert labels_of(boards, positions)[1] == expected


def test_book_moves_run_until_the_first_unnamed_position(tmp_path: Path) -> None:
    path = tmp_path / "openings.db"
    names = [("C20", "1. e4 e5"), ("B00", "1. e4"), ("C44", "1. e4 e5 2. Nf3 Nc6")]
    openings = [
        parse_row({"eco": eco, "name": "Made up", "pgn": pgn}) for eco, pgn in names
    ]
    build_openings_database(path, [opening for opening in openings if opening])
    connection = sqlite3.connect(path)

    # 2. Nf3 has no name, so the named position after 2... Nc6 isn't book.
    count = book_move_count(connection, boards_after(["e4", "e5", "Nf3", "Nc6"]))
    connection.close()

    assert count == 2
    assert book_move_count(None, boards_after(["e4"])) == 0
