import { DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import type { ReviewedMove, ReviewedPosition } from '../api.ts'
import {
  compareChoices,
  LABEL_ORDER,
  labelBadge,
  labelCounts,
  labelsByPly,
  gradeReason,
  toRevisit,
  winChance,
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

describe('move coaching', () => {
  it('compares the engine’s best continuation with the played move', () => {
    const before = { centipawns: 132, mate: null }
    const after = { centipawns: -67, mate: null }
    expect(compareChoices('Nxe5', 'Nxd4', before, after)).toBe(
      'Nxd4 keeps White ahead. Nxe5 gives Black the advantage.',
    )
  })

  it('keeps a smaller lead distinct from a change of leader', () => {
    const before = { centipawns: 132, mate: null }
    const after = { centipawns: 31, mate: null }
    expect(compareChoices('played', 'best', before, after))
      .toContain('keeps more of White’s advantage')
    expect(compareChoices('played', 'best', after, before))
      .toContain('gives White a bigger advantage')
  })

  it('uses the server grade even when the displayed drop rounds up', () => {
    const nearTen = move(1, { label: 'inaccuracy', win_percent_drop: 10 })
    expect(gradeReason(nearTen)).toContain('5 but less than 10')
    expect(gradeReason(move(1, { label: 'mistake' }))).toContain('10 but less than 20')
    expect(gradeReason(move(1, { label: 'blunder' }))).toContain('at least 20')
  })

  it('distinguishes missing mate, allowing mate and missing a chance', () => {
    const miss = move(1, { label: 'miss' })
    expect(gradeReason(miss)).toContain('previous move')
    expect(gradeReason({ ...miss, mate: 'missed' })).toContain('gives it up')
    expect(gradeReason(move(1, { label: 'mistake', mate: 'allowed' })))
      .toContain('other side force checkmate')
  })

  it('reports the win chance for the mover', () => {
    expect(winChance(position(1, 82.4), true)).toBe('82.4%')
    expect(winChance(position(1, 82.4), false)).toBe('17.6%')
  })

  it('includes only the player’s slips, even small ones', () => {
    const moves = [
      move(1, { label: 'inaccuracy' }),
      move(2, { label: 'mistake' }),
      move(3, { label: 'miss' }),
      move(4, { label: 'blunder' }),
      move(5, { label: 'excellent' }),
    ]
    expect(toRevisit(moves, DEFAULT_POSITION, 'white')).toEqual([moves[0], moves[2]])
    const blackFirst = '4k3/8/8/8/8/8/8/4K3 b - - 0 1'
    expect(toRevisit(moves, blackFirst, 'white')).toEqual([moves[1], moves[3]])
  })

  it('adds the player’s moves with think-first notes, even good ones', () => {
    const moves = [
      move(1, { label: 'great' }),
      move(2, { label: 'best' }),
      move(3, { label: 'mistake' }),
    ]
    const noted = new Set([1, 2])
    expect(toRevisit(moves, DEFAULT_POSITION, 'white', noted)).toEqual([
      moves[0],
      moves[2],
    ])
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
  it('open a game at the first slip or at a chosen move', () => {
    const game = { source: 'chesscom' as const, game_id: 'a-b' }

    expect(reviewHash(game)).toBe('#/review?source=chesscom&game=a-b')
    expect(reviewHash(game, 14)).toBe('#/review?source=chesscom&game=a-b&ply=14')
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
