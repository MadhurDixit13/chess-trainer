import { useState } from 'react'
import { puzzlesHash } from '../puzzles/puzzle.ts'
import { THEME_GROUPS, themeName } from '../puzzles/themes.ts'

// Picks themes to practice. PuzzlesPage shows it at #/puzzles/themes.
export function PuzzleThemesPage({ chosen }: { chosen: string[] }) {
  const [selected, setSelected] = useState(chosen)

  function toggle(id: string) {
    setSelected((current) =>
      current.includes(id) ? current.filter((theme) => theme !== id) : [...current, id],
    )
  }

  return (
    <section>
      <h2>Practice by theme</h2>
      <p className="muted">
        Themed puzzles don't change your puzzle rating, since knowing the theme is a
        hint. Pick several to get puzzles with any of them.
      </p>
      <div className="theme-bar">
        <p>
          {selected.length === 0
            ? 'No themes picked yet.'
            : `Picked: ${selected.map(themeName).join(', ')}`}
        </p>
        {selected.length > 0 && (
          <>
            <a className="button-link" href={puzzlesHash(selected)}>
              Start
            </a>
            <button
              type="button"
              className="theme-clear"
              onClick={() => setSelected([])}
            >
              Clear
            </button>
          </>
        )}
        <a href="#/puzzles">Rated puzzles</a>
      </div>
      {THEME_GROUPS.map((group) => (
        <section key={group.title}>
          <h3>{group.title}</h3>
          <div className="theme-grid">
            {group.themes.map((theme) => (
              <button
                key={theme.id}
                type="button"
                className="theme-card"
                aria-pressed={selected.includes(theme.id)}
                onClick={() => toggle(theme.id)}
              >
                <strong>{theme.name}</strong>
                <span>{theme.description}</span>
              </button>
            ))}
          </div>
        </section>
      ))}
    </section>
  )
}
