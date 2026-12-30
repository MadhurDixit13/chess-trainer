import type { Move } from 'chess.js'
import { useEffect, useState } from 'react'
import { formatScore } from '../analysis/score.ts'
import {
  fetchMoveScores,
  fetchPlayedMoves,
  type PlayedMove,
  type PlayedMoves,
  type PlayerColor,
  type Score,
} from '../api.ts'
import { playUci } from '../board/rules.ts'
import { formatDate, messageOf } from '../format.ts'
import { gameCount, playedShare, resultShares } from './played.ts'

// Stepping quickly through a line asks only about the position it stops on.
const SETTLE_MILLISECONDS = 300

type Found = {
  fen: string
  played: PlayedMoves | null
  scores: Record<string, Score> | null
  error: string | null
  scoreError: string | null
}

type Props = {
  fen: string
  color: PlayerColor
  // UCI moves the repertoire already has here.
  known: string[]
  // Whether a move may be added here. The first move decides the repertoire.
  fits: (uci: string) => boolean
  busy: boolean
  onAdd: (move: Move) => void
  onOpen: (move: Move) => void
}

// What Lichess players around my level play in a position, how it went for
// my side, and Stockfish's score for each move.
export function MovesPlayed({ fen, color, known, fits, busy, onAdd, onOpen }: Props) {
  const [found, setFound] = useState<Found | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let ignore = false
    async function load() {
      const empty = { fen, played: null, scores: null, error: null, scoreError: null }
      let played: PlayedMoves
      try {
        played = await fetchPlayedMoves(fen)
      } catch (caught) {
        if (!ignore) setFound({ ...empty, error: messageOf(caught) })
        return
      }
      if (ignore) return
      setFound({ ...empty, played })
      if (played.moves.length === 0) return
      try {
        const { scores } = await fetchMoveScores(fen)
        if (!ignore) setFound({ ...empty, played, scores })
      } catch (caught) {
        if (!ignore) setFound({ ...empty, played, scoreError: messageOf(caught) })
      }
    }
    const timer = window.setTimeout(() => void load(), SETTLE_MILLISECONDS)
    return () => {
      ignore = true
      window.clearTimeout(timer)
    }
  }, [fen, attempt])

  function retry() {
    setFound(null)
    setAttempt(attempt + 1)
  }

  // An answer about another position is old.
  const current = found?.fen === fen ? found : null
  const played = current?.played
  const error = current?.error ?? current?.scoreError
  return (
    <section className="study-card">
      <strong>What players rated 1400–2000 play</strong>
      {!current && <p className="muted">Asking Lichess…</p>}
      {error && (
        <>
          <p className="error">{error}</p>
          <button className="quiet" onClick={retry}>
            Try again
          </button>
        </>
      )}
      {played && played.moves.length === 0 && (
        <p className="muted">No games on Lichess at this level got here.</p>
      )}
      {played && played.moves.length > 0 && (
        <>
          <table className="report-table played-table">
            <thead>
              <tr>
                <th>Move</th>
                <th>Played</th>
                <th>Win · draw · loss</th>
                <th>Stockfish</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {played.moves.map((move) => (
                <PlayedRow
                  key={move.uci}
                  fen={fen}
                  color={color}
                  move={move}
                  total={gameCount(played)}
                  score={current?.scores?.[move.uci]}
                  scoring={!current?.scores && !current?.scoreError}
                  known={known.includes(move.uci)}
                  fits={fits(move.uci)}
                  busy={busy}
                  onAdd={onAdd}
                  onOpen={onOpen}
                />
              ))}
            </tbody>
          </table>
          <small className="muted">
            {gameCount(played).toLocaleString()} blitz and rapid games on
            Lichess, as of {formatDate(played.fetched_at)}. Results are for{' '}
            {color === 'white' ? 'White' : 'Black'}, your side here. A positive
            Stockfish score favors White.
          </small>
        </>
      )}
    </section>
  )
}

type RowProps = Omit<Props, 'known' | 'fits'> & {
  move: PlayedMove
  total: number
  score: Score | undefined
  scoring: boolean
  known: boolean
  fits: boolean
}

function PlayedRow({
  fen, color, move, total, score, scoring, known, fits, busy, onAdd, onOpen,
}: RowProps) {
  const games = gameCount(move)
  const { win, draw, loss } = resultShares(move, color)

  function use(action: (move: Move) => void) {
    const played = playUci(fen, move.uci)
    if (played) action(played)
  }

  return (
    <tr>
      <th scope="row">{move.san}</th>
      <td>
        {playedShare(games, total)}
        <small>{games.toLocaleString()}</small>
      </td>
      <td>
        {win} · {draw} · {loss}
      </td>
      <td>{score ? formatScore(score) : scoring ? '…' : '–'}</td>
      <td>
        {known ? (
          <button
            className="link-button"
            aria-label={`Go to ${move.san}`}
            onClick={() => use(onOpen)}
          >
            ✓ Open
          </button>
        ) : (
          fits && (
            <button
              className="link-button"
              disabled={busy}
              aria-label={`Add ${move.san}`}
              onClick={() => use(onAdd)}
            >
              + Add
            </button>
          )
        )}
      </td>
    </tr>
  )
}
