/**
 * Training weeks for the dashboard: Monday to Sunday in the visitor's local
 * time, so a Sunday-night session counts in the week the lifter lived it.
 */

import type { WorkoutSummary } from '../../workouts/types'

export const WEEKS_SHOWN = 12

/** Local midnight on the Monday of the week containing `date`. */
export function startOfWeek(date: Date): Date {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  const daysSinceMonday = (d.getDay() + 6) % 7
  d.setDate(d.getDate() - daysSinceMonday)
  return d
}

/** Local midnight on the Monday that opens the oldest week shown. */
export function rangeStart(now: Date = new Date()): Date {
  const d = startOfWeek(now)
  d.setDate(d.getDate() - 7 * (WEEKS_SHOWN - 1))
  return d
}

/** YYYY-MM-DD for a local date (toISOString would shift it to UTC). */
export function localIsoDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export interface WeekTotal {
  /** Monday of the week, local midnight */
  start: Date
  volumeKg: number
  sessions: number
  isCurrent: boolean
}

/**
 * Volume and session count per week, oldest first, for the last WEEKS_SHOWN
 * weeks including the current one. Weeks without training are present with 0,
 * so a break shows as a gap in the bars rather than disappearing.
 */
export function weeklyTotals(workouts: WorkoutSummary[], now: Date = new Date()): WeekTotal[] {
  const first = rangeStart(now)
  const weeks: WeekTotal[] = Array.from({ length: WEEKS_SHOWN }, (_, i) => {
    const start = new Date(first)
    start.setDate(first.getDate() + 7 * i)
    return { start, volumeKg: 0, sessions: 0, isCurrent: i === WEEKS_SHOWN - 1 }
  })
  // Keyed by calendar date, not getTime(): where DST starts at midnight, local
  // "midnight" that day is 01:00, so two routes to the same Monday can differ.
  const byKey = new Map(weeks.map((w) => [localIsoDate(w.start), w]))

  for (const w of workouts) {
    const week = byKey.get(localIsoDate(startOfWeek(new Date(w.started_at))))
    if (!week) continue
    week.volumeKg += w.total_volume_kg
    week.sessions += 1
  }
  return weeks
}

/** "Today", "Yesterday", "3 days ago", then a short date. Counts calendar days. */
export function relativeDay(iso: string, now: Date = new Date()): string {
  const then = new Date(iso)
  const dayMs = 86_400_000
  const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const days = Math.round((midnight(now) - midnight(then)) / dayMs)
  if (days <= 0) return 'Today'
  if (days === 1) return 'Yesterday'
  if (days < 7) return `${days} days ago`
  return then.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

/** "1 set", "3 sets" */
export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
