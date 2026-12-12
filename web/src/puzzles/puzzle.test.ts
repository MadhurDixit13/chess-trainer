import { describe, expect, it } from 'vitest'
import {
  parseThemes,
  puzzlesHash,
  ratingChange,
  ratingLabel,
  themesPageHash,
} from './puzzle.ts'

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

  it('says practice leaves the rating alone, even for a repeat', () => {
    expect(ratingChange({ before: 1500, after: 1500, rated: false }, true)).toBe(
      "Practice: your rating doesn't change.",
    )
  })
})

describe('parseThemes', () => {
  it('reads each theme once and skips blanks', () => {
    expect(parseThemes('fork, pin,,fork')).toEqual(['fork', 'pin'])
  })

  it('reads no themes as rated puzzles', () => {
    expect(parseThemes(null)).toEqual([])
    expect(parseThemes('')).toEqual([])
  })
})

describe('puzzlesHash', () => {
  it('lists the themes after a question mark', () => {
    expect(puzzlesHash(['fork', 'pin'])).toBe('#/puzzles?themes=fork,pin')
    expect(themesPageHash(['fork'])).toBe('#/puzzles/themes?themes=fork')
  })

  it('leaves the question mark out without themes', () => {
    expect(puzzlesHash([])).toBe('#/puzzles')
    expect(themesPageHash([])).toBe('#/puzzles/themes')
  })
})
