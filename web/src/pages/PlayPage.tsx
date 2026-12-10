import type { Move } from 'chess.js'
import { type FormEvent, useEffect, useMemo, useState } from 'react'
import { MoveList } from '../analysis/MoveList.tsx'
import {
  abortBotGame,
  type BotGame,
  type BotGameSettings,
  endBotGame,
  type FinishedBotGame,
  fetchCurrentBotGame,
  fetchFinishedBotGames,
  fetchMaiaLevel,
  type MaiaLevel,
  playBotMove,
  startBotGame,
} from '../api.ts'
import { Board } from '../board/Board.tsx'
import { formatDate, messageOf } from '../format.ts'
import {
  clockOf,
  formatClock,
  TIME_CONTROLS,
  timeControlLabel,
  useCountdown,
} from '../play/clock.ts'
import { haveMoved, isMyTurn, resultText, treeFromBotGame } from '../play/game.ts'
import { reviewHash } from '../review/review.ts'

// Maia-3 plays from about 600 to 2600.
const RATINGS = Array.from({ length: 21 }, (_, index) => 600 + index * 100)

export function PlayPage() {
  const [game, setGame] = useState<BotGame | null>(null)
  const [loading, setLoading] = useState(true)
  // A request to the server is out, so the buttons and board wait.
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // When the current position arrived, from performance.now().
  const [turnStartedAt, setTurnStartedAt] = useState(() => performance.now())
  // My move, shown on the board until Maia's reply comes back.
  const [pendingMove, setPendingMove] = useState<Move | null>(null)
  // An earlier position picked from the move list. Null shows the latest.
  const [viewId, setViewId] = useState<number | null>(null)

  function receive(next: BotGame | null) {
    setGame(next)
    setTurnStartedAt(performance.now())
    setViewId(null)
  }

  // A game in progress lives on the server, so returning to the page resumes it.
  useEffect(() => {
    let ignore = false
    fetchCurrentBotGame()
      .then((current) => {
        if (ignore) return
        setGame(current)
        setTurnStartedAt(performance.now())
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
  }, [])

  const tree = useMemo(() => (game ? treeFromBotGame(game) : null), [game])
  const playing = game !== null && game.result === null
  const myTurn = playing && isMyTurn(game) && pendingMove === null
  const clocks = game?.clocks ?? null
  const clockRunning = myTurn && clocks !== null && !waiting
  const myClock = useCountdown(
    clocks && game ? clockOf(clocks, game.color) : 0,
    turnStartedAt,
    clockRunning,
  )

  // Ends the game once my clock reaches zero. It runs once per flag, since
  // the ended game stops the clock. play() refuses moves meanwhile.
  const flagged = clockRunning && myClock <= 0
  const gameId = game?.id
  useEffect(() => {
    if (!flagged || gameId === undefined) return
    endBotGame(gameId, 'timeout')
      .then((ended) => {
        setGame(ended)
        setViewId(null)
      })
      .catch((caught: unknown) => setError(messageOf(caught)))
  }, [flagged, gameId])

  async function send(action: () => Promise<BotGame | null>) {
    setWaiting(true)
    setError(null)
    try {
      receive(await action())
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setWaiting(false)
    }
  }

  async function play(move: Move) {
    if (game === null) return
    let clockMs: number | null = null
    if (game.clocks !== null) {
      const elapsed = performance.now() - turnStartedAt
      clockMs = clockOf(game.clocks, game.color) - elapsed
      // Time ran out before the move. The timeout above ends the game.
      if (clockMs <= 0) return
    }
    const sentClock = clockMs === null ? null : Math.max(1, Math.round(clockMs))
    setPendingMove(move)
    setWaiting(true)
    setError(null)
    try {
      receive(await playBotMove(game.id, move.lan, sentClock))
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setPendingMove(null)
      setWaiting(false)
    }
  }

  function resign() {
    if (game === null || !window.confirm('Resign this game?')) return
    void send(() => endBotGame(game.id, 'resigned'))
  }

  function abort() {
    if (game === null) return
    void send(async () => {
      await abortBotGame(game.id)
      return null
    })
  }

  if (loading) return <p className="muted">Loading…</p>

  if (game === null || tree === null) {
    return (
      <section>
        <GameSetup
          busy={waiting}
          onStart={(settings) => void send(() => startBotGame(settings))}
        />
        {error && <p className="error">{error}</p>}
        <PastGames />
      </section>
    )
  }

  const lastId = tree.length - 1
  const shownId = viewId ?? lastId
  const node = tree[shownId]
  const shownMove = viewId === null && pendingMove ? pendingMove : node.move
  const canMove = myTurn && !waiting && viewId === null
  const maiaColor = game.color === 'white' ? 'black' : 'white'
  const ending = resultText(game)
  let status = ending ?? 'Your move.'
  if (pendingMove) status = 'Maia is thinking…'

  return (
    <section className="play-page">
      <div className="play-board">
        <Clock
          name={`Maia ${game.engine_rating ?? ''}`}
          milliseconds={clocks ? clockOf(clocks, maiaColor) : null}
          running={false}
        />
        <Board
          fen={viewId === null && pendingMove ? pendingMove.after : node.fen}
          orientation={game.color}
          lastMove={shownMove ? [shownMove.from, shownMove.to] : undefined}
          player={game.color}
          onMove={canMove ? play : undefined}
        />
        <Clock
          name="You"
          milliseconds={clocks ? myClock : null}
          running={clockRunning}
        />
      </div>
      <div className="analysis-panel">
        <p className={ending ? 'board-status play-result' : 'board-status'}>
          {status}
        </p>
        <p className="muted">
          {game.time_control ? timeControlLabel(game.time_control) : 'No clock'}
        </p>
        {playing ? (
          <div className="board-buttons">
            {!haveMoved(game) && (
              <button type="button" disabled={waiting} onClick={abort}>
                Abort
              </button>
            )}
            <button type="button" disabled={waiting} onClick={resign}>
              Resign
            </button>
          </div>
        ) : (
          <div className="board-buttons">
            <a
              className="button-link"
              href={reviewHash({ source: 'bot', game_id: String(game.id) })}
            >
              Review this game
            </a>
            <button type="button" onClick={() => receive(null)}>
              New game
            </button>
          </div>
        )}
        {error && <p className="error">{error}</p>}
        <MoveList
          tree={tree}
          currentId={shownId}
          onSelect={(id) => setViewId(id === lastId ? null : id)}
        />
        {viewId !== null && (
          <div className="board-buttons">
            <button type="button" onClick={() => setViewId(null)}>
              Back to the game
            </button>
          </div>
        )}
      </div>
    </section>
  )
}

type ClockProps = {
  name: string
  // Null for a game without a clock.
  milliseconds: number | null
  running: boolean
}

function Clock({ name, milliseconds, running }: ClockProps) {
  const low = milliseconds !== null && milliseconds < 10_000
  return (
    <div className={['clock', running ? 'running' : '', low ? 'low' : ''].join(' ')}>
      <span>{name}</span>
      {milliseconds !== null && (
        <span className="clock-time">{formatClock(milliseconds)}</span>
      )}
    </div>
  )
}

// Fetched each time the setup shows, so a game just finished is listed.
function PastGames() {
  const [games, setGames] = useState<FinishedBotGame[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    fetchFinishedBotGames()
      .then((finished) => {
        if (!ignore) setGames(finished)
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [])

  if (error) return <p className="error">{error}</p>
  if (games === null || games.length === 0) return null

  return (
    <section className="past-games">
      <h2>Past games</h2>
      <table className="ratings">
        <thead>
          <tr>
            <th>Date</th>
            <th>Opponent</th>
            <th>You played</th>
            <th>Clock</th>
            <th>Result</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {games.map((game) => (
            <tr key={game.id}>
              <td>{formatDate(game.ended_at)}</td>
              <td>Maia {game.engine_rating}</td>
              <td>{game.color === 'white' ? 'White' : 'Black'}</td>
              <td>
                {game.time_control ? timeControlLabel(game.time_control) : 'None'}
              </td>
              <td>{resultText(game)}</td>
              <td>
                <a href={reviewHash({ source: 'bot', game_id: String(game.id) })}>
                  Review
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

type GameSetupProps = {
  busy: boolean
  onStart: (settings: BotGameSettings) => void
}

function GameSetup({ busy, onStart }: GameSetupProps) {
  // Null until I pick one, so the even setting can fill it in once it loads.
  const [pickedRating, setPickedRating] = useState<number | null>(null)
  const [level, setLevel] = useState<MaiaLevel | null>(null)
  const [color, setColor] = useState<BotGameSettings['color']>('white')
  const [timeControl, setTimeControl] = useState<string | null>('600')
  const rating = pickedRating ?? level?.even_rating ?? 1500

  // Fetched each time the setup shows, so a game just finished counts.
  useEffect(() => {
    let ignore = false
    fetchMaiaLevel()
      .then((loaded) => {
        if (!ignore) setLevel(loaded)
      })
      // The form works without it, from 1500.
      .catch(() => undefined)
    return () => {
      ignore = true
    }
  }, [])

  function submit(event: FormEvent) {
    event.preventDefault()
    onStart({ rating, color, time_control: timeControl })
  }

  return (
    <form className="play-setup" onSubmit={submit}>
      <h2>Play Maia</h2>
      <label>
        Maia's rating{' '}
        <select
          value={rating}
          onChange={(event) => setPickedRating(Number(event.target.value))}
        >
          {RATINGS.map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </select>
      </label>
      {level && <MaiaLevelNote level={level} onPick={setPickedRating} />}
      <fieldset>
        <legend>Your color</legend>
        {(['white', 'black', 'random'] as const).map((value) => (
          <label key={value}>
            <input
              type="radio"
              name="color"
              checked={color === value}
              onChange={() => setColor(value)}
            />{' '}
            {value[0].toUpperCase() + value.slice(1)}
          </label>
        ))}
      </fieldset>
      <label>
        Clock{' '}
        <select
          value={timeControl ?? ''}
          onChange={(event) => setTimeControl(event.target.value || null)}
        >
          {TIME_CONTROLS.map((choice) => (
            <option key={choice.label} value={choice.value ?? ''}>
              {choice.label}
            </option>
          ))}
        </select>
      </label>
      <div>
        <button type="submit" disabled={busy}>
          {busy ? 'Starting…' : 'Start game'}
        </button>
      </div>
      <p className="muted">
        Maia's ratings are on the Lichess scale, not Chess.com's. Its first move
        after the server starts takes a second while it loads.
      </p>
    </form>
  )
}

type MaiaLevelNoteProps = {
  level: MaiaLevel
  onPick: (rating: number) => void
}

function MaiaLevelNote({ level, onPick }: MaiaLevelNoteProps) {
  const games = level.games === 1 ? 'game' : 'games'
  return (
    <div>
      <p className="muted">
        {level.games === 0
          ? 'Play a few games with a clock, and this finds the Maia rating that ' +
            'gives you even games.'
          : `Your level on Maia's scale: about ${level.rating}, give or take ` +
            `${level.uncertainty}, from ${level.games} timed ${games}.`}
      </p>
      <div className="board-buttons">
        <button type="button" onClick={() => onPick(level.even_rating)}>
          Even ({level.even_rating})
        </button>
        <button type="button" onClick={() => onPick(level.training_rating)}>
          Training ({level.training_rating})
        </button>
      </div>
    </div>
  )
}
