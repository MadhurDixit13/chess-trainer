import type { Move } from 'chess.js'
import { useEffect, useMemo, useState } from 'react'
import { MoveList } from '../analysis/MoveList.tsx'
import { treeFromMainLine } from '../analysis/tree.ts'
import {
  fetchThinkFirst,
  type RevealedNote,
  revealThinkFirst,
  saveThinkFirstNote,
  startThinkFirst,
  type ThinkFirst,
} from '../api.ts'
import { Board } from '../board/Board.tsx'
import { moveLabel, playUci } from '../board/rules.ts'
import { formatDate, messageOf } from '../format.ts'
import { opponentLabel, resultLabel } from './review.ts'
import {
  choosingText,
  type Draft,
  draftOf,
  gradeText,
  hasNote,
  isChoosing,
  isSaved,
  MAX_NOTE_LENGTH,
} from './thinkFirst.ts'

// How often to ask for the review's progress while Stockfish picks moments.
const POLL_MILLISECONDS = 500

type Props = {
  initial: ThinkFirst
  // Called with the game's state once I've asked for Stockfish's verdict.
  onReveal: (state: ThinkFirst) => void
}

// At each moment Stockfish picked, I write what I was thinking and play what
// I'd play now. Nothing here shows a grade, a score or a best move.
export function ThinkFirstView({ initial, onReveal }: Props) {
  const [state, setState] = useState(initial)
  const [index, setIndex] = useState(0)
  // Null while the moment's note matches the saved one.
  const [draft, setDraft] = useState<Draft | null>(null)
  // A position of the game I'm looking back at. Null shows the moment.
  const [viewing, setViewing] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const tree = useMemo(
    () => treeFromMainLine(initial.start_fen, initial.moves),
    [initial],
  )
  const { source, game_id: gameId } = state

  // Queues the review if the game has none, then polls until Stockfish has
  // picked the moments.
  useEffect(() => {
    if (!isChoosing(state)) return
    let ignore = false
    const queued = state.review_status !== null
    const timer = window.setTimeout(async () => {
      try {
        const next = queued
          ? await fetchThinkFirst(source, gameId)
          : await startThinkFirst(source, gameId)
        if (!ignore) setState(next)
      } catch (caught) {
        if (!ignore) setError(messageOf(caught))
      }
    }, queued ? POLL_MILLISECONDS : 0)
    return () => {
      ignore = true
      window.clearTimeout(timer)
    }
  }, [state, source, gameId])

  const moment = state.moments.at(index)
  const shown = moment && (draft ?? draftOf(moment))
  const last = tree.length - 1

  async function retry() {
    setError(null)
    try {
      setState(await startThinkFirst(source, gameId))
    } catch (caught) {
      setError(messageOf(caught))
    }
  }

  async function save(): Promise<boolean> {
    if (!moment || draft === null) return true
    const sent = draft
    if (isSaved(moment, sent)) {
      setDraft(null)
      return true
    }
    setBusy(true)
    try {
      const next = await saveThinkFirstNote(
        source, gameId, moment.ply, sent.thinking, sent.moveNow?.uci ?? null,
      )
      setState(next)
      // Keeps anything typed while the note was saving.
      setDraft((current) => (current === sent ? null : current))
      setError(null)
      return true
    } catch (caught) {
      setError(messageOf(caught))
      return false
    } finally {
      setBusy(false)
    }
  }

  async function go(next: number) {
    if (await save()) {
      setIndex(next)
      setViewing(null)
    }
  }

  async function reveal() {
    if (!(await save())) return
    setBusy(true)
    try {
      onReveal(await revealThinkFirst(source, gameId))
    } catch (caught) {
      setError(messageOf(caught))
      setBusy(false)
    }
  }

  function edit(change: Partial<Draft>) {
    if (moment) setDraft({ ...(draft ?? draftOf(moment)), ...change })
  }

  // The board shows the moment, with the move I'd play now, or a position
  // I'm looking back at. Before the moments arrive it shows the game's end.
  const before = moment && tree[moment.ply - 1]
  const playedNow = before && shown?.moveNow
    ? playUci(before.fen, shown.moveNow.uci)
    : null
  const node = viewing !== null || !before ? tree[viewing ?? last] : before
  const boardMove = viewing === null && playedNow ? playedNow : node.move
  const canMove = viewing === null && !!moment && !playedNow && !busy

  return (
    <section className="study">
      <div className="study-heading">
        <div>
          <a className="breadcrumb" href="#/review">‹ All games</a>
          <h2>vs. {opponentLabel(state)}</h2>
          <span className="muted">
            {resultLabel(state)} · You played {state.color} ·{' '}
            {formatDate(state.ended_at)}
          </span>
        </div>
        <button className="quiet" disabled={busy} onClick={() => void reveal()}>
          Skip to Stockfish
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="analysis-page">
        <div className="study-position">
          <div className="analysis-board">
            <div className="bar-space" />
            <Board
              fen={viewing === null && playedNow ? playedNow.after : node.fen}
              orientation={state.color}
              lastMove={boardMove ? [boardMove.from, boardMove.to] : undefined}
              player={state.color}
              onMove={canMove
                ? (move: Move) => edit({ moveNow: { uci: move.lan, san: move.san } })
                : undefined}
            />
          </div>
          <small className="board-hint muted">
            {viewing !== null && moment ? (
              <button className="link-button" onClick={() => setViewing(null)}>
                Back to the moment
              </button>
            ) : canMove ? 'Play the move you’d choose now.' : ' '}
          </small>
        </div>
        <div className="study-panel">
          <section className="study-card think-first">
            {moment && before && shown ? (
              <>
                <div className="study-row">
                  <h3>Moment {index + 1} of {state.moments.length}</h3>
                  <div className="moment-steps">
                    {state.moments.map((item, position) => (
                      <button
                        key={item.ply}
                        className="quiet"
                        aria-current={position === index ? 'step' : undefined}
                        disabled={busy}
                        onClick={() => void go(position)}
                      >
                        {position + 1}{hasNote(item) ? ' ✓' : ''}
                      </button>
                    ))}
                  </div>
                </div>
                <p className="muted">
                  Stockfish picked these because your choice mattered. Some
                  may be mistakes and some your best moves. It won’t say which
                  until you’re done.
                </p>
                <p>
                  You played{' '}
                  <strong>
                    {moveLabel(before.fen, tree[moment.ply].move?.san ?? '', true)}
                  </strong>{' '}
                  here.
                </p>
                <label className="think-first-field">
                  What were you thinking when you played it?
                  <textarea
                    rows={4}
                    maxLength={MAX_NOTE_LENGTH}
                    value={shown.thinking}
                    onChange={(event) => edit({ thinking: event.target.value })}
                    onBlur={() => void save()}
                  />
                </label>
                <div className="think-first-field">
                  What would you play now?
                  {shown.moveNow ? (
                    <span>
                      <strong>{moveLabel(before.fen, shown.moveNow.san, true)}</strong>{' '}
                      <button
                        className="link-button"
                        disabled={busy}
                        onClick={() => edit({ moveNow: null })}
                      >
                        Take back
                      </button>
                    </span>
                  ) : (
                    <span className="muted">Move a piece on the board.</span>
                  )}
                </div>
                <div className="study-actions">
                  <button
                    className="quiet"
                    disabled={busy || index === 0}
                    onClick={() => void go(index - 1)}
                  >
                    ‹ Previous
                  </button>
                  {index + 1 < state.moments.length ? (
                    <button disabled={busy} onClick={() => void go(index + 1)}>
                      Next moment ›
                    </button>
                  ) : (
                    <button disabled={busy} onClick={() => void reveal()}>
                      Done · Show Stockfish’s verdict
                    </button>
                  )}
                </div>
              </>
            ) : state.review_status === 'failed' ? (
              <>
                <h3>Think first</h3>
                <p className="error">{state.review_error}</p>
                <button onClick={() => void retry()}>Try again</button>
              </>
            ) : state.review_status === 'done' ? (
              <>
                <h3>Nothing to think about</h3>
                <p>
                  Stockfish found no big mistakes or standout moves of yours in
                  this game.
                </p>
                <button disabled={busy} onClick={() => void reveal()}>
                  Show Stockfish’s review
                </button>
              </>
            ) : (
              <>
                <h3>Think first</h3>
                <p>
                  Stockfish is picking the moments that mattered. At each one,
                  you’ll write what you were thinking and what you’d play now,
                  before it shows anything.
                </p>
                <p className="review-progress">
                  <progress value={state.positions_scored} max={state.position_count} />{' '}
                  {choosingText(state)}
                </p>
                {error && (
                  <button onClick={() => void retry()}>Try again</button>
                )}
                <p className="muted">Replay the game while you wait.</p>
              </>
            )}
          </section>
          <section className="study-card ledger">
            <MoveList
              tree={tree}
              currentId={viewing ?? (moment ? moment.ply - 1 : last)}
              onSelect={(id) => setViewing(moment && id === moment.ply - 1 ? null : id)}
            />
          </section>
        </div>
      </div>
    </section>
  )
}

type NoteProps = {
  note: RevealedNote
  // The position before my move.
  fen: string
}

// My think-first note, shown beside Stockfish's verdict once it's revealed.
export function ThinkFirstNote({ note, fen }: NoteProps) {
  const label = note.move_now_label
  return (
    <section className="study-card">
      <h3>What you thought first</h3>
      {note.thinking ? (
        <p className="think-first-text">{note.thinking}</p>
      ) : (
        <p className="muted">You didn’t write anything here.</p>
      )}
      {note.move_now && (
        <p>
          Your move now: <strong>{moveLabel(fen, note.move_now.san, true)}</strong>{' '}
          · <span className={label ? `label-${label}` : 'muted'}>{gradeText(note)}</span>
        </p>
      )}
    </section>
  )
}
