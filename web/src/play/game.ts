import { type MoveTree, treeFromPgn } from '../analysis/tree.ts'
import type { BotGame } from '../api.ts'

// A game has no variations, so each move follows the one before it.
export function treeFromBotGame(game: BotGame): MoveTree {
  return treeFromPgn({
    start_fen: game.start_fen,
    moves: game.moves.map((move, index) => ({
      parent: index === 0 ? null : index - 1,
      uci: move.uci,
      san: move.san,
    })),
  })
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
const ENDINGS: Record<string, string> = {
  'win checkmated': 'You won by checkmate.',
  'loss checkmated': 'Maia won by checkmate.',
  'loss resigned': 'You resigned.',
  'loss timeout': 'You ran out of time.',
  'draw timevsinsufficient':
    "Draw. You ran out of time, but Maia couldn't checkmate.",
  'draw stalemate': 'Draw by stalemate.',
  'draw insufficient': 'Draw. Neither side can checkmate.',
  'draw repetition': 'Draw by repetition.',
  'draw 50move': 'Draw by the 50-move rule.',
}

const RESULTS = { win: 'You won.', loss: 'Maia won.', draw: 'Draw.' }

// Null while the game is in progress.
export function resultText(
  game: Pick<BotGame, 'result' | 'result_reason'>,
): string | null {
  if (game.result === null) return null
  return ENDINGS[`${game.result} ${game.result_reason}`] ?? RESULTS[game.result]
}
