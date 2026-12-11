import { useEffect, useMemo, useState } from 'react'
import { EvalBar } from '../analysis/EvalBar.tsx'
import { MoveList } from '../analysis/MoveList.tsx'
import { type MoveTree, treeFromMainLine } from '../analysis/tree.ts'
import {
  fetchGameReview,
  fetchReviewGames,
  type GameKind,
  type GameReview,
  type GameSource,
  type ListedGame,
  type PhaseAccuracy,
  type PlayedLike,
  type Review,
  requestReview,
} from '../api.ts'
import { type Arrow, Board } from '../board/Board.tsx'
import { isSquare, moveLabel } from '../board/rules.ts'
import { formatDate, messageOf } from '../format.ts'
import { hashParam, useLocationHash } from '../location.ts'
import {
  analysisHash,
  isPending,
  KIND_LABELS,
  LABEL_MARKS,
  LABEL_NAMES,
  LABEL_ORDER,
  labelBadge,
  labelCounts,
  labelsByPly,
  moveComment,
  opponentLabel,
  PHASE_NAMES,
  positionEvaluation,
  ratingText,
  resultLabel,
  reviewHash,
} from '../review/review.ts'
import { WinGraph } from '../review/WinGraph.tsx'

// The server sends this many games at a time.
const PAGE_SIZE = 50

// How often to ask for a review's progress while Stockfish works.
const POLL_MILLISECONDS = 500

// #/review lists games. #/review?source=chesscom&game=<id> reviews one.
export function ReviewPage() {
  const hash = useLocationHash()
  const source = hashParam(hash, 'source')
  const gameId = hashParam(hash, 'game')
  if ((source === 'chesscom' || source === 'bot') && gameId) {
    // The key starts a fresh view, with fresh state, for each game.
    return <GameReviewView key={`${source}/${gameId}`} source={source} gameId={gameId} />
  }
  return <GameList />
}

function GameList() {
  const [kind, setKind] = useState<GameKind>('rapid')
  const [games, setGames] = useState<ListedGame[]>([])
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    fetchReviewGames(kind, 0)
      .then((page) => {
        if (ignore) return
        setGames(page)
        setHasMore(page.length === PAGE_SIZE)
        setError(null)
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
      .finally(() => {
        if (!ignore) setLoading(false)
      })
    return () => {
      ignore = true
    }
  }, [kind])

  function changeKind(next: GameKind) {
    setKind(next)
    setGames([])
    setLoading(true)
  }

  async function loadMore() {
    setLoading(true)
    try {
      const page = await fetchReviewGames(kind, games.length)
      setGames([...games, ...page])
      setHasMore(page.length === PAGE_SIZE)
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setLoading(false)
    }
  }

  return (
    <section>
      <h2>Review a game</h2>
      <label>
        Games{' '}
        <select
          value={kind}
          onChange={(event) => changeKind(event.target.value as GameKind)}
        >
          {Object.entries(KIND_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {error && <p className="error">{error}</p>}
      {!loading && !error && games.length === 0 && (
        <p className="muted">No finished games here yet.</p>
      )}
      {games.length > 0 && (
        <table className="ratings game-table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Opponent</th>
              <th>You played</th>
              <th>Result</th>
              <th>Accuracy</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {games.map((game) => (
              <tr key={`${game.source}/${game.game_id}`}>
                <td>{formatDate(game.ended_at)}</td>
                <td>{opponentLabel(game)}</td>
                <td>{game.color === 'white' ? 'White' : 'Black'}</td>
                <td>{resultLabel(game)}</td>
                <td>{accuracyCell(game)}</td>
                <td>
                  <a href={reviewHash(game)}>
                    {game.review_status === 'done' ? 'Open' : 'Review'}
                  </a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {loading && <p className="muted">Loading…</p>}
      {hasMore && !loading && (
        <button type="button" onClick={() => void loadMore()}>
          Show more
        </button>
      )}
    </section>
  )
}

function accuracyCell(game: ListedGame): string {
  if (game.review_status === 'pending') return 'Reviewing…'
  if (game.review_status === 'failed') return 'Failed'
  return game.my_accuracy === null ? '' : `${game.my_accuracy.toFixed(1)}%`
}

type GameReviewViewProps = { source: GameSource; gameId: string }

function GameReviewView({ source, gameId }: GameReviewViewProps) {
  const [game, setGame] = useState<GameReview | null>(null)
  // A finished game's moves never change, so the tree is built once, not on
  // every poll.
  const [tree, setTree] = useState<MoveTree | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [currentPly, setCurrentPly] = useState(0)
  // Bumped after a retry, so the effect below starts polling again.
  const [attempt, setAttempt] = useState(0)

  // Loads the game and queues its review the first time. Then it polls until
  // Stockfish is done.
  useEffect(() => {
    let ignore = false
    let timer: number | undefined
    async function load(queueIfMissing: boolean) {
      try {
        let next = await fetchGameReview(source, gameId)
        if (next.review === null && queueIfMissing) {
          next = await requestReview(source, gameId)
        }
        if (ignore) return
        setGame(next)
        setTree((built) => built ?? treeFromMainLine(next.start_fen, next.moves))
        setError(null)
        if (isPending(next)) {
          timer = window.setTimeout(() => void load(false), POLL_MILLISECONDS)
        }
      } catch (caught) {
        if (!ignore) setError(messageOf(caught))
      }
    }
    void load(true)
    return () => {
      ignore = true
      window.clearTimeout(timer)
    }
  }, [source, gameId, attempt])

  const review = game?.review ?? null
  const labels = useMemo(() => labelsByPly(review?.moves ?? []), [review])
  const lastPly = tree ? tree.length - 1 : 0

  // Arrow keys step through the game.
  useEffect(() => {
    function step(event: KeyboardEvent) {
      let next: number | null = null
      if (event.key === 'ArrowLeft') next = currentPly - 1
      else if (event.key === 'ArrowRight') next = currentPly + 1
      else if (event.key === 'Home') next = 0
      else if (event.key === 'End') next = lastPly
      if (next === null || next < 0 || next > lastPly) return
      event.preventDefault()
      setCurrentPly(next)
    }
    window.addEventListener('keydown', step)
    return () => window.removeEventListener('keydown', step)
  }, [currentPly, lastPly])

  // Asks again after a failure, or starts a finished review over.
  async function queueReview(again: boolean) {
    setError(null)
    try {
      await requestReview(source, gameId, again)
      setAttempt((count) => count + 1)
    } catch (caught) {
      setError(messageOf(caught))
    }
  }

  if (game === null || tree === null) {
    return error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>
  }

  // A node's id is its ply in a game without variations.
  const node = tree[currentPly]
  const position = review?.positions.find((scored) => scored.ply === currentPly)
  const evaluation = positionEvaluation(node.fen, position)
  const label = labels.get(currentPly)
  // The label's badge sits on the square the move went to, as on Chess.com.
  const marks =
    label && node.move ? [{ square: node.move.to, svg: labelBadge(label) }] : []
  const nextKeyMoment = review?.key_moments.find((ply) => ply > currentPly)
  const comment = review ? moveComment(currentPly, review.moves, review.positions) : null

  return (
    <section className="analysis-page">
      <div>
        <div className="analysis-board">
          <EvalBar
            whiteChance={evaluation.whiteChance}
            label={evaluation.label}
            barLabel={evaluation.barLabel}
            orientation={game.color}
          />
          <Board
            fen={node.fen}
            orientation={game.color}
            lastMove={node.move ? [node.move.from, node.move.to] : undefined}
            arrows={bestMoveArrow(position?.best_line[0]?.uci)}
            marks={marks}
          />
        </div>
        {review && (
          <WinGraph
            positions={review.positions}
            positionCount={review.position_count}
            currentPly={currentPly}
            labels={labels}
            onSelect={setCurrentPly}
          />
        )}
      </div>
      <div className="analysis-panel">
        <h2 className="review-title">vs. {opponentLabel(game)}</h2>
        <p className="muted">
          {resultLabel(game)} · {formatDate(game.ended_at)} · You played{' '}
          {game.color}
        </p>
        {review && (
          <ReviewProgress review={review} onRetry={() => void queueReview(false)} />
        )}
        {review && <Accuracy game={game} review={review} />}
        {review?.played_like && <PlayedLikeNote playedLike={review.played_like} />}
        {review && <PhaseTable phases={review.phases} />}
        {review?.status === 'done' && !review.has_runner_ups && (
          <p className="muted">
            This review is from before great and brilliant moves were found.{' '}
            <button
              type="button"
              className="link-button"
              onClick={() => void queueReview(true)}
            >
              Review again
            </button>
          </p>
        )}
        {review?.status === 'done' && <LabelSummary game={game} review={review} />}
        <p className="board-status">
          {node.move ? moveLabel(node.move.before, node.move.san, true) : 'Start'}
          {label && (
            <span className={`label-${label}`}>{LABEL_MARKS[label]}</span>
          )}
          {comment && <span className="move-comment"> {comment}</span>}
        </p>
        <div className="board-buttons">
          <button
            type="button"
            aria-label="First move"
            disabled={currentPly === 0}
            onClick={() => setCurrentPly(0)}
          >
            ⏮
          </button>
          <button
            type="button"
            aria-label="Previous move"
            disabled={currentPly === 0}
            onClick={() => setCurrentPly(currentPly - 1)}
          >
            ◀
          </button>
          <button
            type="button"
            aria-label="Next move"
            disabled={currentPly === lastPly}
            onClick={() => setCurrentPly(currentPly + 1)}
          >
            ▶
          </button>
          <button
            type="button"
            aria-label="Last move"
            disabled={currentPly === lastPly}
            onClick={() => setCurrentPly(lastPly)}
          >
            ⏭
          </button>
          {nextKeyMoment !== undefined && (
            <button type="button" onClick={() => setCurrentPly(nextKeyMoment)}>
              Next key moment
            </button>
          )}
        </div>
        {review?.status === 'done' && (
          <KeyMoments review={review} tree={tree} onSelect={setCurrentPly} />
        )}
        <div className="board-buttons">
          <a className="button-link" href={analysisHash(game, currentPly)}>
            Explore on the analysis board
          </a>
          <a href="#/review">All games</a>
        </div>
        {error && <p className="error">{error}</p>}
        <MoveList
          tree={tree}
          currentId={currentPly}
          onSelect={setCurrentPly}
          labels={labels}
        />
      </div>
    </section>
  )
}

// Stockfish's choice in the shown position.
function bestMoveArrow(uci: string | undefined): Arrow[] {
  const from = uci?.slice(0, 2) ?? ''
  const to = uci?.slice(2, 4) ?? ''
  return isSquare(from) && isSquare(to) ? [{ from, to, color: 'blue' }] : []
}

function ReviewProgress({ review, onRetry }: { review: Review; onRetry: () => void }) {
  if (review.status === 'failed') {
    return (
      <div className="board-buttons">
        <span className="error">{review.error}</span>
        <button type="button" onClick={onRetry}>
          Try again
        </button>
      </div>
    )
  }
  if (review.status === 'waiting') {
    const games = review.reviews_ahead === 1 ? 'game' : 'games'
    return (
      <p className="muted">
        Waiting for Stockfish to finish {review.reviews_ahead} other {games}.
      </p>
    )
  }
  if (review.status === 'reviewing') {
    return (
      <p className="review-progress">
        <progress value={review.positions.length} max={review.position_count} />{' '}
        Stockfish is reviewing: {review.positions.length} of {review.position_count}{' '}
        positions.
      </p>
    )
  }
  return null
}

function Accuracy({ game, review }: { game: GameReview; review: Review }) {
  if (review.my_accuracy === null || review.opponent_accuracy === null) return null
  return (
    <p>
      Accuracy: <strong>you {review.my_accuracy.toFixed(1)}%</strong>, opponent{' '}
      {review.opponent_accuracy.toFixed(1)}%
      <span className="muted">
        {' '}
        (Lichess's formula
        {game.chesscom_accuracy !== null &&
          `. Chess.com gave you ${game.chesscom_accuracy.toFixed(1)}%`}
        )
      </span>
    </p>
  )
}

function PlayedLikeNote({ playedLike }: { playedLike: PlayedLike }) {
  const { me, opponent, games, games_needed } = playedLike
  if (me === null || opponent === null) {
    const more = games_needed - games
    const gameWord = more === 1 ? 'game' : 'games'
    return (
      <p className="muted">
        {more > 0
          ? `Review ${more} more rated rapid Chess.com ${gameWord} to see what ` +
            'rating this play looks like.'
          : "Your reviewed games don't show accuracy rising with rating yet, so " +
            "there's no rating estimate."}
      </p>
    )
  }
  return (
    <p>
      Played like: <strong>you {ratingText(me)}</strong>, opponent{' '}
      {ratingText(opponent)}
      <span className="muted">
        {' '}
        (our own estimate on Chess.com's rapid scale, from the accuracy in your{' '}
        {games} reviewed rated rapid games)
      </span>
    </p>
  )
}

// Accuracy in each phase the game reached.
function PhaseTable({ phases }: { phases: PhaseAccuracy[] }) {
  if (phases.length === 0) return null
  const percent = (accuracy: number | null) =>
    accuracy === null ? '–' : `${accuracy.toFixed(1)}%`
  return (
    <table className="phase-accuracy">
      <thead>
        <tr>
          <th />
          <th>You</th>
          <th>Opponent</th>
        </tr>
      </thead>
      <tbody>
        {phases.map((row) => (
          <tr key={row.phase}>
            <th scope="row">{PHASE_NAMES[row.phase]}</th>
            <td>{percent(row.my_accuracy)}</td>
            <td>{percent(row.opponent_accuracy)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

// How many moves of each label both sides made.
function LabelSummary({ game, review }: { game: GameReview; review: Review }) {
  const counts = labelCounts(review.moves, game.start_fen)
  const opponentColor = game.color === 'white' ? 'black' : 'white'
  return (
    <table className="label-summary">
      <thead>
        <tr>
          <th />
          <th>You</th>
          <th>Opponent</th>
        </tr>
      </thead>
      <tbody>
        {LABEL_ORDER.map((label) => (
          <tr key={label}>
            <th scope="row" className={`label-${label}`}>
              {LABEL_NAMES[label]} {LABEL_MARKS[label]}
            </th>
            <td>{counts[game.color][label]}</td>
            <td>{counts[opponentColor][label]}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

type KeyMomentsProps = {
  review: Review
  tree: MoveTree
  onSelect: (ply: number) => void
}

function KeyMoments({ review, tree, onSelect }: KeyMomentsProps) {
  if (review.key_moments.length === 0) {
    return <p className="muted">No big mistakes from you in this game.</p>
  }
  return (
    <div className="key-moments">
      <h3>Key moments</h3>
      <ol>
        {review.key_moments.map((ply) => {
          const move = tree[ply].move
          const reviewed = review.moves.find((candidate) => candidate.ply === ply)
          if (!move || !reviewed) return null
          return (
            <li key={ply}>
              <button type="button" className="link-button" onClick={() => onSelect(ply)}>
                {moveLabel(move.before, move.san, true)}
                {LABEL_MARKS[reviewed.label]}
              </button>{' '}
              <span className="muted">
                {LABEL_NAMES[reviewed.label]}, −{reviewed.win_percent_drop.toFixed(1)}%
              </span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
