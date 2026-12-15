import { type FormEvent, useEffect, useState } from 'react'
import {
  buildPuzzleSet,
  fetchCurrentPuzzleSet,
  fetchNextSetPuzzle,
  giveUpSetPuzzle,
  playSetPuzzleMoves,
  type PuzzleSet,
  type PuzzleToSolve,
  startNextCycle,
} from '../api.ts'
import { formatDuration, messageOf } from '../format.ts'
import { PuzzleMode } from '../puzzles/PuzzleMode.tsx'
import { PuzzleSolver } from '../puzzles/PuzzleSolver.tsx'
import {
  currentCycle,
  cycleProgress,
  DEFAULT_SET_SIZE,
  isCycleOpen,
  SET_SIZES,
  setDescription,
  solvedText,
  targetResult,
} from '../puzzles/sets.ts'

type Loaded = {
  set: PuzzleSet | null
  // The puzzle to solve, or null when the cycle is over.
  puzzle: PuzzleToSolve | null
}

// The cycle's next puzzle, and the set again so its progress is current.
// No puzzle means the cycle has ended.
async function loadNext(setId: number): Promise<Loaded> {
  const puzzle = await fetchNextSetPuzzle(setId)
  return { set: await fetchCurrentPuzzleSet(), puzzle }
}

async function loadCurrent(): Promise<Loaded> {
  const set = await fetchCurrentPuzzleSet()
  if (set === null || !isCycleOpen(set)) return { set, puzzle: null }
  return loadNext(set.id)
}

// Repetition sets at #/puzzles/sets: a fixed set of puzzles, solved again in
// cycles that each aim for half the previous cycle's time. Sets leave my
// puzzle rating alone.
export function PuzzleSetsPage() {
  // Undefined until the first load.
  const [loaded, setLoaded] = useState<Loaded | undefined>(undefined)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    loadCurrent()
      .then((result) => {
        if (!ignore) setLoaded(result)
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [])

  // Runs a step that changes the set, such as starting a cycle.
  async function run(step: () => Promise<Loaded>) {
    setBusy(true)
    setError(null)
    try {
      setLoaded(await step())
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setBusy(false)
    }
  }

  function build(size: number) {
    void run(async () => loadNext((await buildPuzzleSet(size)).id))
  }

  const modeLine = <PuzzleMode trainer="sets" />
  const errorLine = error && <p className="error">{error}</p>
  if (loaded === undefined) {
    return (
      <section>
        {modeLine}
        {errorLine ?? <p className="muted">Loading…</p>}
      </section>
    )
  }

  const { set, puzzle } = loaded
  if (set === null) {
    return (
      <section className="puzzle-sets">
        {modeLine}
        <h2>Repetition sets</h2>
        <p>
          A set is a fixed group of puzzles that you solve again and again. Each
          cycle goes through every puzzle once, in a new order, and aims for half
          the time of the cycle before.
        </p>
        <p className="muted">
          The puzzles are rated up to 300 below your puzzle rating, so the work is
          speed on patterns you can already find. Sets don't change your rating.
        </p>
        <SetBuilder busy={busy} onBuild={build} />
        {errorLine}
      </section>
    )
  }

  const cycle = currentCycle(set)
  if (puzzle !== null && cycle !== null) {
    return (
      <PuzzleSolver
        // A puzzle comes back in every cycle, so the cycle is part of the key.
        key={`${set.id}-${cycle.number}-${puzzle.id}`}
        puzzle={puzzle}
        header={
          <>
            {modeLine}
            <p>{cycleProgress(set, cycle)}</p>
          </>
        }
        practice
        playMoves={(moves, milliseconds) =>
          playSetPuzzleMoves(set.id, puzzle.id, moves, milliseconds)
        }
        giveUp={(milliseconds) => giveUpSetPuzzle(set.id, puzzle.id, milliseconds)}
        onEnd={() => {
          // Counts the puzzle in the progress line. A failed refresh only
          // leaves it a puzzle behind.
          fetchCurrentPuzzleSet()
            .then((fresh) => {
              if (fresh) setLoaded((current) => current && { ...current, set: fresh })
            })
            .catch(() => undefined)
        }}
        nextLabel={isCycleOpen(set) ? 'Next puzzle' : 'See the results'}
        onNext={async () => setLoaded(await loadNext(set.id))}
      />
    )
  }

  const nextNumber = (cycle?.number ?? 0) + 1
  return (
    <section className="puzzle-sets">
      {modeLine}
      <h2>Repetition sets</h2>
      <p className="muted">{setDescription(set)}</p>
      <table className="ratings">
        <thead>
          <tr>
            <th>Cycle</th>
            <th>Solved</th>
            <th>Time</th>
            <th>Target</th>
          </tr>
        </thead>
        <tbody>
          {set.cycles.map((row) => (
            <tr key={row.number}>
              <td>{row.number}</td>
              <td>{solvedText(row)}</td>
              <td>{formatDuration(row.milliseconds)}</td>
              <td>
                {row.target_milliseconds === null
                  ? '–'
                  : formatDuration(row.target_milliseconds)}
                {row.finished_at !== null && targetResult(row) && (
                  <span className="muted"> · {targetResult(row)}</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="board-buttons">
        {isCycleOpen(set) ? (
          <button
            type="button"
            disabled={busy}
            onClick={() => void run(() => loadNext(set.id))}
          >
            Continue cycle {cycle?.number}
          </button>
        ) : (
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void run(async () => loadNext((await startNextCycle(set.id)).id))
            }
          >
            Start cycle {nextNumber}
          </button>
        )}
      </div>
      {set.next_target_milliseconds !== null && (
        <p className="muted">
          Cycle {nextNumber} aims for {formatDuration(set.next_target_milliseconds)},
          half the time of cycle {nextNumber - 1}. Start it when you're ready.
        </p>
      )}
      {errorLine}
      <details className="new-set">
        <summary>Build a new set</summary>
        <p className="muted">
          The new set takes this one's place here. Its puzzles are ones you haven't
          seen in any trainer.
        </p>
        <SetBuilder busy={busy} onBuild={build} />
      </details>
    </section>
  )
}

function SetBuilder({
  busy,
  onBuild,
}: {
  busy: boolean
  onBuild: (size: number) => void
}) {
  const [size, setSize] = useState(DEFAULT_SET_SIZE)

  function submit(event: FormEvent) {
    event.preventDefault()
    onBuild(size)
  }

  return (
    <form className="play-setup" onSubmit={submit}>
      <fieldset>
        <legend>Puzzles in the set</legend>
        {SET_SIZES.map((value) => (
          <label key={value}>
            <input
              type="radio"
              name="set-size"
              checked={size === value}
              onChange={() => setSize(value)}
            />{' '}
            {value}
          </label>
        ))}
      </fieldset>
      <div>
        <button type="submit" disabled={busy}>
          {busy ? 'Building…' : 'Build the set'}
        </button>
      </div>
    </form>
  )
}
