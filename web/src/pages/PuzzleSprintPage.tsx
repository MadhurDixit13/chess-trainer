import type { Move } from 'chess.js'
import { type FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { MoveList } from '../analysis/MoveList.tsx'
import { treeFromMainLine } from '../analysis/tree.ts'
import {
  fetchNextSprintPuzzle,
  fetchSprintHistory,
  finishSprint,
  playSprintPuzzleMoves,
  type PuzzleSprint,
  type PuzzleToSolve,
  type SprintHistory,
  type SprintResult,
  type SprintSeconds,
  startSprint,
} from '../api.ts'
import { Board } from '../board/Board.tsx'
import { playUci } from '../board/rules.ts'
import { formatDate, formatDuration, messageOf } from '../format.ts'
import { formatClock, useCountdown } from '../play/clock.ts'
import { PuzzleMode } from '../puzzles/PuzzleMode.tsx'
import { type Position, positionAfter } from '../puzzles/puzzle.ts'
import {
  bestComparison,
  bestText,
  clockDeadline,
  DEFAULT_SPRINT_LENGTH,
  firstToReview,
  SPRINT_FIRST_MOVE_DELAY_MS,
  SPRINT_LENGTHS,
  SPRINT_REPLY_DELAY_MS,
  scoreText,
  sprintLengthLabel,
  timeLeft,
} from '../puzzles/sprint.ts'

type View =
  | { kind: 'start' }
  | { kind: 'running'; sprint: PuzzleSprint }
  | { kind: 'result'; result: SprintResult }

// The puzzle sprint at #/puzzles/sprint: short puzzles against the clock,
// each a little harder than the last. Sprints leave my puzzle rating alone.
export function PuzzleSprintPage() {
  const [view, setView] = useState<View>({ kind: 'start' })
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function begin(seconds: SprintSeconds) {
    setStarting(true)
    setError(null)
    try {
      setView({ kind: 'running', sprint: await startSprint(seconds) })
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setStarting(false)
    }
  }

  if (view.kind === 'running') {
    return (
      <SprintRun
        key={view.sprint.id}
        sprint={view.sprint}
        onFinish={(result) => setView({ kind: 'result', result })}
      />
    )
  }
  if (view.kind === 'result') {
    return (
      <SprintReview
        result={view.result}
        busy={starting}
        error={error}
        onAgain={() => void begin(view.result.sprint.seconds)}
        onDone={() => {
          setError(null)
          setView({ kind: 'start' })
        }}
      />
    )
  }
  return <SprintStart busy={starting} error={error} onStart={(seconds) => void begin(seconds)} />
}

function SprintStart({
  busy,
  error,
  onStart,
}: {
  busy: boolean
  error: string | null
  onStart: (seconds: SprintSeconds) => void
}) {
  const [seconds, setSeconds] = useState<SprintSeconds>(DEFAULT_SPRINT_LENGTH)
  const [history, setHistory] = useState<SprintHistory | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)

  // Fetched each time the start page shows, so a sprint just finished is listed.
  useEffect(() => {
    let ignore = false
    fetchSprintHistory()
      .then((loaded) => {
        if (!ignore) setHistory(loaded)
      })
      .catch((caught: unknown) => {
        if (!ignore) setLoadError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [])

  function submit(event: FormEvent) {
    event.preventDefault()
    onStart(seconds)
  }

  return (
    <section>
      <PuzzleMode trainer="sprint" />
      <h2>Puzzle sprint</h2>
      <p>
        Solve as many short puzzles as you can before the clock runs out. The first is
        well below your puzzle rating, and each one after it is a little harder.
      </p>
      <p className="muted">
        A miss takes 10 seconds off the clock, so guessing doesn't pay. The puzzle on
        the board when time runs out doesn't count. Sprints don't change your rating.
      </p>
      <form className="play-setup" onSubmit={submit}>
        <fieldset>
          <legend>Clock</legend>
          {SPRINT_LENGTHS.map((value) => (
            <label key={value}>
              <input
                type="radio"
                name="sprint-length"
                checked={seconds === value}
                onChange={() => setSeconds(value)}
              />{' '}
              {sprintLengthLabel(value)}
            </label>
          ))}
        </fieldset>
        <div>
          <button type="submit" disabled={busy}>
            {busy ? 'Starting…' : 'Start the sprint'}
          </button>
        </div>
      </form>
      {error && <p className="error">{error}</p>}
      {loadError && <p className="error">{loadError}</p>}
      {history && <SprintRecords history={history} />}
    </section>
  )
}

function SprintRecords({ history }: { history: SprintHistory }) {
  if (history.recent.length === 0) return null
  return (
    <div className="past-games">
      <p>Best: {bestText(history.best)}</p>
      <table className="ratings">
        <thead>
          <tr>
            <th>Date</th>
            <th>Clock</th>
            <th>Solved</th>
            <th>Missed</th>
            <th>Hardest solved</th>
          </tr>
        </thead>
        <tbody>
          {history.recent.map((sprint) => (
            <tr key={sprint.id}>
              <td>{formatDate(sprint.started_at)}</td>
              <td>{sprintLengthLabel(sprint.seconds)}</td>
              <td>{sprint.solved}</td>
              <td>{sprint.missed}</td>
              <td>{sprint.top_rating ?? '–'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// 'loading' keeps the last puzzle on the board while the next one comes.
type Stage = 'loading' | 'starting' | 'solving' | 'checking'

type Current = {
  puzzle: PuzzleToSolve
  position: Position
  stage: Stage
  // My moves in this puzzle so far, as UCI.
  played: string[]
  // When I could start solving, from performance.now().
  startedAt: number
}

function freshPuzzle(puzzle: PuzzleToSolve): Current {
  return {
    puzzle,
    position: { fen: puzzle.fen },
    stage: 'starting',
    played: [],
    startedAt: 0,
  }
}

function pause(milliseconds: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds))
}

// One sprint, from the first puzzle until the clock runs out. Each puzzle
// ends at its first wrong move or its last right one, and the next appears
// at once. Solutions wait for the end.
function SprintRun({
  sprint,
  onFinish,
}: {
  sprint: PuzzleSprint
  onFinish: (result: SprintResult) => void
}) {
  const [current, setCurrent] = useState<Current | null>(null)
  // Null until the first puzzle is ready to solve.
  const [clockStartedAt, setClockStartedAt] = useState<number | null>(null)
  const [solved, setSolved] = useState(0)
  const [missed, setMissed] = useState(0)
  const [last, setLast] = useState<'solved' | 'missed' | null>(null)
  const [ending, setEnding] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // Async code reads this, so replies that arrive after time runs out
  // change nothing.
  const over = useRef(false)

  const countdown = useCountdown(
    sprint.seconds * 1000,
    clockStartedAt ?? 0,
    clockStartedAt !== null && !ending,
  )
  const left = ending ? 0 : timeLeft(countdown, missed)
  const deadline =
    clockStartedAt === null ? null : clockDeadline(clockStartedAt, sprint.seconds, missed)
  const stage = current?.stage
  const puzzle = current?.puzzle

  useEffect(() => {
    let ignore = false
    fetchNextSprintPuzzle(sprint.id)
      .then((first) => {
        if (!ignore) setCurrent(freshPuzzle(first))
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [sprint.id])

  // The opponent's first move plays after a pause, so I see what changed.
  // The clock starts with the first puzzle.
  useEffect(() => {
    if (!puzzle) return
    const timer = window.setTimeout(() => {
      const first = playUci(puzzle.fen, puzzle.first_move.uci)
      if (first === null) return
      const now = performance.now()
      setCurrent((shown) =>
        shown && shown.puzzle === puzzle
          ? { ...shown, position: positionAfter(first), stage: 'solving', startedAt: now }
          : shown,
      )
      setClockStartedAt((started) => started ?? now)
    }, SPRINT_FIRST_MOVE_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [puzzle])

  // Ends the sprint when the clock reaches zero. A move being checked was
  // played in time, so the sprint ends after its verdict.
  useEffect(() => {
    if (deadline === null || ending || stage === 'checking') return
    const timer = window.setTimeout(
      () => {
        over.current = true
        setEnding(true)
        finishSprint(sprint.id)
          .then(onFinish)
          .catch((caught: unknown) => setError(messageOf(caught)))
      },
      Math.max(0, deadline - performance.now()),
    )
    return () => window.clearTimeout(timer)
  }, [deadline, ending, stage, sprint.id, onFinish])

  async function loadNext() {
    try {
      const next = await fetchNextSprintPuzzle(sprint.id)
      if (!over.current) setCurrent(freshPuzzle(next))
    } catch (caught) {
      if (!over.current) setError(messageOf(caught))
    }
  }

  async function play(move: Move) {
    if (current === null || current.stage !== 'solving' || over.current) return
    const played = [...current.played, move.lan]
    const milliseconds = Math.round(performance.now() - current.startedAt)
    const position = positionAfter(move)
    setCurrent({ ...current, played, position, stage: 'checking' })
    setError(null)
    try {
      const verdict = await playSprintPuzzleMoves(
        sprint.id,
        current.puzzle.id,
        played,
        milliseconds,
      )
      if (verdict.status === 'correct') {
        const reply = verdict.reply ? playUci(move.after, verdict.reply.uci) : null
        await pause(SPRINT_REPLY_DELAY_MS)
        setCurrent((shown) =>
          shown && {
            ...shown,
            position: reply ? positionAfter(reply) : position,
            stage: 'solving',
          },
        )
        return
      }
      const wasSolved = verdict.status === 'solved'
      if (wasSolved) setSolved((count) => count + 1)
      else setMissed((count) => count + 1)
      setLast(wasSolved ? 'solved' : 'missed')
      setCurrent((shown) => shown && { ...shown, stage: 'loading' })
      if (!over.current) await loadNext()
    } catch (caught) {
      if (over.current) return
      setError(messageOf(caught))
      // Takes the move back, so I can try again.
      setCurrent(current)
    }
  }

  function retryFinish() {
    setError(null)
    finishSprint(sprint.id)
      .then(onFinish)
      .catch((caught: unknown) => setError(messageOf(caught)))
  }

  const modeLine = <PuzzleMode trainer="sprint" />
  if (current === null) {
    return (
      <section>
        {modeLine}
        {error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>}
      </section>
    )
  }

  const side = current.puzzle.color === 'white' ? 'White' : 'Black'
  // A move being checked isn't known to be right yet.
  const found = current.stage === 'checking' ? current.played.length - 1 : current.played.length
  let statusText: string
  if (ending) statusText = "Time's up."
  else if (current.stage === 'starting' || current.stage === 'loading') {
    statusText = "Watch the opponent's move."
  } else if (found === 0) statusText = `Find the best move for ${side}.`
  else statusText = 'Right. Keep going.'
  const running = clockStartedAt !== null && !ending
  const low = running && left < 10_000

  return (
    <section className="play-page">
      <div className="play-board">
        <div className={['clock', running ? 'running' : '', low ? 'low' : ''].join(' ')}>
          <span>Time left</span>
          <span className="clock-time">{formatClock(left)}</span>
        </div>
        <Board
          fen={current.position.fen}
          orientation={current.puzzle.color}
          lastMove={current.position.lastMove}
          player={current.puzzle.color}
          onMove={current.stage === 'solving' && !ending ? play : undefined}
        />
      </div>
      <div className="analysis-panel">
        {modeLine}
        <p className="sprint-score">{scoreText({ solved, missed })}</p>
        <p className="board-status">{statusText}</p>
        {last && !ending && (
          <p className={last === 'solved' ? 'rating-up' : 'rating-down'}>
            {last === 'solved' ? 'Solved.' : 'Missed: 10 seconds off the clock.'}
          </p>
        )}
        {error && <p className="error">{error}</p>}
        {ending && error && (
          <div className="board-buttons">
            <button type="button" onClick={retryFinish}>
              Try again
            </button>
          </div>
        )}
        {!ending && error && current.stage === 'loading' && (
          <div className="board-buttons">
            <button type="button" onClick={() => void loadNext()}>
              Try again
            </button>
          </div>
        )}
      </div>
    </section>
  )
}

// How the sprint went, and each puzzle's solution to step through.
function SprintReview({
  result,
  busy,
  error,
  onAgain,
  onDone,
}: {
  result: SprintResult
  busy: boolean
  error: string | null
  onAgain: () => void
  onDone: () => void
}) {
  const [selected, setSelected] = useState(() => firstToReview(result))
  // A position in the chosen puzzle's solution.
  const [viewId, setViewId] = useState(0)
  const { sprint } = result
  const chosen = selected === null ? null : result.puzzles[selected]

  // The solution starts from the position after the opponent's first move.
  const firstMove = useMemo(
    () => (chosen ? playUci(chosen.puzzle.fen, chosen.puzzle.first_move.uci) : null),
    [chosen],
  )
  const tree = useMemo(
    () => (chosen && firstMove ? treeFromMainLine(firstMove.after, chosen.solution) : null),
    [chosen, firstMove],
  )
  const node = tree ? tree[viewId] : null
  let lastMove: Position['lastMove']
  if (node?.move) lastMove = [node.move.from, node.move.to]
  else if (firstMove) lastMove = [firstMove.from, firstMove.to]

  function select(index: number) {
    setSelected(index)
    setViewId(0)
  }

  return (
    <section className="play-page">
      <div className="play-board">
        {chosen && node ? (
          <>
            <Board fen={node.fen} orientation={chosen.puzzle.color} lastMove={lastMove} />
            {tree && <MoveList tree={tree} currentId={viewId} onSelect={setViewId} />}
          </>
        ) : (
          <p className="muted">No puzzle was finished before time ran out.</p>
        )}
      </div>
      <div className="analysis-panel">
        <PuzzleMode trainer="sprint" />
        <p className="board-status play-result">Time's up: {sprint.solved} solved.</p>
        <p>{bestComparison(result)}</p>
        <p className="muted">
          {scoreText(sprint)}
          {sprint.top_rating !== null && ` · hardest solved: ${sprint.top_rating}`}
        </p>
        <div className="board-buttons">
          <button type="button" disabled={busy} onClick={onAgain}>
            {busy ? 'Starting…' : 'Another sprint'}
          </button>
          <button type="button" onClick={onDone}>
            Done
          </button>
        </div>
        {error && <p className="error">{error}</p>}
        {result.puzzles.length > 0 && (
          <table className="ratings">
            <thead>
              <tr>
                <th>Puzzle</th>
                <th>Rating</th>
                <th>Result</th>
                <th>Time</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {result.puzzles.map((item, index) => (
                <tr key={item.puzzle.id} className={index === selected ? 'anchor' : ''}>
                  <td>{index + 1}</td>
                  <td>{item.rating}</td>
                  <td className={item.solved ? 'rating-up' : 'rating-down'}>
                    {item.solved ? 'Solved' : 'Missed'}
                  </td>
                  <td>{formatDuration(item.milliseconds)}</td>
                  <td>
                    <button
                      type="button"
                      disabled={index === selected}
                      onClick={() => select(index)}
                    >
                      Show
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  )
}
