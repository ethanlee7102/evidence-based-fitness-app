import { useQuery } from '@tanstack/react-query'
import { currentToken, qk, useQueryScope } from '../../../shared/query'
import { listWorkouts } from '../../workouts/services/workoutService'
import type { WorkoutSummary } from '../../workouts/types'
import { rangeStart } from '../utils/weeks'

const PAGE = 100 // the API's maximum page size
const MAX_PAGES = 10 // 1,000 sessions in 12 weeks is not a real training log
const NONE: WorkoutSummary[] = []

async function loadRecent(uid: string | null): Promise<WorkoutSummary[]> {
  const token = await currentToken(uid)
  // An instant, not a bare date: the API compares it with started_at
  // (timestamptz), and a bare date would mean midnight UTC, not local.
  // Computed per fetch, so a refetch after the week turns over moves the window.
  const dateFrom = rangeStart().toISOString()

  const byId = new Map<string, WorkoutSummary>()
  let page = 0
  for (; page < MAX_PAGES; page++) {
    const batch = await listWorkouts(token, { limit: PAGE, offset: page * PAGE, date_from: dateFrom })
    // Offset paging over started_at can repeat a row across pages when times
    // tie or a workout lands mid-load; keep the first copy.
    for (const w of batch) if (!byId.has(w.id)) byId.set(w.id, w)
    if (batch.length < PAGE) break
  }
  if (page === MAX_PAGES) console.warn(`Dashboard: stopped after ${MAX_PAGES * PAGE} workouts`)
  return [...byId.values()].filter((w) => w.completed_at !== null)
}

/**
 * Every completed workout in the dashboard's window (the last WEEKS_SHOWN
 * weeks), newest first.
 */
export function useRecentTraining() {
  const { uid, enabled, authLoading } = useQueryScope()
  const query = useQuery({ queryKey: qk.workouts.recent(uid), queryFn: () => loadRecent(uid), enabled })

  return {
    workouts: query.data ?? NONE,
    // Loading only until there is something to show; background refetches are silent
    isLoading: authLoading || (enabled && query.isPending),
    // Only when there is nothing to show; a failed background refresh keeps the cached numbers
    error: query.error && !query.data ? query.error.message || 'Could not load your workouts' : null,
  }
}
