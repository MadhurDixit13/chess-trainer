import type { Color, Dests, Role } from '@lichess-org/chessground/types'
import { Chess, type Move, SQUARES, type Square } from 'chess.js'

// Chessground draws the board but knows no chess rules. chess.js supplies them.

export const PROMOTION_PIECES = ['q', 'n', 'r', 'b'] as const
export type PromotionPiece = (typeof PROMOTION_PIECES)[number]

export const PROMOTION_ROLES: Record<PromotionPiece, Role> = {
  q: 'queen',
  n: 'knight',
  r: 'rook',
  b: 'bishop',
}

const ALL_SQUARES = new Set<string>(SQUARES)

// Chessground's keys include 'a0', which stands for no square.
export function isSquare(key: string): key is Square {
  return ALL_SQUARES.has(key)
}

export function sideToMove(chess: Chess): Color {
  return chess.turn() === 'w' ? 'white' : 'black'
}

// Maps each piece that can move to the squares it can reach.
export function legalDestinations(chess: Chess): Dests {
  const destinations: Dests = new Map()
  for (const move of chess.moves({ verbose: true })) {
    const targets = destinations.get(move.from) ?? []
    // A promotion is four moves to the same square.
    if (!targets.includes(move.to)) targets.push(move.to)
    destinations.set(move.from, targets)
  }
  return destinations
}

export function isPromotion(chess: Chess, from: Square, to: Square): boolean {
  return chess
    .moves({ square: from, verbose: true })
    .some((move) => move.to === to && move.isPromotion())
}

// Returns null for an illegal move, where chess.js would throw.
export function playMove(
  fen: string,
  from: Square,
  to: Square,
  promotion?: PromotionPiece,
): Move | null {
  try {
    return new Chess(fen).move({ from, to, promotion })
  } catch {
    return null
  }
}

export type PickerSquare = {
  piece: PromotionPiece
  // Counted from the top-left corner of the board as the user sees it.
  column: number
  row: number
}

// The choices stack from the promotion square toward the middle of the board.
export function promotionPickerSquares(
  to: Square,
  orientation: Color,
): PickerSquare[] {
  const file = to.charCodeAt(0) - 'a'.charCodeAt(0)
  const rank = Number(to[1])
  const column = orientation === 'white' ? file : 7 - file
  const firstRow = orientation === 'white' ? 8 - rank : rank - 1
  const step = firstRow === 0 ? 1 : -1
  return PROMOTION_PIECES.map((piece, index) => ({
    piece,
    column,
    row: firstRow + step * index,
  }))
}

// Writes moves as "1. e4 e5 2. Nf3", numbered from the first move's position.
export function formatMoves(moves: Move[]): string {
  return moves
    .map((move, index) => {
      const moveNumber = move.before.split(' ')[5]
      if (move.color === 'w') return `${moveNumber}. ${move.san}`
      return index === 0 ? `${moveNumber}... ${move.san}` : move.san
    })
    .join(' ')
}

// A FEN holds no earlier positions, so this can't spot a threefold repetition.
export function positionStatus(fen: string): string {
  const chess = new Chess(fen)
  const side = chess.turn() === 'w' ? 'White' : 'Black'
  const otherSide = side === 'White' ? 'Black' : 'White'
  if (chess.isCheckmate()) return `Checkmate. ${otherSide} wins.`
  if (chess.isStalemate()) return 'Stalemate. The game is a draw.'
  if (chess.isInsufficientMaterial()) {
    return 'Draw. Neither side has enough pieces to checkmate.'
  }
  if (chess.isDrawByFiftyMoves()) return 'Draw by the 50-move rule.'
  if (chess.inCheck()) return `${side} to move, in check.`
  return `${side} to move.`
}
