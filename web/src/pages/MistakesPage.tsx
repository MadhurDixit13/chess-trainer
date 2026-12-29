import type { Move } from 'chess.js'
import { useEffect, useMemo, useState } from 'react'
import { MoveList } from '../analysis/MoveList.tsx'
import { treeFromMainLine } from '../analysis/tree.ts'
import {
  answerMistake,
  fetchMistakeSummary,
  fetchNextMistake,
  type GradedMove,
  type MistakeCard,
  type MistakeRating,
  type MistakeSummary,
  type MistakeVerdict,
  rateMistake,
  removeMistake,
} from '../api.ts'
import { Board } from '../board/Board.tsx'
import { moveLabel } from '../board/rules.ts'
import { formatDate, messageOf } from '../format.ts'
import {
  comesBackText,
  doneText,
  gapText,
  RATING_NAMES,
  uciSquares,
  verdictArrows,
  waitingText,
} from '../mistakes/mistakes.ts'
import { labelText, opponentLabel, reviewHash } from '../review/review.ts'

// The mistake bank, at #/review/mistakes. It shows one card at a time: a
// position where I went wrong in a game. I play the move I'd choose now,
// Stockfish judges it, and my rating of a right answer sets when the card
// comes back.
export function MistakesPage() {
  const [summary, setSummary] = useState<MistakeSummary | null>(null)
  // Undefined until the first card loads. Null once I'm done for the day.
  const [card, setCard] = useState<MistakeCard | null | undefined>(undefined)
  const [error, setError] = useState<string | null>(null)
  // Bumped to load the next card. The card on screen stays until it arrives.
  const [round, setRound] = useState(0)

  useEffect(() => {
    let ignore = false
    async function load() {
      try {
        // The first request banks any game I've revealed since the last
        // visit, so the two go one after the other.
        const counts = await fetchMistakeSummary()
        const next = await fetchNextMistake()
        if (ignore) return
        setSummary(counts)
        setCard(next)
        setError(null)
      } catch (caught) {
        if (!ignore) setError(messageOf(caught))
      }
    }
    void load()
    return () => {
      ignore = true
    }
  }, [round])

  const waiting = summary ? waitingText(summary) : ''

  return (
    <section className="study">
      <div className="study-heading">
        <div>
          <a className="breadcrumb" href="#/review">‹ All games</a>
          <h2>Mistake bank</h2>
          <span className="muted">
            Positions from your games where you went wrong. Each one comes back
            just before you’d forget it.
          </span>
        </div>
        {summary && summary.total > 0 && (
          <strong>{waiting || 'Nothing due today'}</strong>
        )}
      </div>
      {error && (
        <p className="error">
          {error}{' '}
          <button className="quiet" onClick={() => setRound(round + 1)}>
            Try again
          </button>
        </p>
      )}
      {card === undefined ? (
        !error && <p className="muted">Loading…</p>
      ) : card === null ? (
        <DoneCard summary={summary} />
      ) : (
        // The key starts each card with fresh state.
        <CardView
          key={card.id}
          card={card}
          onSummary={setSummary}
          onDone={() => setRound(round + 1)}
        />
      )}
    </section>
  )
}

function DoneCard({ summary }: { summary: MistakeSummary | null }) {
  if (summary === null || summary.total === 0) {
    return (
      <section className="study-card">
        <h3>No cards yet</h3>
        <p>
          Each mistake, miss or blunder of yours becomes a card once Stockfish
          has reviewed the game and you’ve seen its verdict.
        </p>
        <a className="button-link" href="#/review">Review a game</a>
      </section>
    )
  }
  return (
    <section className="study-card">
      <h3>Done for today</h3>
      <p>{doneText(summary)}</p>
      <a className="button-link" href="#/review">Review a game</a>
    </section>
  )
}

type CardViewProps = {
  card: MistakeCard
  // Called with the bank's counts whenever an answer changes them.
  onSummary: (summary: MistakeSummary) => void
  // Called once the card is finished, to load the next one.
  onDone: () => void
}

function CardView({ card, onSummary, onDone }: CardViewProps) {
  // The move I answered with, while Stockfish judges it.
  const [answer, setAnswer] = useState<Move | null>(null)
  const [verdict, setVerdict] = useState<MistakeVerdict | null>(null)
  // When the verdict arrived, as Unix seconds, to word each rating's gap.
  const [judgedAt, setJudgedAt] = useState(0)
  // A position in Stockfish's line, picked once the verdict shows.
  const [viewId, setViewId] = useState(0)
  // True while a request runs, and from then on once the card is finished.
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Stockfish's line from the card's position. Node 0 is that position.
  const line = useMemo(
    () => (verdict ? treeFromMainLine(card.fen, verdict.best_line) : null),
    [card, verdict],
  )

  // `move` is null when I ask to see the answer.
  async function submit(move: Move | null) {
    if (busy || verdict) return
    setBusy(true)
    setAnswer(move)
    setError(null)
    try {
      const judged = await answerMistake(card.id, move?.lan ?? null)
      setVerdict(judged)
      setJudgedAt(Date.now() / 1000)
      onSummary(judged.summary)
    } catch (caught) {
      setError(messageOf(caught))
      // Takes the move back, so I can try again.
      setAnswer(null)
    } finally {
      setBusy(false)
    }
  }

  async function rate(rating: MistakeRating) {
    setBusy(true)
    setError(null)
    try {
      const rated = await rateMistake(card.id, rating)
      onSummary(rated.summary)
      onDone()
    } catch (caught) {
      setError(messageOf(caught))
      setBusy(false)
    }
  }

  async function remove() {
    if (!window.confirm('Remove this card from the bank for good?')) return
    setBusy(true)
    setError(null)
    try {
      onSummary(await removeMistake(card.id))
      onDone()
    } catch (caught) {
      setError(messageOf(caught))
      setBusy(false)
    }
  }

  function next() {
    setBusy(true)
    onDone()
  }

  // The board shows the card's position, then my answer while Stockfish
  // judges it, then whichever position of Stockfish's line I pick.
  const viewed = line?.[viewId]
  let fen = card.fen
  let lastMove = uciSquares(card.opponent_move)
  if (viewed?.move) {
    fen = viewed.fen
    lastMove = [viewed.move.from, viewed.move.to]
  } else if (answer && !verdict) {
    fen = answer.after
    lastMove = [answer.from, answer.to]
  }
  const side = card.color === 'white' ? 'White' : 'Black'
  const canMove = !busy && !verdict

  // The arrows show on the card's own position, not along Stockfish's line.
  const arrows = verdict && viewId === 0 ? verdictArrows(verdict) : []

  let hint = ' '
  if (canMove) hint = 'Play the move you’d choose now.'
  else if (arrows.length > 0) {
    hint = 'Green is Stockfish’s move. Red is your move in the game.'
    if (arrows.length > 2) hint += ' Blue is your move now.'
  }

  return (
    <div className="analysis-page">
      <div className="study-position">
        <div className="analysis-board">
          <Board
            fen={fen}
            orientation={card.color}
            lastMove={lastMove}
            arrows={arrows}
            player={card.color}
            onMove={canMove ? (move: Move) => void submit(move) : undefined}
          />
        </div>
        <small className="board-hint muted">
          {viewId === 0 ? hint : (
            <button className="link-button" onClick={() => setViewId(0)}>
              Back to the card’s position
            </button>
          )}
        </small>
      </div>
      <div className="study-panel">
        <section className="study-card">
          {verdict && line ? (
            <>
              <div className="study-row">
                <h3>
                  {verdict.right ? 'Right' : verdict.answer ? 'Not this time' : 'The answer'}
                </h3>
                <span className="muted">{card.new ? 'New card' : 'Seen before'}</span>
              </div>
              {verdict.answer && (
                <GradedLine title="Your move now" fen={card.fen} graded={verdict.answer} />
              )}
              <GradedLine title="In the game" fen={card.fen} graded={verdict.played} />
              <p>Stockfish’s line, to step through:</p>
              <MoveList tree={line} currentId={viewId} onSelect={setViewId} />
              {verdict.right ? (
                <>
                  <p>
                    <strong>How hard was it to find?</strong> Your answer sets
                    when this card comes back.
                  </p>
                  <div className="study-actions">
                    {verdict.choices.map((choice) => (
                      <button
                        key={choice.rating}
                        disabled={busy}
                        onClick={() => void rate(choice.rating)}
                      >
                        {RATING_NAMES[choice.rating]} · {gapText(choice.due, judgedAt)}
                      </button>
                    ))}
                  </div>
                </>
              ) : (
                <>
                  {verdict.due !== null && (
                    <p>This card comes back {comesBackText(verdict.due, judgedAt)}.</p>
                  )}
                  <button disabled={busy} onClick={next}>Next card ›</button>
                </>
              )}
              <div className="study-actions card-links">
                <a href={reviewHash(card.game, card.ply)}>Open this move in the game</a>
                <button
                  className="link-button"
                  disabled={busy}
                  onClick={() => void remove()}
                >
                  Remove this card
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="study-row">
                <h3>{side} to move</h3>
                <span className="muted">{card.new ? 'New card' : 'Seen before'}</span>
              </div>
              <p>
                You went wrong here against {opponentLabel(card.game)} on{' '}
                {formatDate(card.game.ended_at)}. Find a better move for {side}.
              </p>
              {busy ? (
                <p className="muted">Checking…</p>
              ) : (
                <button className="quiet" onClick={() => void submit(null)}>
                  Show the answer
                </button>
              )}
            </>
          )}
          {error && <p className="error">{error}</p>}
        </section>
      </div>
    </div>
  )
}

type GradedLineProps = {
  title: string
  // The position the move was played in.
  fen: string
  graded: GradedMove
}

function GradedLine({ title, fen, graded }: GradedLineProps) {
  return (
    <p>
      {title}: <strong>{moveLabel(fen, graded.move.san, true)}</strong> ·{' '}
      <span className={`label-${graded.label}`}>
        {labelText(graded.label, graded.win_percent_drop)}
      </span>
    </p>
  )
}
