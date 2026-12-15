import type { Move } from 'chess.js'
import { useEffect, useMemo, useState } from 'react'
import { MoveList } from '../analysis/MoveList.tsx'
import { treeFromMainLine } from '../analysis/tree.ts'
import {
  fetchNextPuzzle,
  fetchPuzzleRating,
  giveUpPuzzle,
  playPuzzleMoves,
  type PuzzleRating,
  type PuzzleToSolve,
  type PuzzleVerdict,
} from '../api.ts'
import { Board } from '../board/Board.tsx'
import { playUci } from '../board/rules.ts'
import { messageOf } from '../format.ts'
import { hashParam, hashPath, useLocationHash } from '../location.ts'
import { PuzzleMode } from '../puzzles/PuzzleMode.tsx'
import { PuzzleResult } from '../puzzles/PuzzleResult.tsx'
import {
  CALCULATION_PATH,
  FIRST_MOVE_DELAY_MS,
  type Position,
  parseThemes,
  positionAfter,
  ratingLabel,
  THEMES_PATH,
} from '../puzzles/puzzle.ts'
import { PuzzleCalculationPage } from './PuzzleCalculationPage.tsx'
import { PuzzleThemesPage } from './PuzzleThemesPage.tsx'

// A pause so I can see the opponent's reply before I answer it.
const REPLY_DELAY_MS = 300

type Status = 'starting' | 'solving' | 'checking' | 'solved' | 'failed'

const STATUS_TEXT: Record<Exclude<Status, 'solving'>, string> = {
  starting: "Watch the opponent's move.",
  checking: 'Checking…',
  solved: 'Solved.',
  failed: 'Not solved. Step through the solution below.',
}

type Attempt = {
  puzzle: PuzzleToSolve
  position: Position
  status: Status
  // My moves so far, as UCI.
  played: string[]
  // When I could start solving, from performance.now().
  startedAt: number
  // Set once the puzzle ends.
  verdict: PuzzleVerdict | null
}

function freshAttempt(puzzle: PuzzleToSolve): Attempt {
  return {
    puzzle,
    position: { fen: puzzle.fen },
    status: 'starting',
    played: [],
    startedAt: 0,
    verdict: null,
  }
}

function pause(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds))
}

// Rated puzzles at #/puzzles, practice at #/puzzles?themes=fork,pin, the
// theme picker at #/puzzles/themes and calculation at #/puzzles/calculation.
export function PuzzlesPage() {
  const hash = useLocationHash()
  const themesParam = hashParam(hash, 'themes')
  // The same list until the themes change, so effects can depend on it.
  const themes = useMemo(() => parseThemes(themesParam), [themesParam])
  if (hashPath(hash) === THEMES_PATH) return <PuzzleThemesPage chosen={themes} />
  if (hashPath(hash) === CALCULATION_PATH) return <PuzzleCalculationPage />
  // A new key starts a fresh trainer when the themes change.
  return <PuzzleTrainer key={themes.join(',')} themes={themes} />
}

function PuzzleTrainer({ themes }: { themes: string[] }) {
  // Themed puzzles are practice, since the theme is a hint.
  const practice = themes.length > 0
  const mode = practice ? 'themes' : 'rated'
  const [rating, setRating] = useState<PuzzleRating | null>(null)
  const [attempt, setAttempt] = useState<Attempt | null>(null)
  // A position picked from the solution once the puzzle ends.
  const [viewId, setViewId] = useState(0)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    Promise.all([fetchPuzzleRating(), fetchNextPuzzle(themes)])
      .then(([loadedRating, puzzle]) => {
        if (ignore) return
        setRating(loadedRating)
        setAttempt(freshAttempt(puzzle))
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [themes])

  // The opponent's first move plays after a pause, so I see what changed.
  const puzzle = attempt?.puzzle ?? null
  useEffect(() => {
    if (puzzle === null) return
    const timer = window.setTimeout(() => {
      const first = playUci(puzzle.fen, puzzle.first_move.uci)
      if (first === null) return
      setAttempt((current) =>
        current?.puzzle === puzzle
          ? {
              ...current,
              position: positionAfter(first),
              status: 'solving',
              startedAt: performance.now(),
            }
          : current,
      )
    }, FIRST_MOVE_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [puzzle])

  // The solution starts from the position after the opponent's first move.
  const solutionTree = useMemo(() => {
    const solution = attempt?.verdict?.solution
    if (!attempt || !solution) return null
    const first = playUci(attempt.puzzle.fen, attempt.puzzle.first_move.uci)
    return first ? treeFromMainLine(first.after, solution) : null
  }, [attempt])

  // Shows the solution at `viewAt`, its position where I went wrong or gave
  // up. My nth move is played from position 2(n - 1), after each reply.
  function end(current: Attempt, verdict: PuzzleVerdict, viewAt: number) {
    const solved = verdict.status === 'solved'
    setViewId(solved ? (verdict.solution?.length ?? 0) : viewAt)
    setAttempt({ ...current, status: solved ? 'solved' : 'failed', verdict })
    // The attempt is saved either way, so a failed refresh keeps the old figure.
    fetchPuzzleRating()
      .then(setRating)
      .catch(() => undefined)
  }

  async function play(move: Move) {
    if (attempt === null || attempt.status !== 'solving') return
    const played = [...attempt.played, move.lan]
    const milliseconds = Math.round(performance.now() - attempt.startedAt)
    const position = positionAfter(move)
    setAttempt({ ...attempt, played, position, status: 'checking' })
    setError(null)
    try {
      const verdict = await playPuzzleMoves(
        attempt.puzzle.id,
        played,
        milliseconds,
        mode,
      )
      if (verdict.status !== 'correct') {
        end({ ...attempt, played, position }, verdict, 2 * (played.length - 1))
        return
      }
      const reply = verdict.reply ? playUci(move.after, verdict.reply.uci) : null
      await pause(REPLY_DELAY_MS)
      setAttempt((current) =>
        current?.puzzle === attempt.puzzle
          ? {
              ...current,
              position: reply ? positionAfter(reply) : position,
              status: 'solving',
            }
          : current,
      )
    } catch (caught) {
      setError(messageOf(caught))
      // Takes the move back, so I can try again.
      setAttempt((current) => (current?.puzzle === attempt.puzzle ? attempt : current))
    }
  }

  async function giveUp() {
    if (attempt === null || attempt.status !== 'solving') return
    const milliseconds = Math.round(performance.now() - attempt.startedAt)
    setAttempt({ ...attempt, status: 'checking' })
    setError(null)
    try {
      const verdict = await giveUpPuzzle(attempt.puzzle.id, milliseconds, mode)
      end(attempt, verdict, 2 * attempt.played.length)
    } catch (caught) {
      setError(messageOf(caught))
      setAttempt((current) => (current?.puzzle === attempt.puzzle ? attempt : current))
    }
  }

  async function next() {
    setError(null)
    try {
      setAttempt(freshAttempt(await fetchNextPuzzle(themes)))
    } catch (caught) {
      setError(messageOf(caught))
    }
  }

  const modeLine = <PuzzleMode themes={themes} />
  if (attempt === null) {
    return (
      <section>
        {modeLine}
        {error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>}
      </section>
    )
  }

  const { status, verdict } = attempt
  const done = status === 'solved' || status === 'failed'
  const viewed = done && solutionTree ? solutionTree[viewId] : null
  const shown: Position = viewed
    ? {
        fen: viewed.fen,
        lastMove: viewed.move ? [viewed.move.from, viewed.move.to] : undefined,
      }
    : attempt.position
  const side = attempt.puzzle.color === 'white' ? 'White' : 'Black'

  let statusText: string
  if (status !== 'solving') statusText = STATUS_TEXT[status]
  else if (attempt.played.length === 0) statusText = `Find the best move for ${side}.`
  else statusText = 'Right. Keep going.'

  return (
    <section className="play-page">
      <div className="play-board">
        <Board
          fen={shown.fen}
          orientation={attempt.puzzle.color}
          lastMove={shown.lastMove}
          player={attempt.puzzle.color}
          onMove={status === 'solving' ? play : undefined}
        />
      </div>
      <div className="analysis-panel">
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
        <p className={done ? 'board-status play-result' : 'board-status'}>
          {statusText}
        </p>
        {done && verdict && <PuzzleResult verdict={verdict} practice={practice} />}
        <div className="board-buttons">
          {done ? (
            <button type="button" onClick={() => void next()}>
              Next puzzle
            </button>
          ) : (
            <button
              type="button"
              disabled={status !== 'solving'}
              onClick={() => void giveUp()}
            >
              Show solution
            </button>
          )}
        </div>
        {error && <p className="error">{error}</p>}
        {done && solutionTree && (
          <MoveList tree={solutionTree} currentId={viewId} onSelect={setViewId} />
        )}
      </div>
    </section>
  )
}
