import { useEffect, useMemo, useState } from 'react'
import {
  fetchNextPuzzle,
  fetchPuzzleRating,
  giveUpPuzzle,
  playPuzzleMoves,
  type PuzzleRating,
  type PuzzleToSolve,
} from '../api.ts'
import { messageOf } from '../format.ts'
import { hashParam, hashPath, useLocationHash } from '../location.ts'
import { PuzzleMode } from '../puzzles/PuzzleMode.tsx'
import { PuzzleSolver } from '../puzzles/PuzzleSolver.tsx'
import {
  CALCULATION_PATH,
  parseThemes,
  ratingLabel,
  THEMES_PATH,
} from '../puzzles/puzzle.ts'
import { SETS_PATH } from '../puzzles/sets.ts'
import { SPRINT_PATH } from '../puzzles/sprint.ts'
import { PuzzleCalculationPage } from './PuzzleCalculationPage.tsx'
import { PuzzleSetsPage } from './PuzzleSetsPage.tsx'
import { PuzzleSprintPage } from './PuzzleSprintPage.tsx'
import { PuzzleThemesPage } from './PuzzleThemesPage.tsx'

// Rated puzzles at #/puzzles, practice at #/puzzles?themes=fork,pin, the
// theme picker at #/puzzles/themes, calculation at #/puzzles/calculation,
// repetition sets at #/puzzles/sets and the sprint at #/puzzles/sprint.
export function PuzzlesPage() {
  const hash = useLocationHash()
  const themesParam = hashParam(hash, 'themes')
  // The same list until the themes change, so effects can depend on it.
  const themes = useMemo(() => parseThemes(themesParam), [themesParam])
  const path = hashPath(hash)
  if (path === THEMES_PATH) return <PuzzleThemesPage chosen={themes} />
  if (path === CALCULATION_PATH) return <PuzzleCalculationPage />
  if (path === SETS_PATH) return <PuzzleSetsPage />
  if (path === SPRINT_PATH) return <PuzzleSprintPage />
  // A new key starts a fresh trainer when the themes change.
  return <PuzzleTrainer key={themes.join(',')} themes={themes} />
}

function PuzzleTrainer({ themes }: { themes: string[] }) {
  // Themed puzzles are practice, since the theme is a hint.
  const practice = themes.length > 0
  const mode = practice ? 'themes' : 'rated'
  const [rating, setRating] = useState<PuzzleRating | null>(null)
  const [puzzle, setPuzzle] = useState<PuzzleToSolve | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    Promise.all([fetchPuzzleRating(), fetchNextPuzzle(themes)])
      .then(([loadedRating, loadedPuzzle]) => {
        if (ignore) return
        setRating(loadedRating)
        setPuzzle(loadedPuzzle)
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [themes])

  const modeLine = <PuzzleMode trainer={mode} themes={themes} />
  if (puzzle === null) {
    return (
      <section>
        {modeLine}
        {error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>}
      </section>
    )
  }

  return (
    <PuzzleSolver
      key={puzzle.id}
      puzzle={puzzle}
      header={
        <>
          {modeLine}
          <p>
            Puzzle rating: <strong>{rating ? ratingLabel(rating) : '…'}</strong>
            {rating && (
              <span className="muted">
                {' '}
                from {rating.attempts} rated{' '}
                {rating.attempts === 1 ? 'puzzle' : 'puzzles'}
              </span>
            )}
          </p>
        </>
      }
      practice={practice}
      playMoves={(moves, milliseconds) =>
        playPuzzleMoves(puzzle.id, moves, milliseconds, mode)
      }
      giveUp={(milliseconds) => giveUpPuzzle(puzzle.id, milliseconds, mode)}
      onEnd={() => {
        // The attempt is saved either way, so a failed refresh keeps the old
        // figure.
        fetchPuzzleRating()
          .then(setRating)
          .catch(() => undefined)
      }}
      onNext={async () => setPuzzle(await fetchNextPuzzle(themes))}
    />
  )
}
