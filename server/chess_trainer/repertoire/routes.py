"""My opening repertoire: three PGNs with side variations, which the page
shows as trees. Each change names a line by its moves from the start."""

import chess.pgn
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from chess_trainer.analysis.pgn import PgnGame, game_tree
from chess_trainer.clock import Now
from chess_trainer.play.game import Color
from chess_trainer.repertoire import store, tree
from chess_trainer.repertoire.tree import Name, RepertoireError
from chess_trainer.review.routes import Connection

router = APIRouter(prefix="/repertoires")

# Far more than a repertoire needs. It stops a wrong file from tying up the
# server.
MAX_IMPORT_CHARACTERS = 1_000_000


class Repertoire(PgnGame):
    """Its moves have the shape of a parsed PGN, so the page builds its tree
    the same way."""

    name: Name
    # The color I play.
    color: Color
    # The whole repertoire as PGN, for export.
    pgn: str
    # Null for a repertoire I never changed.
    updated_at: int | None


class ImportReport(BaseModel):
    repertoire: Repertoire
    # Games in the PGN that have moves. A Lichess study has one per chapter.
    chapters: int
    # Moves that weren't in the repertoire before.
    added: int
    # Chapters left out: one with an error in it, or one that starts from
    # another position.
    unreadable: int
    other_start: int
    # Lines left out because their first move belongs in another repertoire.
    wrong_first_move: int


class LineRequest(BaseModel):
    # UCI moves from the start. The last one is the move the change is about.
    moves: list[str] = Field(min_length=1, max_length=tree.MAX_LINE_MOVES)


class ImportRequest(BaseModel):
    pgn: str


def repertoire(name: Name, saved: store.Saved) -> Repertoire:
    return Repertoire(
        **game_tree(saved.game).model_dump(),
        name=name,
        color=tree.COLORS[name],
        pgn=tree.write_game(saved.game),
        updated_at=saved.updated_at,
    )


@router.get("/{name}")
def get_repertoire(name: Name, connection: Connection) -> Repertoire:
    return repertoire(name, store.load(connection, name))


@router.post("/{name}/lines")
def add_line(
    name: Name, request: LineRequest, connection: Connection, now: Now
) -> Repertoire:
    """Adds a line. Moves that are already there are followed, not added
    twice."""
    try:
        saved, _ = store.change(
            connection, name, now, lambda game: tree.add_line(name, game, request.moves)
        )
    except RepertoireError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return repertoire(name, saved)


@router.post("/{name}/lines/delete")
def delete_line(
    name: Name, request: LineRequest, connection: Connection, now: Now
) -> Repertoire:
    """Removes the line's last move and everything after it."""
    try:
        saved, _ = store.change(
            connection, name, now, lambda game: tree.delete_line(game, request.moves)
        )
    except RepertoireError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return repertoire(name, saved)


@router.post("/{name}/lines/promote")
def promote_line(
    name: Name, request: LineRequest, connection: Connection, now: Now
) -> Repertoire:
    """Makes the line the main one, so it's the first choice at every move."""
    try:
        saved, _ = store.change(
            connection, name, now, lambda game: tree.promote_line(game, request.moves)
        )
    except RepertoireError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return repertoire(name, saved)


@router.post("/{name}/import")
def import_pgn(
    name: Name, request: ImportRequest, connection: Connection, now: Now
) -> ImportReport:
    """Merges a PGN into the repertoire, every game of it. Importing only
    adds lines."""
    if len(request.pgn) > MAX_IMPORT_CHARACTERS:
        raise HTTPException(
            status_code=400, detail="That PGN is too big. Import it in parts."
        )

    def merge(game: chess.pgn.Game) -> tree.ImportCounts:
        counts = tree.import_pgn(name, game, request.pgn)
        if counts.chapters == 0:
            raise RepertoireError("That PGN has no moves in it.")
        return counts

    try:
        saved, counts = store.change(connection, name, now, merge)
    except RepertoireError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return ImportReport(
        repertoire=repertoire(name, saved),
        chapters=counts.chapters,
        added=counts.added,
        unreadable=counts.unreadable,
        other_start=counts.other_start,
        wrong_first_move=counts.wrong_first_move,
    )
