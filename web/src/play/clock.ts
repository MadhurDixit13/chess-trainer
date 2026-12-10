import { useEffect, useState } from 'react'
import type { BotGame, PlayerColor } from '../api.ts'

// Values use Chess.com's format: seconds, then seconds added per move.
export const TIME_CONTROLS: { value: string | null; label: string }[] = [
  { value: null, label: 'No clock' },
  { value: '600', label: '10+0' },
  { value: '900+10', label: '15+10' },
  { value: '1800', label: '30+0' },
]

// Writes 900+10 as 15+10: minutes, then seconds added per move.
export function timeControlLabel(timeControl: string): string {
  const [initial, increment = '0'] = timeControl.split('+')
  return `${Number(initial) / 60}+${increment}`
}

// m:ss, or h:mm:ss. Tenths show under ten seconds, when they matter.
export function formatClock(milliseconds: number): string {
  const clamped = Math.max(0, milliseconds)
  if (clamped < 10_000) {
    return `0:0${(Math.floor(clamped / 100) / 10).toFixed(1)}`
  }
  const totalSeconds = Math.floor(clamped / 1000)
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = String(totalSeconds % 60).padStart(2, '0')
  if (hours > 0) return `${hours}:${String(minutes).padStart(2, '0')}:${seconds}`
  return `${minutes}:${seconds}`
}

export function clockOf(
  clocks: NonNullable<BotGame['clocks']>,
  color: PlayerColor,
): number {
  return color === 'white' ? clocks.white_ms : clocks.black_ms
}

// Counts `fromMs` down from `startedAt`, a performance.now() time, while
// `running`. It measures real time, so a late or throttled timer only delays
// the display, never the count.
export function useCountdown(
  fromMs: number,
  startedAt: number,
  running: boolean,
): number {
  const [now, setNow] = useState(() => performance.now())
  useEffect(() => {
    if (!running) return
    const timer = window.setInterval(() => setNow(performance.now()), 100)
    return () => window.clearInterval(timer)
  }, [running])
  if (!running) return fromMs
  // `now` is from the last tick, which can come before the clock started.
  return fromMs - Math.max(0, now - startedAt)
}
