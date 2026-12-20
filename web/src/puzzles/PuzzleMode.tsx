import { Fragment } from 'react'
import { CALCULATION_PATH, themesPageHash } from './puzzle.ts'
import { SETS_PATH } from './sets.ts'
import { SPRINT_PATH } from './sprint.ts'
import { themeName } from './themes.ts'

type Trainer = 'rated' | 'themes' | 'calculation' | 'sets' | 'sprint'

const TRAINERS: { trainer: Trainer; label: string; href: string }[] = [
  { trainer: 'rated', label: 'Rated puzzles', href: '#/puzzles' },
  { trainer: 'themes', label: 'Practice by theme', href: themesPageHash([]) },
  { trainer: 'calculation', label: 'Calculation', href: CALCULATION_PATH },
  { trainer: 'sets', label: 'Repetition sets', href: SETS_PATH },
  { trainer: 'sprint', label: 'Sprint', href: SPRINT_PATH },
]

type PuzzleModeProps = {
  trainer: Trainer
  // The themes being practiced, for the themes trainer.
  themes?: string[]
}

// Which puzzles these are, with links to the other kinds.
export function PuzzleMode({ trainer, themes = [] }: PuzzleModeProps) {
  const others = TRAINERS.filter((other) => other.trainer !== trainer)
  return (
    <p className="puzzle-mode">
      {trainer === 'themes' ? (
        <>
          Practice: {themes.map(themeName).join(', ')} ·{' '}
          <a href={themesPageHash(themes)}>Change themes</a>
        </>
      ) : (
        TRAINERS.find((current) => current.trainer === trainer)?.label
      )}
      {others.map((other) => (
        <Fragment key={other.trainer}>
          {' · '}
          <a href={other.href}>{other.label}</a>
        </Fragment>
      ))}
    </p>
  )
}
