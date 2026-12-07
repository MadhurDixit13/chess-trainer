import type { TimeClass } from './api.ts'

export const TIME_CLASS_NAMES: Record<TimeClass, string> = {
  rapid: 'Rapid',
  blitz: 'Blitz',
  bullet: 'Bullet',
  daily: 'Daily',
}

export function messageOf(caught: unknown): string {
  return caught instanceof Error ? caught.message : String(caught)
}

export function formatDate(unixSeconds: number): string {
  return new Date(unixSeconds * 1000).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}
