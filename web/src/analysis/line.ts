import { Chess, type Move, type PieceSymbol } from 'chess.js'
import type { Score } from '../api.ts'
import { playUci } from '../board/rules.ts'

export type Preview = {
  title: string
  moves: Move[]
  // Zero shows the position before the line starts.
  step: number
}

// Keep a snapshot so an engine update can't change a line mid-replay.
export function replay(fen: string, line: { uci: string }[]): Move[] {
  const moves: Move[] = []
  for (const { uci } of line) {
    const move = playUci(fen, uci)
    if (!move) break
    moves.push(move)
    fen = move.after
  }
  return moves
}

const PIECES: Record<PieceSymbol, string> = {
  p: 'pawn',
  n: 'knight',
  b: 'bishop',
  r: 'rook',
  q: 'queen',
  k: 'king',
}

// Describe only consequences we can see on the board. Attacking a piece
// doesn't tell us whether taking it would work.
export function describeMove(move: Move): string {
  const side = move.color === 'w' ? 'White' : 'Black'
  const piece = PIECES[move.piece]
  let action = `${side} moves the ${piece} from ${move.from} to ${move.to}`
  if (move.isKingsideCastle()) action = `${side} castles kingside`
  if (move.isQueensideCastle()) action = `${side} castles queenside`
  if (move.captured) {
    const target = move.isEnPassant() ? move.to[0] + move.from[1] : move.to
    action = `${side}’s ${piece} takes the ${PIECES[move.captured]} on ${target}`
    if (move.isEnPassant()) action += ' en passant'
  }
  if (move.promotion) action += ` and promotes to a ${PIECES[move.promotion]}`
  if (move.san.endsWith('#')) return `${action} for checkmate.`
  if (move.san.endsWith('+')) return `${action}, giving check.`

  const board = new Chess(move.after)
  if (board.isStalemate()) return `${action}, causing stalemate.`
  const targets = board.board().flat().flatMap((target) => {
    if (!target || target.color === move.color || target.type === 'p') return []
    if (!board.attackers(target.square, move.color).includes(move.to)) return []
    return [`the ${PIECES[target.type]} on ${target.square}`]
  })
  if (targets.length) action += `, attacking ${targets.slice(0, 2).join(' and ')}`
  return action + '.'
}

// Treat differences smaller than a fifth of a pawn as roughly even.
export function favoredSide(value: number): 'White' | 'Black' | null {
  if (Math.abs(value) < 20) return null
  return value > 0 ? 'White' : 'Black'
}

export function advantage(score: Score): string {
  if (score.mate !== null) {
    const side = score.mate > 0 ? 'White' : 'Black'
    return `${side} can force mate in ${Math.abs(score.mate)}`
  }
  const side = favoredSide(score.centipawns ?? 0)
  return side ? `${side} has the edge` : 'Nearly equal'
}
