import type { Move } from 'chess.js'
import { useEffect, useMemo, useState } from 'react'
import { MoveList } from '../analysis/MoveList.tsx'
import { treeFromMainLine } from '../analysis/tree.ts'
import {
  checkPuzzleLine,
  fetchNextPuzzle,
  giveUpPuzzle,
  type PuzzleLineVerdict,
  type PuzzleToSolve,
} from '../api.ts'
import { Board } from '../board/Board.tsx'
import { isGameOver, playUci } from '../board/rules.ts'
import { messageOf } from '../format.ts'
import { PuzzleMode } from '../puzzles/PuzzleMode.tsx'
import { PuzzleResult } from '../puzzles/PuzzleResult.tsx'
import {
  CALCULATION_THEMES,
  FIRST_MOVE_DELAY_MS,
  isLineComplete,
  lineVerdictText,
  mistakeArrows,
  myMoveCount,
  type Position,
  positionAfter,
} from '../puzzles/puzzle.ts'

type Status = 'starting' | 'entering' | 'checking' | 'done'

type Attempt = {
  puzzle: PuzzleToSolve
  // Where my line starts, once the opponent's first move is played.
  start: Position | null
  // My line so far: my moves and the replies I expect.
  line: Move[]
  status: Status
  // When I could start calculating, from performance.now().
  startedAt: number
  // Set once the line is checked, or I give up.
  verdict: PuzzleLineVerdict | null
}

// A position picked from one of the two move lists once the puzzle ends.
// A node's id is the number of half-moves from the start of the line.
type View = { list: 'mine' | 'solution'; nodeId: number }

const FIRST_VIEW: View = { list: 'mine', nodeId: 0 }

function freshAttempt(puzzle: PuzzleToSolve): Attempt {
  return {
    puzzle,
    start: null,
    line: [],
    status: 'starting',
    startedAt: 0,
    verdict: null,
  }
}

// Shows where a line went wrong, the end of a solved line, or the solution's
// start after giving up.
function firstView(verdict: PuzzleLineVerdict, plies: number): View {
  if (verdict.mistake) return { list: 'mine', nodeId: verdict.mistake.ply }
  if (verdict.status === 'solved') return { list: 'mine', nodeId: plies }
  return { list: 'solution', nodeId: 0 }
}

// Calculation mode at #/puzzles/calculation. I enter a whole line from one of
// Lichess's longest puzzles, both sides' moves, and see nothing until I check
// it. It's practice, so my rating stays as it is.
export function PuzzleCalculationPage() {
  const [attempt, setAttempt] = useState<Attempt | null>(null)
  const [view, setView] = useState<View>(FIRST_VIEW)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    fetchNextPuzzle(CALCULATION_THEMES)
      .then((puzzle) => {
        if (!ignore) setAttempt(freshAttempt(puzzle))
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [])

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
              start: positionAfter(first),
              status: 'entering',
              startedAt: performance.now(),
            }
          : current,
      )
    }, FIRST_MOVE_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [puzzle])

  const startFen = attempt?.start?.fen ?? null
  const line = attempt?.line
  const myTree = useMemo(
    () =>
      startFen && line
        ? treeFromMainLine(
            startFen,
            line.map((move) => ({ uci: move.lan, san: move.san })),
          )
        : null,
    [startFen, line],
  )
  const solution = attempt?.verdict?.solution
  const solutionTree = useMemo(
    () => (startFen && solution ? treeFromMainLine(startFen, solution) : null),
    [startFen, solution],
  )

  function play(move: Move) {
    setAttempt((current) =>
      current?.status === 'entering'
        ? { ...current, line: [...current.line, move] }
        : current,
    )
  }

  function takeBack() {
    setAttempt((current) =>
      current?.status === 'entering'
        ? { ...current, line: current.line.slice(0, -1) }
        : current,
    )
  }

  function finish(finished: Attempt, verdict: PuzzleLineVerdict) {
    setView(firstView(verdict, finished.line.length))
    setAttempt((current) =>
      current?.puzzle === finished.puzzle
        ? { ...current, status: 'done', verdict }
        : current,
    )
  }

  // Sends the line, or gives up when `line` is null.
  async function send(line: string[] | null) {
    if (attempt === null || attempt.status !== 'entering') return
    const milliseconds = Math.round(performance.now() - attempt.startedAt)
    const { id } = attempt.puzzle
    setAttempt({ ...attempt, status: 'checking' })
    setError(null)
    try {
      if (line) {
        finish(attempt, await checkPuzzleLine(id, line, milliseconds))
      } else {
        const verdict = await giveUpPuzzle(id, milliseconds, 'calculation')
        finish(attempt, {
          ...verdict,
          status: 'failed',
          mistake: null,
          left_solution_at: null,
        })
      }
    } catch (caught) {
      setError(messageOf(caught))
      // Back to entering, so I can try again.
      setAttempt((current) => (current?.puzzle === attempt.puzzle ? attempt : current))
    }
  }

  async function next() {
    setError(null)
    try {
      const nextPuzzle = await fetchNextPuzzle(CALCULATION_THEMES)
      setView(FIRST_VIEW)
      setAttempt(freshAttempt(nextPuzzle))
    } catch (caught) {
      setError(messageOf(caught))
    }
  }

  const modeLine = <PuzzleMode themes={[]} calculation />
  if (attempt === null) {
    return (
      <section>
        {modeLine}
        {error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>}
      </section>
    )
  }

  const { status, verdict } = attempt
  const done = status === 'done' && verdict !== null
  const movesToFind = attempt.puzzle.moves_to_find
  const lastMove = attempt.line.at(-1)
  const entered: Position = lastMove
    ? positionAfter(lastMove)
    : (attempt.start ?? { fen: attempt.puzzle.fen })
  const complete = isLineComplete(
    attempt.line.length,
    movesToFind,
    isGameOver(entered.fen),
  )

  let shown = entered
  const viewedTree = view.list === 'mine' ? myTree : solutionTree
  const viewed = done && viewedTree ? viewedTree[view.nodeId] : undefined
  if (viewed) {
    shown = {
      fen: viewed.fen,
      lastMove: viewed.move ? [viewed.move.from, viewed.move.to] : undefined,
    }
  }
  const atMistake =
    done && view.list === 'mine' && view.nodeId === verdict.mistake?.ply
  const arrows = atMistake
    ? mistakeArrows(
        verdict,
        attempt.line.map((move) => move.lan),
      )
    : []

  const side = attempt.puzzle.color === 'white' ? 'White' : 'Black'
  let statusText: string
  if (status === 'starting') statusText = "Watch the opponent's move."
  else if (status === 'checking') statusText = 'Checking your line…'
  else if (done) {
    statusText = lineVerdictText(
      verdict,
      attempt.line.map((move) => ({ san: move.san, fenBefore: move.before })),
    )
  } else if (complete) statusText = 'Your line is complete. Check it, or take moves back.'
  else {
    statusText =
      `Calculate ${side}'s line: ${movesToFind} moves. ` +
      'Play the replies you expect as well.'
  }

  return (
    <section className="play-page">
      <div className="play-board">
        <Board
          fen={shown.fen}
          orientation={attempt.puzzle.color}
          lastMove={shown.lastMove}
          arrows={arrows}
          onMove={status === 'entering' && !complete ? play : undefined}
        />
      </div>
      <div className="analysis-panel">
        {modeLine}
        <p className={done ? 'board-status play-result' : 'board-status'}>
          {statusText}
        </p>
        {!done && (
          <p className="muted">
            Your moves: {myMoveCount(attempt.line.length)} of {movesToFind}
          </p>
        )}
        {done && <PuzzleResult verdict={verdict} practice />}
        <div className="board-buttons">
          {done ? (
            <button type="button" onClick={() => void next()}>
              Next puzzle
            </button>
          ) : (
            <>
              <button
                type="button"
                disabled={status !== 'entering' || !complete}
                onClick={() => void send(attempt.line.map((move) => move.lan))}
              >
                Check line
              </button>
              <button
                type="button"
                disabled={status !== 'entering' || attempt.line.length === 0}
                onClick={takeBack}
              >
                Take back
              </button>
              <button
                type="button"
                disabled={status !== 'entering'}
                onClick={() => void send(null)}
              >
                Show solution
              </button>
            </>
          )}
        </div>
        {error && <p className="error">{error}</p>}
        {myTree && !(done && attempt.line.length === 0) && (
          <>
            <h3 className="line-title">Your line</h3>
            <MoveList
              tree={myTree}
              currentId={done && view.list === 'mine' ? view.nodeId : attempt.line.length}
              onSelect={(nodeId) => {
                if (done) setView({ list: 'mine', nodeId })
              }}
            />
          </>
        )}
        {done && solutionTree && (
          <>
            <h3 className="line-title">Solution</h3>
            <MoveList
              tree={solutionTree}
              currentId={view.list === 'solution' ? view.nodeId : -1}
              onSelect={(nodeId) => setView({ list: 'solution', nodeId })}
            />
          </>
        )}
      </div>
    </section>
  )
}
