import type { PuzzleRating, PuzzleVerdict } from '../api.ts'

// Such as 1520, or 1520? while the rating is still a rough guess, as Lichess
// writes it.
export function ratingLabel(rating: PuzzleRating): string {
  return `${rating.rating}${rating.provisional ? '?' : ''}`
}

// How a finished puzzle moved my rating, such as +12 or −8.
export function ratingChange(change: NonNullable<PuzzleVerdict['rating']>): string {
  if (!change.rated) return "Not rated: you'd tried this puzzle before."
  const difference = change.after - change.before
  if (difference === 0) return '±0'
  // A real minus sign, as in the review page's drops.
  return difference > 0 ? `+${difference}` : `−${-difference}`
}

// Lichess names themes in camel case, such as discoveredAttack or mateIn2.
export function themeName(theme: string): string {
  const words = theme.replace(/([a-z])([A-Z0-9])/g, '$1 $2').toLowerCase()
  return words.charAt(0).toUpperCase() + words.slice(1)
}
