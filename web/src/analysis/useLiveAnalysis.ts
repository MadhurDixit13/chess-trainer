import { useEffect, useRef, useState } from 'react'
import {
  type AnalysisError,
  type AnalysisRequest,
  type AnalysisUpdate,
  liveAnalysisUrl,
} from '../api.ts'

const RETRY_MILLISECONDS = 2000

export type LiveAnalysis = {
  // The reply for the position asked about last. Null until it arrives.
  current: AnalysisUpdate | null
  error: string | null
}

// Streams Stockfish's lines for the position reached by playing `moves` from
// `fen`. Passing enabled = false stops the engine.
export function useLiveAnalysis(
  fen: string,
  moves: string[],
  enabled: boolean,
): LiveAnalysis {
  const socketRef = useRef<WebSocket | null>(null)
  const lastIdRef = useRef(0)
  const [connection, setConnection] = useState(0)
  const [connected, setConnected] = useState(false)
  const [requested, setRequested] = useState<{
    id: number
    fen: string
    movesKey: string
  } | null>(null)
  const [latest, setLatest] = useState<AnalysisUpdate | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Opens the socket. Bumping `connection` opens a new one after a drop, such
  // as when make dev restarts the server on a save.
  useEffect(() => {
    if (!enabled) return
    const socket = new WebSocket(liveAnalysisUrl())
    socketRef.current = socket
    // Like the ignore flag for fetches: a closed effect handles nothing.
    let active = true
    // Set by an error that ends the session, such as Stockfish not installed.
    let fatal = false
    let retryTimer: number | undefined

    socket.addEventListener('open', () => {
      if (!active) return
      setConnected(true)
      setError(null)
    })
    socket.addEventListener('message', (event) => {
      if (!active) return
      const message = JSON.parse(String(event.data)) as
        | AnalysisUpdate
        | AnalysisError
      if (message.type === 'analysis') {
        setLatest(message)
      } else if (message.id === null) {
        fatal = true
        setError(message.detail)
      } else if (message.id === lastIdRef.current) {
        setError(message.detail)
      }
    })
    socket.addEventListener('close', () => {
      if (!active) return
      setConnected(false)
      if (fatal) return
      setError("Can't reach the server for live analysis. Trying again…")
      retryTimer = window.setTimeout(
        () => setConnection((count) => count + 1),
        RETRY_MILLISECONDS,
      )
    })

    return () => {
      active = false
      window.clearTimeout(retryTimer)
      socketRef.current = null
      setConnected(false)
      setRequested(null)
      socket.close()
    }
  }, [connection, enabled])

  // A string, so a new array with the same moves doesn't send again.
  const movesKey = moves.join(' ')

  // Asks about the current position whenever it changes.
  useEffect(() => {
    const socket = socketRef.current
    if (!connected || socket === null) return
    if (!enabled || socket.readyState !== WebSocket.OPEN) return
    lastIdRef.current += 1
    const request: AnalysisRequest = {
      type: 'analyse',
      id: lastIdRef.current,
      fen,
      moves: movesKey === '' ? [] : movesKey.split(' '),
    }
    setRequested({ id: lastIdRef.current, fen, movesKey })
    setError(null)
    socket.send(JSON.stringify(request))
  }, [connected, enabled, fen, movesKey])

  // The effect sends after render. Hide the old line on that first render too.
  const current =
    enabled && requested?.fen === fen && requested.movesKey === movesKey &&
    latest?.id === requested.id ? latest : null
  return { current, error }
}
