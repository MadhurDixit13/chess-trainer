import { describe, expect, it } from 'vitest'
import type { GradedMove, MistakeSummary, MistakeVerdict } from '../api.ts'
import {
  comesBackText,
  doneText,
  gapText,
  uciSquares,
  verdictArrows,
  waitingText,
} from './mistakes.ts'

const DAY = 86_400
const NOW = 1_800_000_000

const SUMMARY: MistakeSummary = {
  due: 0,
  new: 0,
  new_later: 0,
  total: 12,
  next_due: null,
}

function graded(uci: string, san: string): GradedMove {
  return { move: { uci, san }, label: 'blunder', win_percent_drop: 50.3 }
}

function verdict(answer: GradedMove | null): MistakeVerdict {
  return {
    right: false,
    answer,
    played: graded('g8f6', 'Nf6'),
    best_line: [{ uci: 'g7g6', san: 'g6' }],
    due: NOW + DAY,
    choices: [],
    summary: SUMMARY,
  }
}

describe('waitingText', () => {
  it('counts the cards due and the new ones', () => {
    expect(waitingText({ ...SUMMARY, due: 3, new: 10 })).toBe('3 due · 10 new')
    expect(waitingText({ ...SUMMARY, due: 3 })).toBe('3 due')
    expect(waitingText({ ...SUMMARY, new: 1 })).toBe('1 new')
  })

  it('is empty when no card waits today', () => {
    expect(waitingText({ ...SUMMARY, new_later: 40 })).toBe('')
  })
})

describe('doneText', () => {
  it('says how many new cards wait for another day', () => {
    expect(doneText(SUMMARY)).toBe('That’s every card for today.')
    expect(doneText({ ...SUMMARY, new_later: 1 })).toContain(
      '1 new card waits for another day.',
    )
    expect(doneText({ ...SUMMARY, new_later: 40 })).toContain(
      '40 new cards wait for another day.',
    )
  })

  it('says when the next review is due', () => {
    expect(doneText({ ...SUMMARY, next_due: NOW + DAY })).toContain(
      'The next review is due on',
    )
  })
})

describe('gapText', () => {
  it('counts whole days', () => {
    expect(gapText(NOW + DAY, NOW)).toBe('1 day')
    expect(gapText(NOW + 2 * DAY, NOW)).toBe('2 days')
    expect(gapText(NOW + 46 * DAY, NOW)).toBe('46 days')
  })

  it('rounds a gap the clocks measure a little differently', () => {
    expect(gapText(NOW + 2 * DAY, NOW + 3)).toBe('2 days')
  })

  it('switches to months and years for long gaps', () => {
    expect(gapText(NOW + 163 * DAY, NOW)).toBe('5 months')
    expect(gapText(NOW + 1346 * DAY, NOW)).toBe('3.7 years')
  })
})

describe('comesBackText', () => {
  it('reads as part of a sentence', () => {
    expect(comesBackText(NOW + DAY, NOW)).toBe('tomorrow')
    expect(comesBackText(NOW + 3 * DAY, NOW)).toBe('in 3 days')
  })
})

describe('uciSquares', () => {
  it('gives the squares a move left and reached', () => {
    expect(uciSquares('d1h5')).toEqual(['d1', 'h5'])
    expect(uciSquares('e7e8q')).toEqual(['e7', 'e8'])
  })

  it('gives nothing without a move', () => {
    expect(uciSquares(null)).toBeUndefined()
    expect(uciSquares('oops')).toBeUndefined()
  })
})

describe('verdictArrows', () => {
  it('draws Stockfish’s move in green and my game move in red', () => {
    expect(verdictArrows(verdict(null))).toEqual([
      { from: 'g7', to: 'g6', color: 'green' },
      { from: 'g8', to: 'f6', color: 'red' },
    ])
  })

  it('adds my answer in blue when it’s a third move', () => {
    expect(verdictArrows(verdict(graded('a7a6', 'a6')))).toContainEqual({
      from: 'a7',
      to: 'a6',
      color: 'blue',
    })
  })

  it('draws my answer once when it repeats one of the other two', () => {
    expect(verdictArrows(verdict(graded('g7g6', 'g6')))).toHaveLength(2)
    expect(verdictArrows(verdict(graded('g8f6', 'Nf6')))).toHaveLength(2)
  })
})
