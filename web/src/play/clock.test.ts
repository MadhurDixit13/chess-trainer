import { describe, expect, it } from 'vitest'
import { formatClock, timeControlLabel, TIME_CONTROLS } from './clock.ts'

describe('formatClock', () => {
  it.each([
    [600_000, '10:00'],
    [595_400, '9:55'],
    [10_000, '0:10'],
    [9_349, '0:09.3'],
    [0, '0:00.0'],
    [-500, '0:00.0'],
    [3_723_000, '1:02:03'],
  ])('writes %i ms as %s', (milliseconds, text) => {
    expect(formatClock(milliseconds)).toBe(text)
  })
})

describe('timeControlLabel', () => {
  it('writes minutes plus the increment', () => {
    expect(timeControlLabel('600')).toBe('10+0')
    expect(timeControlLabel('900+10')).toBe('15+10')
    expect(timeControlLabel('180+2')).toBe('3+2')
  })

  it('matches the labels of the choices', () => {
    for (const choice of TIME_CONTROLS) {
      if (choice.value !== null) {
        expect(timeControlLabel(choice.value)).toBe(choice.label)
      }
    }
  })
})
