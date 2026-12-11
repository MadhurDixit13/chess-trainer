import { type MoveTree, treeFromMainLine } from '../analysis/tree.ts'
import type { BotGame, PlayerColor } from '../api.ts'

export function treeFromBotGame(game: BotGame): MoveTree {
  return treeFromMainLine(game.start_fen, game.moves)
}

function toMove(fen: string): 'w' | 'b' {
  return fen.split(' ')[1] === 'b' ? 'b' : 'w'
}

export function isMyTurn(game: BotGame): boolean {
  return toMove(game.fen) === game.color[0]
}

export function haveMoved(game: BotGame): boolean {
  const iMoveFirst = toMove(game.start_fen) === game.color[0]
  return game.moves.length >= (iMoveFirst ? 1 : 2)
}

// Keyed by result, then Chess.com's word for how the game ended.
function endings(opponent: string): Record<string, string> {
  return {
    'win checkmated': 'You won by checkmate.',
    'loss checkmated': `${opponent} won by checkmate.`,
    'loss resigned': 'You resigned.',
    'loss timeout': 'You ran out of time.',
    'draw timevsinsufficient':
      `Draw. You ran out of time, but ${opponent} couldn't checkmate.`,
    'draw stalemate': 'Draw by stalemate.',
    'draw insufficient': 'Draw. Neither side can checkmate.',
    'draw repetition': 'Draw by repetition.',
    'draw 50move': 'Draw by the 50-move rule.',
  }
}

// Null while the game is in progress.
export function resultText(
  game: Pick<BotGame, 'result' | 'result_reason' | 'opponent'>,
): string | null {
  if (game.result === null) return null
  const ending = endings(game.opponent)[`${game.result} ${game.result_reason}`]
  if (ending) return ending
  if (game.result === 'win') return 'You won.'
  return game.result === 'loss' ? `${game.opponent} won.` : 'Draw.'
}

// Where the Play page offers a game from this position, with me as `color`.
export function playHash(fen: string, color: PlayerColor): string {
  return `#/play?${new URLSearchParams({ fen, color })}`
}

// Compares pieces, side to move and castling rights. chess.js and python-chess
// can write the en passant square and move counters differently.
export function samePosition(fen: string, otherFen: string): boolean {
  const fields = (text: string) => text.trim().split(/\s+/).slice(0, 3).join(' ')
  return fields(fen) === fields(otherFen)
}
