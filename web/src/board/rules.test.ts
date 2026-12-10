import { Chess, DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import {
  castlingDestination,
  isPromotion,
  isSquare,
  legalDestinations,
  lineLabels,
  moveLabel,
  playMove,
  playUci,
  positionStatus,
  promotionPickerSquares,
  sideToMove,
} from './rules.ts'

// Positions checked with python-chess.
const FOOLS_MATE =
  'rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3'
const BLACK_IN_CHECK =
  'rnbqkbnr/ppppp1pp/8/5p1Q/4P3/8/PPPP1PPP/RNB1KBNR b KQkq - 1 2'
const STALEMATE = '7k/5Q2/6K1/8/8/8/8/8 b - - 0 1'
const BARE_KINGS = '8/8/4k3/8/8/4K3/8/8 w - - 0 1'
const WHITE_PROMOTES = '8/4P3/8/8/8/8/k7/4K3 w - - 0 1'
const BLACK_PROMOTES = '4k3/8/8/8/8/8/p7/4K3 b - - 0 1'
const CASTLING = 'r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1'
const EN_PASSANT =
  'rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3'

describe('isSquare', () => {
  it('accepts board squares and refuses the off-board key', () => {
    expect(isSquare('e4')).toBe(true)
    expect(isSquare('a0')).toBe(false)
    expect(isSquare('i9')).toBe(false)
  })
})

describe('sideToMove', () => {
  it('names the side to move as Chessground does', () => {
    expect(sideToMove(new Chess())).toBe('white')
    expect(sideToMove(new Chess(BLACK_IN_CHECK))).toBe('black')
  })
})

describe('legalDestinations', () => {
  it('lists every piece that can move from the start', () => {
    const destinations = legalDestinations(new Chess())

    expect(destinations.size).toBe(10)
    expect(destinations.get('e2')).toEqual(['e3', 'e4'])
    expect(destinations.get('g1')?.toSorted()).toEqual(['f3', 'h3'])
    expect(destinations.has('e1')).toBe(false)
  })

  it('gives a promotion square once, not once per piece', () => {
    expect(legalDestinations(new Chess(WHITE_PROMOTES)).get('e7')).toEqual([
      'e8',
    ])
  })

  it('includes castling, onto the rook too, and en passant', () => {
    expect(legalDestinations(new Chess(CASTLING)).get('e1')?.toSorted()).toEqual(
      ['a1', 'c1', 'd1', 'd2', 'e2', 'f1', 'f2', 'g1', 'h1'],
    )
    expect(legalDestinations(new Chess(EN_PASSANT)).get('e5')?.toSorted()).toEqual(
      ['e6', 'f6'],
    )
  })

  it('is empty after checkmate', () => {
    expect(legalDestinations(new Chess(FOOLS_MATE)).size).toBe(0)
  })

  it("leaves out the rook's square when the king can't castle", () => {
    const noRights = CASTLING.replace('KQkq', '-')

    expect(legalDestinations(new Chess(noRights)).get('e1')).not.toContain('h1')
  })
})

describe('castlingDestination', () => {
  it('turns the king dropped on its rook into castling', () => {
    const chess = new Chess(CASTLING)

    expect(castlingDestination(chess, 'e1', 'h1')).toBe('g1')
    expect(castlingDestination(chess, 'e1', 'a1')).toBe('c1')
    expect(playMove(CASTLING, 'e1', castlingDestination(chess, 'e1', 'h1'))?.san)
      .toBe('O-O')
  })

  it('works for Black', () => {
    const blackToMove = new Chess(CASTLING.replace(' w ', ' b '))

    expect(castlingDestination(blackToMove, 'e8', 'h8')).toBe('g8')
    expect(castlingDestination(blackToMove, 'e8', 'a8')).toBe('c8')
  })

  it('leaves other moves alone', () => {
    const chess = new Chess(CASTLING)

    expect(castlingDestination(chess, 'e1', 'f1')).toBe('f1')
    expect(castlingDestination(chess, 'h1', 'h8')).toBe('h8')
  })

  it("leaves the rook's square alone when castling isn't allowed", () => {
    const noRights = new Chess(CASTLING.replace('KQkq', '-'))

    expect(castlingDestination(noRights, 'e1', 'h1')).toBe('h1')
  })
})

describe('isPromotion', () => {
  it('spots a pawn reaching the last rank', () => {
    const chess = new Chess(WHITE_PROMOTES)

    expect(isPromotion(chess, 'e7', 'e8')).toBe(true)
    expect(isPromotion(chess, 'e1', 'e2')).toBe(false)
  })
})

describe('playMove', () => {
  it('returns the move with its notation and the next position', () => {
    const move = playMove(DEFAULT_POSITION, 'g1', 'f3')

    expect(move?.san).toBe('Nf3')
    expect(move?.after).toBe(
      'rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R b KQkq - 1 1',
    )
  })

  it('promotes to the piece asked for', () => {
    expect(playMove(WHITE_PROMOTES, 'e7', 'e8', 'n')?.san).toBe('e8=N')
  })

  it('returns null for an illegal move', () => {
    expect(playMove(DEFAULT_POSITION, 'e2', 'e5')).toBeNull()
  })

  it('returns null for a promotion without a piece', () => {
    expect(playMove(WHITE_PROMOTES, 'e7', 'e8')).toBeNull()
  })

  it('removes the pawn taken en passant', () => {
    expect(playMove(EN_PASSANT, 'e5', 'f6')?.after).toBe(
      'rnbqkbnr/ppp1p1pp/5P2/3p4/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 3',
    )
  })
})

describe('promotionPickerSquares', () => {
  it('stacks down from the top edge', () => {
    expect(promotionPickerSquares('e8', 'white')).toEqual([
      { piece: 'q', column: 4, row: 0 },
      { piece: 'n', column: 4, row: 1 },
      { piece: 'r', column: 4, row: 2 },
      { piece: 'b', column: 4, row: 3 },
    ])
  })

  it('stacks up from the bottom edge on a flipped board', () => {
    expect(
      promotionPickerSquares('e8', 'black').map(({ column, row }) => [
        column,
        row,
      ]),
    ).toEqual([
      [3, 7],
      [3, 6],
      [3, 5],
      [3, 4],
    ])
  })

  it('places a black promotion at the bottom for White', () => {
    expect(promotionPickerSquares('a1', 'white')[0]).toEqual({
      piece: 'q',
      column: 0,
      row: 7,
    })
    expect(promotionPickerSquares('a1', 'black')[0]).toEqual({
      piece: 'q',
      column: 7,
      row: 0,
    })
  })
})

describe('playUci', () => {
  it('plays a move written as UCI', () => {
    expect(playUci(DEFAULT_POSITION, 'g1f3')?.san).toBe('Nf3')
  })

  it('reads the promotion letter', () => {
    expect(playUci(WHITE_PROMOTES, 'e7e8n')?.san).toBe('e8=N')
  })

  it.each(['e2e5', 'e2', 'z9e4', 'e7e8k'])('refuses %s', (uci) => {
    const fen = uci === 'e7e8k' ? WHITE_PROMOTES : DEFAULT_POSITION
    expect(playUci(fen, uci)).toBeNull()
  })
})

describe('moveLabel', () => {
  it('numbers White moves', () => {
    expect(moveLabel(DEFAULT_POSITION, 'e4', false)).toBe('1. e4')
  })

  it('numbers a Black move only when asked', () => {
    expect(moveLabel(BLACK_IN_CHECK, 'g6', true)).toBe('2... g6')
    expect(moveLabel(BLACK_IN_CHECK, 'g6', false)).toBe('g6')
  })
})

describe('lineLabels', () => {
  it('numbers a line from the start', () => {
    expect(lineLabels(DEFAULT_POSITION, ['e4', 'e5', 'Nf3'])).toEqual([
      '1. e4',
      'e5',
      '2. Nf3',
    ])
  })

  it('numbers a line that starts with Black', () => {
    const afterBb5 =
      'r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3'
    expect(lineLabels(afterBb5, ['Nf6', 'O-O', 'Nxe4'])).toEqual([
      '3... Nf6',
      '4. O-O',
      'Nxe4',
    ])
  })

  it('is empty without moves', () => {
    expect(lineLabels(DEFAULT_POSITION, [])).toEqual([])
  })
})

describe('positionStatus', () => {
  it.each([
    [DEFAULT_POSITION, 'White to move.'],
    [BLACK_IN_CHECK, 'Black to move, in check.'],
    [FOOLS_MATE, 'Checkmate. Black wins.'],
    [STALEMATE, 'Stalemate. The game is a draw.'],
    [BARE_KINGS, 'Draw. Neither side has enough pieces to checkmate.'],
    ['4k3/8/8/8/8/8/8/R3K3 w - - 100 80', 'Draw by the 50-move rule.'],
    [BLACK_PROMOTES, 'Black to move.'],
  ])('describes %s', (fen, status) => {
    expect(positionStatus(fen)).toBe(status)
  })
})
