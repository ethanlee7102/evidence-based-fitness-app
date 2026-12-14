import { useEffect, useState } from 'react'
import { useAuth } from '../../auth/hooks/useAuth'
import { listWorkouts } from '../../workouts/services/workoutService'
import type { WorkoutSummary } from '../../workouts/types'
import { rangeStart } from '../utils/weeks'

const PAGE = 100 // the API's maximum page size
const MAX_PAGES = 10 // 1,000 sessions in 12 weeks is not a real training log

/**
 * Every completed workout in the dashboard's window (the last WEEKS_SHOWN
 * weeks), newest first. Pages through the list so a busy log is not cut off.
 */
export function useRecentTraining() {
  const { session, loading: authLoading } = useAuth()
  const token = session?.access_token

  const [workouts, setWorkouts] = useState<WorkoutSummary[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (authLoading) return
    if (!token) {
      setWorkouts([])
      setIsLoading(false)
      return
    }
    let cancelled = false
    // An instant, not a bare date: the API compares it with started_at
    // (timestamptz), and a bare date would mean midnight UTC, not local.
    const dateFrom = rangeStart().toISOString()

    async function load(authToken: string) {
      setIsLoading(true)
      setError(null)
      try {
        const byId = new Map<string, WorkoutSummary>()
        let page = 0
        for (; page < MAX_PAGES; page++) {
          const batch = await listWorkouts(authToken, {
            limit: PAGE,
            offset: page * PAGE,
            date_from: dateFrom,
          })
          // Offset paging over started_at can repeat a row across pages when
          // times tie or a workout lands mid-load; keep the first copy.
          for (const w of batch) if (!byId.has(w.id)) byId.set(w.id, w)
          if (batch.length < PAGE) break
        }
        if (page === MAX_PAGES) console.warn(`Dashboard: stopped after ${MAX_PAGES * PAGE} workouts`)
        if (!cancelled) setWorkouts([...byId.values()].filter((w) => w.completed_at !== null))
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : 'Could not load your workouts')
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }

    load(token)
    return () => {
      cancelled = true
    }
  }, [token, authLoading])

  return { workouts, isLoading, error }
}
