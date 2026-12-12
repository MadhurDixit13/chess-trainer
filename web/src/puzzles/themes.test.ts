import { describe, expect, it } from 'vitest'
import { THEME_GROUPS, themeName } from './themes.ts'

describe('THEME_GROUPS', () => {
  it('lists each theme once', () => {
    const ids = THEME_GROUPS.flatMap((group) => group.themes.map((theme) => theme.id))

    expect(new Set(ids).size).toBe(ids.length)
  })
})

describe('themeName', () => {
  it.each([
    ['fork', 'Fork'],
    ['xRayAttack', 'X-ray attack'],
    ['pillsburysMate', "Pillsbury's mate"],
  ])('names %s as %s', (theme, name) => {
    expect(themeName(theme)).toBe(name)
  })

  it('splits the camel case of a theme it does not know', () => {
    expect(themeName('mateIn6')).toBe('Mate in 6')
  })
})
