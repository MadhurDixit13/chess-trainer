import type { PuzzleRating, PuzzleVerdict } from '../api.ts'

// The theme picker, a part of the Puzzles page.
export const THEMES_PATH = '#/puzzles/themes'

// Such as 1520, or 1520? while the rating is still a rough guess, as Lichess
// writes it.
export function ratingLabel(rating: PuzzleRating): string {
  return `${rating.rating}${rating.provisional ? '?' : ''}`
}

// How a finished puzzle moved my rating, such as +12 or −8.
export function ratingChange(
  change: NonNullable<PuzzleVerdict['rating']>,
  practice = false,
): string {
  if (practice) return "Practice: your rating doesn't change."
  if (!change.rated) return "Not rated: you'd tried this puzzle before."
  const difference = change.after - change.before
  if (difference === 0) return '±0'
  // A real minus sign, as in the review page's drops.
  return difference > 0 ? `+${difference}` : `−${-difference}`
}

// The themes in a URL such as #/puzzles?themes=fork,pin, each once.
export function parseThemes(param: string | null): string[] {
  if (!param) return []
  const themes = param.split(',').map((theme) => theme.trim())
  return [...new Set(themes.filter((theme) => theme !== ''))]
}

function withThemes(path: string, themes: string[]): string {
  if (themes.length === 0) return path
  return `${path}?themes=${themes.map(encodeURIComponent).join(',')}`
}

// The Puzzles page practicing these themes. With none, it's rated puzzles.
export function puzzlesHash(themes: string[]): string {
  return withThemes('#/puzzles', themes)
}

// The theme picker with these themes already chosen.
export function themesPageHash(themes: string[]): string {
  return withThemes(THEMES_PATH, themes)
}
