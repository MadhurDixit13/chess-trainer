import type { PuzzleVerdict } from '../api.ts'
import { ratingChange } from './puzzle.ts'
import { themeName } from './themes.ts'

// How a finished puzzle went for my rating, and where the puzzle came from.
export function PuzzleResult({
  verdict,
  practice,
}: {
  verdict: PuzzleVerdict
  practice: boolean
}) {
  const { rating, puzzle } = verdict
  let changeClass = 'muted'
  if (rating && rating.after > rating.before) changeClass = 'rating-up'
  if (rating && rating.after < rating.before) changeClass = 'rating-down'
  return (
    <div>
      {rating && (
        <p>
          Your rating: {rating.after}{' '}
          <span className={changeClass}>{ratingChange(rating, practice)}</span>
        </p>
      )}
      {puzzle && (
        <p className="muted">
          Puzzle rated {puzzle.rating} ·{' '}
          {puzzle.themes.map(themeName).join(', ')} ·{' '}
          <a href={puzzle.game_url} target="_blank" rel="noreferrer">
            The game on Lichess
          </a>
        </p>
      )}
    </div>
  )
}
