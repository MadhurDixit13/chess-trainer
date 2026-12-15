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

// The square of the rook a castling move uses. Null for any other move.
function castlingRookSquare(move: Move): Square | null {
  if (!move.isKingsideCastle() && !move.isQueensideCastle()) return null
  const square = (move.isKingsideCastle() ? 'h' : 'a') + move.from[1]
  return isSquare(square) ? square : null
}

// Maps each piece that can move to the squares it can reach. A king that can
// castle also lists its rook's square, since dropping it there castles too.
export function legalDestinations(chess: Chess): Dests {
  const destinations: Dests = new Map()
  for (const move of chess.moves({ verbose: true })) {
    const targets = destinations.get(move.from) ?? []
    for (const square of [move.to, castlingRookSquare(move)]) {
      // A promotion is four moves to the same square.
      if (square !== null && !targets.includes(square)) targets.push(square)
    }
    destinations.set(move.from, targets)
  }
  return destinations
}

// chess.js castles only by moving the king two squares. This turns the king
// dropped on its own rook into that move, and leaves any other move alone.
export function castlingDestination(chess: Chess, from: Square, to: Square): Square {
  const castle = chess
    .moves({ square: from, verbose: true })
    .find((move) => castlingRookSquare(move) === to)
  return castle?.to ?? to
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

// Plays a move written as UCI, such as e2e4 or e7e8q.
export function playUci(fen: string, uci: string): Move | null {
  const from = uci.slice(0, 2)
  const to = uci.slice(2, 4)
  const promotion = uci.slice(4)
  if (!isSquare(from) || !isSquare(to)) return null
  if (promotion !== '' && !isPromotionPiece(promotion)) return null
  return playMove(fen, from, to, promotion === '' ? undefined : promotion)
}

function isPromotionPiece(letter: string): letter is PromotionPiece {
  return (PROMOTION_PIECES as readonly string[]).includes(letter)
}

// Labels a move "12. Nf3" for White. A Black move gets "12... Nf6" only when
// asked, as at the start of a line, and is plain "Nf6" otherwise.
export function moveLabel(
  fenBefore: string,
  san: string,
  numberBlack: boolean,
): string {
  const fields = fenBefore.split(' ')
  const moveNumber = fields[5]
  if (fields[1] === 'w') return `${moveNumber}. ${san}`
  return numberBlack ? `${moveNumber}... ${san}` : san
}

// Labels a line of moves played from `fen`, such as an engine's best line.
export function lineLabels(fen: string, sans: string[]): string[] {
  const fields = fen.split(' ')
  let whiteToMove = fields[1] === 'w'
  let moveNumber = Number(fields[5])
  return sans.map((san, index) => {
    const label = whiteToMove
      ? `${moveNumber}. ${san}`
      : index === 0
        ? `${moveNumber}... ${san}`
        : san
    if (!whiteToMove) moveNumber += 1
    whiteToMove = !whiteToMove
    return label
  })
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

// Like positionStatus, this can't spot a threefold repetition.
export function isGameOver(fen: string): boolean {
  return new Chess(fen).isGameOver()
}
