import type { GameResults, PlayerColor } from '../api.ts'

export function gameCount({ white, draws, black }: GameResults): number {
  return white + draws + black
}

// How often a move was played, such as "42%". A rare move reads "<1%".
export function playedShare(games: number, total: number): string {
  if (total === 0) return '0%'
  const percent = (100 * games) / total
  return percent > 0 && percent < 1 ? '<1%' : `${Math.round(percent)}%`
}

// Whole percents for my side that always add up to 100, so draws take what
// rounding leaves over.
export function resultShares(
  results: GameResults,
  color: PlayerColor,
): { win: number; draw: number; loss: number } {
  const total = gameCount(results)
  if (total === 0) return { win: 0, draw: 0, loss: 0 }
  const white = Math.round((100 * results.white) / total)
  // At most what White left, as when 0.5 rounds up on both sides.
  const black = Math.min(100 - white, Math.round((100 * results.black) / total))
  const draw = 100 - white - black
  return color === 'white'
    ? { win: white, draw, loss: black }
    : { win: black, draw, loss: white }
}
