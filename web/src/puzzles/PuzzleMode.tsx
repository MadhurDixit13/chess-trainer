import { CALCULATION_PATH, themesPageHash } from './puzzle.ts'
import { themeName } from './themes.ts'

type PuzzleModeProps = {
  // Themes being practiced. None for rated puzzles or calculation.
  themes: string[]
  calculation?: boolean
}

// Which puzzles these are, with links to the other kinds.
export function PuzzleMode({ themes, calculation = false }: PuzzleModeProps) {
  if (calculation) {
    return (
      <p className="puzzle-mode">
        Calculation · <a href="#/puzzles">Rated puzzles</a> ·{' '}
        <a href={themesPageHash([])}>Practice by theme</a>
      </p>
    )
  }
  if (themes.length === 0) {
    return (
      <p className="puzzle-mode">
        Rated puzzles · <a href={themesPageHash([])}>Practice by theme</a> ·{' '}
        <a href={CALCULATION_PATH}>Calculation</a>
      </p>
    )
  }
  return (
    <p className="puzzle-mode">
      Practice: {themes.map(themeName).join(', ')} ·{' '}
      <a href={themesPageHash(themes)}>Change themes</a> ·{' '}
      <a href="#/puzzles">Rated puzzles</a>
    </p>
  )
}
