import { describe, expect, it } from 'vitest'
import {
  costText,
  games,
  per100,
  rateText,
  scoreText,
  shareText,
  variationName,
  worstPhase,
} from './weaknesses.ts'

describe('scoreText', () => {
  it('shows a score to one decimal', () => {
    expect(scoreText(43.7)).toBe('43.7%')
    expect(scoreText(50)).toBe('50.0%')
  })

  it('shows a dash without games', () => {
    expect(scoreText(null)).toBe('–')
  })
})

describe('per100', () => {
  it('counts mistakes per 100 of my moves', () => {
    expect(per100({ moves: 400, mistakes: 60 })).toBe(15)
    expect(rateText({ moves: 361, mistakes: 40 })).toBe('11.1')
  })

  it('has no rate without moves', () => {
    expect(per100({ moves: 0, mistakes: 0 })).toBeNull()
    expect(rateText({ moves: 0, mistakes: 0 })).toBe('–')
  })
})

describe('shareText', () => {
  it('rounds to a whole percent', () => {
    expect(shareText(66, 622)).toBe('11%')
    expect(shareText(8, 118)).toBe('7%')
  })

  it('shows a dash without a total', () => {
    expect(shareText(0, 0)).toBe('–')
  })
})

describe('costText', () => {
  it('shows points lost as a minus and points gained as a plus', () => {
    expect(costText(7)).toBe('−7.0')
    expect(costText(-2.5)).toBe('+2.5')
    expect(costText(0)).toBe('0.0')
  })
})

describe('variationName', () => {
  it('drops the family from a line’s name', () => {
    expect(variationName('Italian Game', 'Italian Game: Two Knights Defense')).toBe(
      'Two Knights Defense',
    )
  })

  it('names the games that left the book at the family’s own position', () => {
    expect(variationName('Italian Game', 'Italian Game')).toBe('No named line')
  })
})

describe('worstPhase', () => {
  it('is the phase with the most mistakes per move', () => {
    expect(
      worstPhase([
        { phase: 'opening', moves: 324, mistakes: 23 },
        { phase: 'middlegame', moves: 371, mistakes: 55 },
        { phase: 'endgame', moves: 361, mistakes: 40 },
      ]),
    ).toBe('middlegame')
  })

  it('skips a phase with too few moves to judge', () => {
    expect(
      worstPhase([
        { phase: 'opening', moves: 40, mistakes: 2 },
        { phase: 'endgame', moves: 6, mistakes: 3 },
      ]),
    ).toBe('opening')
  })

  it('is nothing when no phase has a mistake', () => {
    expect(worstPhase([{ phase: 'opening', moves: 40, mistakes: 0 }])).toBeNull()
    expect(worstPhase([])).toBeNull()
  })
})

describe('games', () => {
  it('counts games in words', () => {
    expect(games(1)).toBe('1 game')
    expect(games(0)).toBe('0 games')
    expect(games(72)).toBe('72 games')
  })
})
