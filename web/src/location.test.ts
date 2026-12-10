import { describe, expect, it } from 'vitest'
import { hashParam, hashPath } from './location.ts'

describe('hashPath', () => {
  it('drops the query', () => {
    expect(hashPath('#/analysis?game=12')).toBe('#/analysis')
    expect(hashPath('#/play')).toBe('#/play')
    expect(hashPath('')).toBe('')
  })
})

describe('hashParam', () => {
  it('reads one value from the query', () => {
    expect(hashParam('#/analysis?game=12', 'game')).toBe('12')
    expect(hashParam('#/analysis?game=12&x=1', 'x')).toBe('1')
  })

  it('is null when the value is missing', () => {
    expect(hashParam('#/analysis', 'game')).toBeNull()
    expect(hashParam('#/analysis?other=1', 'game')).toBeNull()
  })
})
