import { type Move, validateFen } from 'chess.js'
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
  type Opponent,
  type PlayerColor,
  playBotMove,
  startBotGame,
} from '../api.ts'
import { Board } from '../board/Board.tsx'
import { positionStatus } from '../board/rules.ts'
import { formatDate, messageOf } from '../format.ts'
import { hashParam, useLocationHash } from '../location.ts'
import {
  clockOf,
  formatClock,
  TIME_CONTROLS,
  timeControlLabel,
  useCountdown,
} from '../play/clock.ts'
import {
  haveMoved,
  isMyTurn,
  resultText,
  samePosition,
  treeFromBotGame,
} from '../play/game.ts'
import { reviewHash } from '../review/review.ts'

// Maia-3 plays from about 600 to 2600.
const RATINGS = Array.from({ length: 21 }, (_, index) => 600 + index * 100)

const OPPONENTS: { value: Opponent; label: string }[] = [
  { value: 'maia', label: 'Maia' },
  { value: 'stockfish', label: 'Stockfish' },
]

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
  // A position to start from, as in #/play?fen=...&color=white from the
  // analysis board. Without one, games start from the usual position.
  const hash = useLocationHash()
  const fenParam = hashParam(hash, 'fen')
  const fenCheck = fenParam === null ? null : validateFen(fenParam)
  const startFen = fenCheck?.ok ? fenParam : null
  const colorParam = hashParam(hash, 'color')
  const startColor =
    colorParam === 'white' || colorParam === 'black' ? colorParam : null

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
        {fenCheck && !fenCheck.ok && (
          <p className="error">
            The position in this link isn't valid, so games start from the usual
            position.
          </p>
        )}
        <GameSetup
          // A new position in the URL starts the form over.
          key={startFen ?? 'usual start'}
          busy={waiting}
          startFen={startFen}
          startColor={startColor}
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
  const opponentColor = game.color === 'white' ? 'black' : 'white'
  const ending = resultText(game)
  let status = ending ?? 'Your move.'
  if (pendingMove) status = `${game.opponent} is thinking…`
  // The link asked for a position, but another game is still going.
  const positionWaits =
    playing && startFen !== null && !samePosition(game.start_fen, startFen)

  return (
    <section className="play-page">
      <div className="play-board">
        <Clock
          name={game.opponent}
          milliseconds={clocks ? clockOf(clocks, opponentColor) : null}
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
        {positionWaits && (
          <p className="muted">
            Finish or resign this game to play from the position you picked.
          </p>
        )}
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
              <td>
                {game.opponent}
                {game.from_position && (
                  <span className="muted"> · from a position</span>
                )}
              </td>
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
  // Null for the usual start.
  startFen: string | null
  // The side the link suggests I play. Null leaves it to the form.
  startColor: PlayerColor | null
  onStart: (settings: BotGameSettings) => void
}

function GameSetup({ busy, startFen, startColor, onStart }: GameSetupProps) {
  const [opponent, setOpponent] = useState<Opponent>('maia')
  // Null until I pick one, so the even setting can fill it in once it loads.
  const [pickedRating, setPickedRating] = useState<number | null>(null)
  const [level, setLevel] = useState<MaiaLevel | null>(null)
  // From a position, I play the side the link names, or else the side to move.
  const [color, setColor] = useState<BotGameSettings['color']>(() => {
    if (startColor) return startColor
    return startFen?.split(' ')[1] === 'b' ? 'black' : 'white'
  })
  // Practice from a position is untimed unless I pick a clock.
  const [timeControl, setTimeControl] = useState<string | null>(
    startFen ? null : '600',
  )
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
    onStart({
      opponent,
      rating: opponent === 'maia' ? rating : null,
      color,
      time_control: timeControl,
      fen: startFen,
    })
  }

  return (
    <form className="play-setup" onSubmit={submit}>
      <h2>{startFen ? 'Play from this position' : 'New game'}</h2>
      {startFen && (
        <div>
          <div className="setup-board">
            <Board fen={startFen} orientation={color === 'black' ? 'black' : 'white'} />
          </div>
          <p className="muted">
            {positionStatus(startFen)}{' '}
            <a href="#/play">Play from the usual start instead</a>
          </p>
        </div>
      )}
      <fieldset>
        <legend>Opponent</legend>
        {OPPONENTS.map((choice) => (
          <label key={choice.value}>
            <input
              type="radio"
              name="opponent"
              checked={opponent === choice.value}
              onChange={() => setOpponent(choice.value)}
            />{' '}
            {choice.label}
          </label>
        ))}
      </fieldset>
      {opponent === 'maia' ? (
        <>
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
        </>
      ) : (
        <p className="muted">
          Stockfish plays at full strength, far beyond any human. Use it to test
          whether a position holds against the best defense.
        </p>
      )}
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
      {opponent === 'maia' && (
        <p className="muted">
          Maia's ratings are on the Lichess scale, not Chess.com's. Its first move
          after the server starts takes a second while it loads.
          {startFen && " Games from a set position don't count toward your level."}
        </p>
      )}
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
