import type { Score } from '../api.ts'

// Lichess's curve: win% = 50 + 50·(2/(1+e^(−0.00368208·cp)) − 1), which
// simplifies to 1/(1+e^(−0.00368208·cp)) as a fraction. Game review uses the
// same curve, so the bar and the review agree.
export function whiteWinChance(score: Score): number {
  if (score.mate !== null) return score.mate > 0 ? 1 : 0
  return 1 / (1 + Math.exp(-0.00368208 * (score.centipawns ?? 0)))
}

// "+0.34" or "−1.20" in pawns, and "#3" or "#−3" for a mate in that many moves.
export function formatScore(score: Score): string {
  if (score.mate !== null) {
    return score.mate > 0 ? `#${score.mate}` : `#−${-score.mate}`
  }
  const pawns = (score.centipawns ?? 0) / 100
  if (pawns > 0) return `+${pawns.toFixed(2)}`
  if (pawns < 0) return `−${(-pawns).toFixed(2)}`
  return '0.00'
}
