import { describe, expect, it } from 'vitest'
import { ratingChange, ratingLabel, themeName } from './puzzle.ts'

describe('ratingLabel', () => {
  it('marks a rating that is still a rough guess', () => {
    const rating = { rating: 1500, deviation: 350, attempts: 0, provisional: true }

    expect(ratingLabel(rating)).toBe('1500?')
    expect(ratingLabel({ ...rating, provisional: false })).toBe('1500')
  })
})

describe('ratingChange', () => {
  it('signs the change', () => {
    expect(ratingChange({ before: 1500, after: 1512, rated: true })).toBe('+12')
    expect(ratingChange({ before: 1500, after: 1492, rated: true })).toBe('−8')
    expect(ratingChange({ before: 1500, after: 1500, rated: true })).toBe('±0')
  })

  it('explains a puzzle that did not count', () => {
    expect(ratingChange({ before: 1500, after: 1500, rated: false })).toBe(
      "Not rated: you'd tried this puzzle before.",
    )
  })
})

describe('themeName', () => {
  it.each([
    ['fork', 'Fork'],
    ['discoveredAttack', 'Discovered attack'],
    ['mateIn2', 'Mate in 2'],
    ['backRankMate', 'Back rank mate'],
  ])('reads %s as %s', (theme, name) => {
    expect(themeName(theme)).toBe(name)
  })
})
