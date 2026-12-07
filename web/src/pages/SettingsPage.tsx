import { type FormEvent, useEffect, useState } from 'react'
import {
  type ChesscomAccount,
  connectChesscom,
  fetchChesscomAccount,
} from '../api.ts'
import { formatDate, messageOf, TIME_CLASS_NAMES } from '../format.ts'
import { GameImport } from './GameImport.tsx'

export function SettingsPage() {
  const [account, setAccount] = useState<ChesscomAccount | null>(null)
  const [username, setUsername] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // Skip the update if the page went away before the reply came back.
    let ignore = false
    fetchChesscomAccount()
      .then((loaded) => {
        if (ignore) return
        setAccount(loaded)
        setUsername(loaded?.username ?? '')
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

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      const connected = await connectChesscom(username)
      setAccount(connected)
      setUsername(connected.username)
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setSaving(false)
    }
  }

  const isRefresh =
    account !== null && username.trim().toLowerCase() === account.username
  let buttonText = isRefresh ? 'Refresh' : 'Connect'
  if (saving) buttonText = 'Fetching…'

  return (
    <section>
      <h2>Settings</h2>
      <h3>Chess.com account</h3>
      <p className="muted">
        Your ratings and games are public on Chess.com, so the app needs only
        your username. No password.
      </p>
      <form className="connect-form" onSubmit={handleSubmit}>
        <label htmlFor="chesscom-username">Username</label>
        <input
          id="chesscom-username"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          autoComplete="off"
          spellCheck={false}
          disabled={loading || saving}
        />
        <button
          type="submit"
          disabled={loading || saving || username.trim() === ''}
        >
          {buttonText}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {account && <AccountSummary account={account} />}
      {account && (
        // A new key remounts it, so another account starts with fresh state.
        <GameImport key={account.username} />
      )}
    </section>
  )
}

function AccountSummary({ account }: { account: ChesscomAccount }) {
  const details = [
    `@${account.username}`,
    account.country_code,
    `joined ${formatDate(account.joined_at)}`,
  ].filter(Boolean)

  return (
    <div className="account">
      <div className="account-header">
        {account.avatar_url && (
          <img src={account.avatar_url} alt="" width={56} height={56} />
        )}
        <div>
          <strong>{account.name ?? account.username}</strong>
          <div className="muted">{details.join(' · ')}</div>
        </div>
      </div>

      {account.ratings.length === 0 ? (
        <p>No rated games yet.</p>
      ) : (
        <table className="ratings">
          <thead>
            <tr>
              <th>Time control</th>
              <th>Rating</th>
              <th>Best</th>
              <th>Won</th>
              <th>Lost</th>
              <th>Drawn</th>
            </tr>
          </thead>
          <tbody>
            {account.ratings.map((rating) => (
              <tr
                key={rating.time_class}
                className={rating.time_class === 'rapid' ? 'anchor' : undefined}
              >
                <td>{TIME_CLASS_NAMES[rating.time_class]}</td>
                <td>{rating.rating}</td>
                <td>{rating.best_rating ?? '—'}</td>
                <td>{rating.wins}</td>
                <td>{rating.losses}</td>
                <td>{rating.draws}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {account.puzzle_rating_highest !== null && (
        <p>
          Puzzles: highest {account.puzzle_rating_highest}, lowest{' '}
          {account.puzzle_rating_lowest ?? '—'}.{' '}
          <span className="muted">
            Chess.com shares only these two, not your current puzzle rating.
          </span>
        </p>
      )}
      <p className="muted">
        Fetched {new Date(account.fetched_at * 1000).toLocaleString()}
      </p>
    </div>
  )
}
