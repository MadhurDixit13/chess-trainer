import { useEffect, useState } from 'react'
import {
  fetchGameSummary,
  type GameSummary,
  type SyncProgress,
  syncGames,
  type TimeClass,
} from '../api.ts'
import { formatDate, messageOf, TIME_CLASS_NAMES } from '../format.ts'

function describeProgress({ done, total }: SyncProgress): string {
  if (total === 0) return 'Checking Chess.com for new games…'
  return `Importing month ${Math.min(done + 1, total)} of ${total}…`
}

function describeSummary(summary: GameSummary): string {
  const counts = Object.entries(summary.by_time_class).map(
    ([timeClass, count]) =>
      `${count.toLocaleString()} ${TIME_CLASS_NAMES[timeClass as TimeClass] ?? timeClass}`,
  )
  return `${summary.total.toLocaleString()} games imported: ${counts.join(', ')}.`
}

export function GameImport() {
  const [summary, setSummary] = useState<GameSummary | null>(null)
  const [progress, setProgress] = useState<SyncProgress | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    // Skip the update if the page went away before the reply came back.
    let ignore = false
    fetchGameSummary()
      .then((loaded) => {
        if (!ignore) setSummary(loaded)
      })
      .catch((caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [])

  async function handleSync() {
    setError(null)
    setNotice(null)
    setProgress({ done: 0, total: 0 })
    try {
      const added = await syncGames(setProgress)
      setNotice(
        added === 0 ? 'Already up to date.' : `Added ${added.toLocaleString()} games.`,
      )
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setProgress(null)
    }
    // Refresh even after a failure: the months before it were saved.
    try {
      setSummary(await fetchGameSummary())
    } catch (caught) {
      setError(messageOf(caught))
    }
  }

  const hasGames = summary !== null && summary.total > 0

  return (
    <div className="games">
      <h3>Games</h3>
      {summary &&
        (hasGames ? (
          <p>
            {describeSummary(summary)}
            {summary.newest_end_time !== null &&
              ` Newest from ${formatDate(summary.newest_end_time)}.`}
          </p>
        ) : (
          <p className="muted">
            No games imported yet. The first import fetches every month you've
            played, one at a time.
          </p>
        ))}
      <button type="button" onClick={handleSync} disabled={progress !== null}>
        {hasGames ? 'Sync new games' : 'Import games'}
      </button>
      {progress && (
        <div className="sync-progress">
          <progress value={progress.done} max={progress.total || 1} />
          <span className="muted">{describeProgress(progress)}</span>
        </div>
      )}
      {notice && <p>{notice}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {summary?.last_synced_at && (
        <p className="muted">
          Last synced {new Date(summary.last_synced_at * 1000).toLocaleString()}
        </p>
      )}
    </div>
  )
}
