import chess

from chess_trainer.review.phases import Division, divide, mixedness


def boards_after(sans: list[str], fen: str = chess.STARTING_FEN) -> list[chess.Board]:
    board = chess.Board(fen)
    boards = [board.copy()]
    for san in sans:
        board.push_san(san)
        boards.append(board.copy())
    return boards


def test_the_starting_position_is_not_mixed() -> None:
    assert mixedness(chess.Board()) == 0


def test_mixedness_scores_each_block_by_rank_and_colors() -> None:
    board = chess.Board(None)
    board.set_piece_at(chess.D4, chess.Piece(chess.PAWN, chess.WHITE))
    board.set_piece_at(chess.E5, chess.Piece(chess.PAWN, chess.BLACK))

    # Worked out by hand from Lichess's table. d4 alone scores 6, 5 and 6 in
    # three blocks, e5 alone 6, 5 and 6, and the block holding both scores 5.
    assert mixedness(board) == 39


def test_a_short_game_stays_in_the_opening() -> None:
    division = divide(boards_after(["e4", "e5", "Nf3", "Nc6"]))

    assert division == Division(middlegame=None, endgame=None)
    assert division.phase_at(4) == "opening"


def test_a_game_from_an_endgame_position_is_an_endgame_throughout() -> None:
    # King and pawn against king. Checked with python-chess.
    boards = boards_after(["Kd2"], "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1")

    division = divide(boards)

    assert division == Division(middlegame=None, endgame=0)
    assert division.phase_at(0) == "endgame"


def test_phases_follow_each_other() -> None:
    division = Division(middlegame=20, endgame=60)

    assert [division.phase_at(index) for index in (0, 19, 20, 59, 60)] == [
        "opening",
        "opening",
        "middlegame",
        "middlegame",
        "endgame",
    ]
