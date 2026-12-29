import type { Move } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import { AnalysisPanel } from '../analysis/AnalysisPanel.tsx'
import { useBoardAnalysis } from '../analysis/useBoardAnalysis.ts'
import type { Preview } from '../analysis/line.ts'
import { MoveControls, StudyBoard } from '../analysis/StudyBoard.tsx'
import { MoveList } from '../analysis/MoveList.tsx'
import {
  addLine,
  deleteMove,
  type MoveTree,
  treeFromMainLine,
} from '../analysis/tree.ts'
import {
  fetchGameReview,
  fetchMistakeSummary,
  fetchReviewGames,
  fetchThinkFirst,
  type GameKind,
  type GameReview,
  type GameSource,
  type ListedGame,
  type MistakeSummary,
  type PhaseAccuracy,
  type PlayedLike,
  type Review,
  requestReview,
  type ThinkFirst,
} from '../api.ts'
import { MoveCoach } from '../review/MoveCoach.tsx'
import { ThinkFirstNote, ThinkFirstView } from '../review/ThinkFirst.tsx'
import { isGameOver, moveLabel, positionStatus } from '../board/rules.ts'
import { formatDate, messageOf } from '../format.ts'
import { hashParam, hashPath, useLocationHash } from '../location.ts'
import { MISTAKES_PATH, waitingText } from '../mistakes/mistakes.ts'
import { WEAKNESSES_PATH } from '../weaknesses/weaknesses.ts'
import {
  isPending,
  KIND_LABELS,
  LABEL_MARKS,
  LABEL_NAMES,
  LABEL_ORDER,
  labelCounts,
  labelsByPly,
  needsReview,
  opponentLabel,
  PHASE_NAMES,
  positionEvaluation,
  ratingText,
  resultLabel,
  reviewHash,
  toRevisit,
} from '../review/review.ts'
import { playHash } from '../play/game.ts'
import { AnalysisPage } from './AnalysisPage.tsx'
import { MistakesPage } from './MistakesPage.tsx'
import { WeaknessPage } from './WeaknessPage.tsx'
import { WinGraph } from '../review/WinGraph.tsx'

// The server sends this many games at a time.
const PAGE_SIZE = 50

// How often to ask for a review's progress while Stockfish works.
const POLL_MILLISECONDS = 500

// #/review lists games. #/review?source=chesscom&game=<id> reviews one.
// #/review/mistakes is the mistake bank, and #/review/weaknesses the
// weakness report.
export function ReviewPage() {
  const hash = useLocationHash()
  const legacy = hashPath(hash) === '#/analysis'
  const source = hashParam(hash, 'source') ?? (legacy ? 'bot' : null)
  const gameId = hashParam(hash, 'game')
  if ((source === 'chesscom' || source === 'bot') && gameId) {
    // The key starts a fresh view, with fresh state, for each game.
    return (
      <GameReviewView
        key={hash}
        source={source}
        gameId={gameId}
        initialPly={hashParam(hash, 'reviewPly') ?? hashParam(hash, 'ply')}
        initialAnalysis={legacy ? Number(hashParam(hash, 'ply')) : null}
      />
    )
  }
  if (legacy || hashPath(hash) === '#/review/board') return <AnalysisPage />
  if (hashPath(hash) === MISTAKES_PATH) return <MistakesPage />
  if (hashPath(hash) === WEAKNESSES_PATH) return <WeaknessPage />
  return <GameList />
}

export function GameList({ recent = false }: { recent?: boolean }) {
  const [kind, setKind] = useState<GameKind>('all')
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
    <section className="game-list">
      <div className="study-heading">
        <div>
          <h2>{recent ? 'Recent games' : 'Review & analysis'}</h2>
          <span className="muted">
            Choose a game to see where your chances changed and try better moves.
          </span>
        </div>
        {recent ? (
          <a href="#/review">All games →</a>
        ) : (
          <div className="study-actions">
            <MistakeBankLink />
            <a className="button-link" href={WEAKNESSES_PATH}>Weakness report</a>
            <a className="button-link" href="#/review/board">New analysis board</a>
            <select
              aria-label="Filter games"
              value={kind}
              onChange={(event) => changeKind(event.target.value as GameKind)}
            >
              {Object.entries(KIND_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </div>
        )}
      </div>
      {error && <p className="error">{error}</p>}
      {!loading && !error && games.length === 0 && (
        <div className="study-card">
          <h3>No finished games here yet</h3>
          <p>
            <a href="#/settings">Import your Chess.com games</a> or{' '}
            <a href="#/play">play against a bot</a> to start a review.
          </p>
        </div>
      )}
      {games.length > 0 && (
        <div className="games-list">
          {(recent ? games.slice(0, 4) : games).map((game) => (
            <a
              key={`${game.source}/${game.game_id}`}
              href={reviewHash(game)}
              className="game-row"
            >
              <span className="side-piece" aria-hidden="true">
                {game.color === 'white' ? '♙' : '♟'}
              </span>
              <span>
                <strong>vs. {opponentLabel(game)}</strong>
                <small>
                  {formatDate(game.ended_at)} ·{' '}
                  {game.source === 'bot' ? 'Bot' : game.kind} ·{' '}
                  You played {game.color}
                </small>
              </span>
              <span className={`result-${game.result}`}>{resultLabel(game)}</span>
              <span>{accuracyCell(game)}</span>
              <strong className="game-open">
                {game.review_status === 'done' ? 'Open review' : 'Review'} ›
              </strong>
            </a>
          ))}
        </div>
      )}
      {loading && <p className="muted">Loading…</p>}
      {!recent && hasMore && !loading && (
        <button type="button" onClick={() => void loadMore()}>
          Show more
        </button>
      )}
    </section>
  )
}

// The way into the mistake bank, with how many cards wait today.
function MistakeBankLink() {
  const [summary, setSummary] = useState<MistakeSummary | null>(null)

  useEffect(() => {
    let ignore = false
    fetchMistakeSummary().then(
      (loaded) => {
        if (!ignore) setSummary(loaded)
      },
      // The link still works without the counts.
      () => undefined,
    )
    return () => {
      ignore = true
    }
  }, [])

  const waiting = summary ? waitingText(summary) : ''
  return (
    <a className="button-link" href={MISTAKES_PATH}>
      Mistake bank{waiting && ` · ${waiting}`}
    </a>
  )
}

function accuracyCell(game: ListedGame): string {
  if (game.review_status === 'pending') return 'Reviewing…'
  if (game.review_status === 'failed') return 'Failed'
  if (game.review_status === 'done' && !game.revealed) return 'Think first'
  return game.my_accuracy === null ? '' : `${game.my_accuracy.toFixed(1)}% accuracy`
}

type GameReviewViewProps = {
  source: GameSource
  gameId: string
  initialPly: string | null
  initialAnalysis: number | null
}

// Think first until I ask for Stockfish's verdict, then the review. The
// think-first view never asks for the review, so it can't show a grade.
function GameReviewView(props: GameReviewViewProps) {
  const { source, gameId } = props
  const [thinkFirst, setThinkFirst] = useState<ThinkFirst | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    fetchThinkFirst(source, gameId).then(
      (state) => {
        if (!ignore) setThinkFirst(state)
      },
      (caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      },
    )
    return () => {
      ignore = true
    }
  }, [source, gameId])

  if (thinkFirst === null) {
    if (error) return <p className="error">{error}</p>
    return <p className="muted">Loading…</p>
  }
  if (!thinkFirst.revealed) {
    return <ThinkFirstView initial={thinkFirst} onReveal={setThinkFirst} />
  }
  return <StockfishReview {...props} />
}

function StockfishReview({
  source, gameId, initialPly, initialAnalysis,
}: GameReviewViewProps) {
  const [game, setGame] = useState<GameReview | null>(null)
  // A finished game's moves never change, so the tree is built once, not on
  // every poll.
  const [tree, setTree] = useState<MoveTree | null>(null)
  const [error, setError] = useState<string | null>(null)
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
    if (error) return <p className="error">{error}</p>
    return <p className="muted">Loading…</p>
  }

  return (
    <GameStudy
      game={game}
      tree={tree}
      initialPly={initialPly}
      initialAnalysis={initialAnalysis}
      error={error}
      queueReview={queueReview}
    />
  )
}

type GameStudyProps = {
  game: GameReview
  tree: MoveTree
  initialPly: string | null
  initialAnalysis: number | null
  error: string | null
  queueReview: (again: boolean) => Promise<void>
}

function GameStudy({
  game, tree, initialPly, initialAnalysis, error, queueReview,
}: GameStudyProps) {
  const review = game.review
  const labels = useMemo(() => labelsByPly(review?.moves ?? []), [review])
  const notedPlies = new Set(game.notes.map((note) => note.ply))
  const focus = review?.status === 'done'
    ? toRevisit(review.moves, game.start_fen, game.color, notedPlies)
    : []
  const [selected, setSelected] = useState<number | null>(
    initialPly !== null && tree[Number(initialPly)]
      ? Number(initialPly)
      : initialAnalysis === null ? null : 0,
  )
  const currentPly = selected ?? focus[0]?.ply ?? 0
  const ledger = useRef<HTMLElement>(null)
  const [tab, setTab] = useState<'moves' | 'focus' | 'stats'>('moves')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [orientation, setOrientation] = useState(game.color)

  // Keep the recorded game immutable. Its plies still index the review scores.
  const [variations, setVariations] = useState(tree)
  const [analysisId, setAnalysisId] = useState<number | null>(
    initialAnalysis !== null && tree[initialAnalysis] ? initialAnalysis : null,
  )
  const exploring = analysisId !== null
  const shownTree = exploring ? variations : tree
  const shownId = analysisId ?? currentPly
  const shown = shownTree[shownId]
  const analysis = useBoardAnalysis(shownTree, shownId, exploring, preview, navigate)

  function select(ply: number) {
    setPreview(null)
    setAnalysisId(null)
    setSelected(ply)
  }

  function navigate(id: number) {
    if (exploring) {
      setPreview(null)
      setAnalysisId(id)
    } else {
      select(id)
    }
  }

  function explore(from: number, moves: Move[] = []) {
    // Pin the return point even if Stockfish finishes reviewing during analysis.
    setSelected(currentPly)
    const added = addLine(variations, from, moves)
    setVariations(added.tree)
    setAnalysisId(added.nodeId)
    setTab('moves')
    setPreview(null)
  }

  // Both review continuations start before the graded move. Live lines
  // start at the analysis cursor, which may already be in a variation.
  function continueHere(move?: Move) {
    const from = preview && !exploring ? currentPly - 1 : shownId
    const moves = preview?.moves.slice(0, preview.step) ?? []
    if (move) moves.push(move)
    explore(from, moves)
  }

  const node = tree[currentPly]
  const returnMove = node.move && moveLabel(node.move.before, node.move.san, true)
  const note = game.notes.find((noted) => noted.ply === currentPly)
  const position = review?.positions.find((scored) => scored.ply === currentPly)
  const previous = focus.findLast(({ ply }) => ply < currentPly)
  const next = focus.find(({ ply }) => ply > currentPly)
  const index = focus.findIndex(({ ply }) => ply === currentPly)

  return (
    <section className="study">
      <div className="study-heading">
        <div>
          <a className="breadcrumb" href="#/review">‹ All games</a>
          <h2>vs. {opponentLabel(game)}</h2>
          <span className="muted">
            {resultLabel(game)} · You played {game.color} ·{' '}
            {formatDate(game.ended_at)}
          </span>
        </div>
        {review?.my_accuracy != null && (
          <button
            className="quiet"
            onClick={() => {
              setTab('stats')
              requestAnimationFrame(() => {
                ledger.current?.scrollIntoView({ block: 'start' })
              })
            }}
          >
            {review.my_accuracy.toFixed(1)}% accuracy · Game stats ↓
          </button>
        )}
      </div>
      {review && (
        <ReviewProgress review={review} onRetry={() => void queueReview(false)} />
      )}
      {error && <p className="error">{error}</p>}
      <div className="analysis-page">
        <div className="study-position">
          <StudyBoard
            node={shown}
            reviewing={!exploring}
            orientation={orientation}
            evaluation={exploring
              ? analysis.evaluation
              : positionEvaluation(node.fen, position)}
            preview={preview}
            label={exploring ? undefined : labels.get(currentPly)}
            suggestion={exploring ? analysis.suggestion : position?.best_line[0]}
            onMove={continueHere}
          />
          {!preview && (
            <>
              <MoveControls {...analysis.controls} />
              <small className="board-hint muted">
                {exploring
                  ? 'Your variations stay here until you leave this game.'
                  : 'Move a piece to explore this position with Stockfish.'}
              </small>
            </>
          )}
        </div>
        <div className="study-panel">
          {exploring && (
            <>
              <div className="study-row exploration">
                <div>
                  <strong>Live analysis</strong>
                  <small className="muted">
                    {preview ? 'Previewing a line' : positionStatus(shown.fen)}
                  </small>
                </div>
                <button className="return-to-game" onClick={() => select(currentPly)}>
                  ‹ Back to review{returnMove && ` · ${returnMove}`}
                </button>
              </div>
              <AnalysisPanel
                fen={shown.fen}
                analysis={analysis}
                preview={preview}
                onPreview={setPreview}
                onPlay={(moves) => explore(shownId, moves)}
              />
              {!preview && (
                <div className="study-actions">
                  <button
                    className="quiet"
                    onClick={() =>
                      setOrientation(orientation === 'white' ? 'black' : 'white')
                    }
                  >
                    Flip board
                  </button>
                  {!isGameOver(shown.fen) && (
                    <a href={playHash(shown.fen, orientation)}>Play from here</a>
                  )}
                  {shownId >= tree.length && shown.parentId !== null && (
                    <button
                      className="link-button"
                      onClick={() => {
                        setVariations(deleteMove(variations, shownId))
                        setAnalysisId(shown.parentId)
                      }}
                    >
                      Delete from here
                    </button>
                  )}
                </div>
              )}
            </>
          )}
          {!exploring && !preview && (previous || next) && (
            <div className="study-row moment-nav">
              <span>
                Your review · {index >= 0 ? `${index + 1} of ${focus.length}` :
                  `${focus.length} to revisit`}
              </span>
              <div>
                <button
                  className="quiet"
                  aria-label="Previous moment"
                  disabled={!previous}
                  onClick={() => previous && select(previous.ply)}
                >
                  ‹
                </button>
                <button
                  className="quiet"
                  onClick={() => select((next ?? focus[0]).ply)}
                >
                  {next ? 'Next moment ›' : 'First moment ↺'}
                </button>
              </div>
            </div>
          )}
          {!exploring && note && node.move && (
            <ThinkFirstNote note={note} fen={node.move.before} />
          )}
          {!exploring && review && (
            <MoveCoach
              review={review}
              ply={currentPly}
              color={game.color}
              move={node.move}
              fen={node.fen}
              preview={preview}
              onPreview={setPreview}
            />
          )}
          {!exploring && (
            <div className="study-actions analysis-links">
              {!preview && node.move && (
                <button onClick={() => explore(currentPly - 1)}>
                  Try another move
                </button>
              )}
              <button className="quiet" onClick={() => continueHere()}>
                Analyze from here
              </button>
            </div>
          )}
          <section className="study-card ledger" ref={ledger}>
            <div className="study-tabs">
              <button aria-pressed={tab === 'moves'} onClick={() => setTab('moves')}>
                {exploring ? 'Moves & lines' : 'Game moves'}
              </button>
              <button aria-pressed={tab === 'focus'} onClick={() => setTab('focus')}>
                To revisit ({focus.length})
              </button>
              <button aria-pressed={tab === 'stats'} onClick={() => setTab('stats')}>
                Stats
              </button>
            </div>
            {tab === 'moves' && (
              <MoveList
                tree={shownTree}
                currentId={shownId}
                onSelect={navigate}
                labels={labels}
              />
            )}
            {tab === 'focus' && (
              <div className="moments">
                {review?.status !== 'done' ? (
                  <p>These moves appear when the review finishes.</p>
                ) : focus.length === 0 ? (
                  <p>No inaccuracies, mistakes, misses or blunders on your side.</p>
                ) : focus.map(({ ply, label, win_percent_drop }) => {
                  const move = tree[ply].move
                  if (!move) return null
                  return (
                    <button
                      key={ply}
                      aria-current={ply === currentPly ? 'step' : undefined}
                      onClick={() => select(ply)}
                    >
                      <b>{moveLabel(move.before, move.san, true)}</b>
                      <span className={`label-${label}`}>{LABEL_NAMES[label]}</span>
                      <span>
                        {notedPlies.has(ply) && (
                          <span title="You wrote a note here first">✎ </span>
                        )}
                        {review.key_moments.includes(ply) && (
                          <span title="One of your costliest moves">★ </span>
                        )}
                        {!needsReview(label) ? null : win_percent_drop > 0
                          ? `−${win_percent_drop.toFixed(1)} pts`
                          : 'Mate'}
                      </span>
                    </button>
                  )
                })}
              </div>
            )}
            {tab === 'stats' && review && (
              <div className="stats">
                {review.status === 'done' ? (
                  <>
                    <Accuracy game={game} review={review} />
                    <PhaseTable phases={review.phases} />
                    <LabelSummary game={game} review={review} />
                    {review.played_like && (
                      <PlayedLikeNote playedLike={review.played_like} />
                    )}
                    {!review.has_runner_ups && (
                      <button
                        className="quiet"
                        onClick={() => {
                          setPreview(null)
                          void queueReview(true)
                        }}
                      >
                        Review again to find great and brilliant moves
                      </button>
                    )}
                  </>
                ) : <p>Stats appear when the review finishes.</p>}
              </div>
            )}
          </section>
        </div>
        {review && (
          <div className="graph">
            <div className="study-row">
              <strong>White’s win chance in the game</strong>
              <small className="muted">Select a point to jump to that move</small>
            </div>
            <WinGraph
              positions={review.positions}
              positionCount={review.position_count}
              currentPly={currentPly}
              labels={labels}
              onSelect={select}
            />
          </div>
        )}
      </div>
    </section>
  )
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
        Stockfish has reviewed {review.positions.length} of{' '}
        {review.position_count} positions.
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
