import type { Move } from 'chess.js'
import { type ReactNode, useEffect, useMemo, useState } from 'react'
import { MoveList } from '../analysis/MoveList.tsx'
import { treeFromMainLine } from '../analysis/tree.ts'
import type { PuzzleToSolve, PuzzleVerdict } from '../api.ts'
import { Board } from '../board/Board.tsx'
import { playUci } from '../board/rules.ts'
import { messageOf } from '../format.ts'
import { PuzzleResult } from './PuzzleResult.tsx'
import { FIRST_MOVE_DELAY_MS, type Position, positionAfter } from './puzzle.ts'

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
  position: Position
  status: Status
  // My moves so far, as UCI.
  played: string[]
  // When I could start solving, from performance.now().
  startedAt: number
  // Set once the puzzle ends.
  verdict: PuzzleVerdict | null
}

type PuzzleSolverProps = {
  // Give each puzzle its own key, so the solver starts fresh.
  puzzle: PuzzleToSolve
  // Shown above the status, such as which puzzles these are.
  header: ReactNode
  // Practice leaves my rating alone, and the result says so.
  practice: boolean
  // Sends every move I've played so far, and the time since I could start.
  playMoves: (moves: string[], milliseconds: number) => Promise<PuzzleVerdict>
  giveUp: (milliseconds: number) => Promise<PuzzleVerdict>
  // Runs once the puzzle ends, such as to refresh my rating.
  onEnd?: (verdict: PuzzleVerdict) => void
  // The button that appears once the puzzle ends.
  nextLabel?: string
  onNext: () => Promise<void>
}

function pause(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds))
}

// Solves one puzzle move by move. The opponent's first move plays, the
// server checks each of mine and sends the reply, and the solution shows at
// the end.
export function PuzzleSolver({
  puzzle,
  header,
  practice,
  playMoves,
  giveUp,
  onEnd,
  nextLabel = 'Next puzzle',
  onNext,
}: PuzzleSolverProps) {
  const [attempt, setAttempt] = useState<Attempt>({
    position: { fen: puzzle.fen },
    status: 'starting',
    played: [],
    startedAt: 0,
    verdict: null,
  })
  // A position picked from the solution once the puzzle ends.
  const [viewId, setViewId] = useState(0)
  const [error, setError] = useState<string | null>(null)

  // The opponent's first move plays after a pause, so I see what changed.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const first = playUci(puzzle.fen, puzzle.first_move.uci)
      if (first === null) return
      setAttempt((current) => ({
        ...current,
        position: positionAfter(first),
        status: 'solving',
        startedAt: performance.now(),
      }))
    }, FIRST_MOVE_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [puzzle])

  // The solution starts from the position after the opponent's first move.
  const solution = attempt.verdict?.solution
  const solutionTree = useMemo(() => {
    if (!solution) return null
    const first = playUci(puzzle.fen, puzzle.first_move.uci)
    return first ? treeFromMainLine(first.after, solution) : null
  }, [puzzle, solution])

  // Shows the solution at `viewAt`, its position where I went wrong or gave
  // up. My nth move is played from position 2(n - 1), after each reply.
  function end(current: Attempt, verdict: PuzzleVerdict, viewAt: number) {
    const solved = verdict.status === 'solved'
    setViewId(solved ? (verdict.solution?.length ?? 0) : viewAt)
    setAttempt({ ...current, status: solved ? 'solved' : 'failed', verdict })
    onEnd?.(verdict)
  }

  async function play(move: Move) {
    if (attempt.status !== 'solving') return
    const played = [...attempt.played, move.lan]
    const milliseconds = Math.round(performance.now() - attempt.startedAt)
    const position = positionAfter(move)
    setAttempt({ ...attempt, played, position, status: 'checking' })
    setError(null)
    try {
      const verdict = await playMoves(played, milliseconds)
      if (verdict.status !== 'correct') {
        end({ ...attempt, played, position }, verdict, 2 * (played.length - 1))
        return
      }
      const reply = verdict.reply ? playUci(move.after, verdict.reply.uci) : null
      await pause(REPLY_DELAY_MS)
      setAttempt((current) => ({
        ...current,
        position: reply ? positionAfter(reply) : position,
        status: 'solving',
      }))
    } catch (caught) {
      setError(messageOf(caught))
      // Takes the move back, so I can try again.
      setAttempt(attempt)
    }
  }

  async function showSolution() {
    if (attempt.status !== 'solving') return
    const milliseconds = Math.round(performance.now() - attempt.startedAt)
    setAttempt({ ...attempt, status: 'checking' })
    setError(null)
    try {
      end(attempt, await giveUp(milliseconds), 2 * attempt.played.length)
    } catch (caught) {
      setError(messageOf(caught))
      setAttempt(attempt)
    }
  }

  async function next() {
    setError(null)
    try {
      await onNext()
    } catch (caught) {
      setError(messageOf(caught))
    }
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
  const side = puzzle.color === 'white' ? 'White' : 'Black'

  let statusText: string
  if (status !== 'solving') statusText = STATUS_TEXT[status]
  else if (attempt.played.length === 0) statusText = `Find the best move for ${side}.`
  else statusText = 'Right. Keep going.'

  return (
    <section className="play-page">
      <div className="play-board">
        <Board
          fen={shown.fen}
          orientation={puzzle.color}
          lastMove={shown.lastMove}
          player={puzzle.color}
          onMove={status === 'solving' ? play : undefined}
        />
      </div>
      <div className="analysis-panel">
        {header}
        <p className={done ? 'board-status play-result' : 'board-status'}>
          {statusText}
        </p>
        {done && verdict && <PuzzleResult verdict={verdict} practice={practice} />}
        <div className="board-buttons">
          {done ? (
            <button type="button" onClick={() => void next()}>
              {nextLabel}
            </button>
          ) : (
            <button
              type="button"
              disabled={status !== 'solving'}
              onClick={() => void showSolution()}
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
