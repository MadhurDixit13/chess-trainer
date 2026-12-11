import { DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import type { ReviewedMove, ReviewedPosition } from '../api.ts'
import {
  analysisHash,
  LABEL_ORDER,
  labelBadge,
  labelCounts,
  labelsByPly,
  moveComment,
  positionEvaluation,
  ratingText,
  resultLabel,
  reviewHash,
  winGraphPoints,
} from './review.ts'

// Checked with python-chess.
const WHITE_MATED = 'rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3'

function position(
  ply: number,
  whiteWinPercent: number,
  best: { uci: string; san: string } | null = null,
): ReviewedPosition {
  return {
    ply,
    score: { centipawns: 0, mate: null },
    white_win_percent: whiteWinPercent,
    best_line: best ? [best] : [],
  }
}

function move(ply: number, changes: Partial<ReviewedMove> = {}): ReviewedMove {
  return { ply, label: 'good', mate: null, win_percent_drop: 3, ...changes }
}

describe('labelsByPly', () => {
  it('keys every label by its ply', () => {
    const labels = labelsByPly([move(1), move(2, { label: 'blunder' })])

    expect([...labels]).toEqual([
      [1, 'good'],
      [2, 'blunder'],
    ])
  })
})

describe('labelCounts', () => {
  const moves = [
    move(1, { label: 'book' }),
    move(2, { label: 'book' }),
    move(3, { label: 'blunder' }),
    move(4, { label: 'miss' }),
    move(5, { label: 'best' }),
  ]

  it('counts odd plies for the side that moved first', () => {
    const counts = labelCounts(moves, DEFAULT_POSITION)

    expect(counts.white.book).toBe(1)
    expect(counts.white.blunder).toBe(1)
    expect(counts.white.best).toBe(1)
    expect(counts.black.miss).toBe(1)
    expect(counts.black.great).toBe(0)
  })

  it('starts with Black when Black moves first', () => {
    const blackFirst = '4k3/8/8/8/8/8/8/4K3 b - - 0 1'

    expect(labelCounts(moves, blackFirst).black.blunder).toBe(1)
  })
})

describe('positionEvaluation', () => {
  it('reads the score where the game goes on', () => {
    const evaluation = positionEvaluation(DEFAULT_POSITION, {
      ...position(0, 50),
      score: { centipawns: 120, mate: null },
    })

    expect(evaluation.label).toBe('+1.20')
    expect(evaluation.barLabel).toBe('1.2')
  })

  it('shows the result after checkmate', () => {
    expect(positionEvaluation(WHITE_MATED, undefined).label).toBe('0-1')
  })

  it('waits for a score not yet reviewed', () => {
    expect(positionEvaluation(DEFAULT_POSITION, undefined).label).toBe('…')
  })
})

describe('moveComment', () => {
  const positions = [position(0, 50, { uci: 'g1f3', san: 'Nf3' }), position(1, 30)]

  it('names the label, the drop and the better move', () => {
    const moves = [move(1, { label: 'blunder', win_percent_drop: 25.66 })]

    expect(moveComment(1, moves, positions)).toBe('Blunder (−25.7%). Nf3 was best.')
  })

  it('explains a label that comes from a forced mate', () => {
    const moves = [move(1, { label: 'mistake', mate: 'allowed', win_percent_drop: 1 })]

    expect(moveComment(1, moves, positions)).toBe(
      'Mistake: it allows a forced mate. Nf3 was best.',
    )
  })

  it('says what a miss let go', () => {
    const missedMate = [move(1, { label: 'miss', mate: 'missed', win_percent_drop: 12 })]
    const unpunished = [move(1, { label: 'miss', win_percent_drop: 12 })]

    expect(moveComment(1, missedMate, positions)).toBe(
      'Miss: it gives up a forced mate. Nf3 was best.',
    )
    expect(moveComment(1, unpunished, positions)).toBe(
      'Miss (−12.0%): it lets the last mistake go unpunished. Nf3 was best.',
    )
  })

  it('praises good moves without naming another', () => {
    expect(moveComment(1, [move(1, { label: 'best' })], positions)).toBe('Best move.')
    expect(moveComment(1, [move(1, { label: 'great' })], positions)).toBe(
      'Great: the only good move here.',
    )
    expect(moveComment(1, [move(1, { label: 'book' })], positions)).toBe(
      'Book: a named opening position.',
    )
  })

  it('leaves out the drop when the move gained', () => {
    const moves = [move(1, { label: 'excellent', win_percent_drop: -0.4 })]

    expect(moveComment(1, moves, positions)).toBe('Excellent. Nf3 was best.')
  })

  it('says nothing before the move is reviewed', () => {
    expect(moveComment(1, [], positions)).toBeNull()
  })
})

describe('winGraphPoints', () => {
  it("closes White's area along the bottom", () => {
    expect(winGraphPoints([position(0, 50), position(1, 75), position(2, 20)])).toBe(
      '0,100 0,50.0 1,25.0 2,80.0 2,100',
    )
  })

  it('is empty before any position is scored', () => {
    expect(winGraphPoints([])).toBe('')
  })
})

describe('resultLabel', () => {
  it.each([
    ['win', 'resigned', 'Won by resignation'],
    ['loss', 'checkmated', 'Lost by checkmate'],
    ['loss', 'timeout', 'Lost on time'],
    ['draw', 'repetition', 'Draw by repetition'],
    ['draw', 'something new', 'Draw'],
  ] as const)('writes %s by %s as %s', (result, reason, label) => {
    expect(resultLabel({ result, result_reason: reason })).toBe(label)
  })
})

describe('hashes', () => {
  it('address a game on the review and analysis pages', () => {
    const game = { source: 'chesscom' as const, game_id: 'a-b' }

    expect(reviewHash(game)).toBe('#/review?source=chesscom&game=a-b')
    expect(analysisHash(game, 14)).toBe('#/analysis?source=chesscom&game=a-b&ply=14')
  })
})

describe('labelBadge', () => {
  it('draws each label in its own color', () => {
    for (const label of LABEL_ORDER) {
      expect(labelBadge(label)).toContain(`var(--badge-${label})`)
    }
  })

  it('writes the annotation symbol', () => {
    expect(labelBadge('blunder')).toContain('>??</text>')
    expect(labelBadge('inaccuracy')).toContain('>?!</text>')
  })

  it('draws a book instead of text for book moves', () => {
    expect(labelBadge('book')).toContain('<path')
    expect(labelBadge('book')).not.toContain('<text')
  })
})

describe('ratingText', () => {
  const estimate = {
    rating: 1350,
    low: 1100,
    high: 1600,
    above_range: false,
    below_range: false,
  }

  it('gives the rating and its usual range', () => {
    expect(ratingText(estimate)).toBe('about 1350, usually 1100–1600')
  })

  it('says when the estimate runs past the ratings it knows', () => {
    expect(ratingText({ ...estimate, rating: 1650, above_range: true })).toBe(
      'above 1650',
    )
    expect(ratingText({ ...estimate, rating: 420, below_range: true })).toBe(
      'below 420',
    )
  })
})
