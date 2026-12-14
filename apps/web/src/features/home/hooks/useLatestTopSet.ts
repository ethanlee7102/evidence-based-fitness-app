import { useEffect, useMemo, useState } from 'react'
import { useAuth } from '../../auth/hooks/useAuth'
import { getWorkout } from '../../workouts/services/workoutService'
import type { Workout, WorkoutSummary } from '../../workouts/types'

export interface TopSet {
  exerciseName: string
  weightKg: number
  reps: number
  /** started_at of the session (ISO instant) */
  startedAt: string
}

/** Sessions to look back through for one with a barbell lift */
const LOOKBACK = 3

/**
 * The session's main barbell lift (the first barbell exercise in workout
 * order) and its heaviest completed working set. null if it has none.
 */
function topSetOf(workout: Workout): TopSet | null {
  const lifts = [...workout.exercises]
    .filter((e) => e.exercise?.equipment === 'barbell')
    .sort((a, b) => a.sort_order - b.sort_order)
  for (const lift of lifts) {
    let best: TopSet | null = null
    for (const s of lift.sets) {
      if (!s.completed || s.set_type === 'warmup' || !s.weight_kg || !s.reps) continue
      if (!best || s.weight_kg > best.weightKg || (s.weight_kg === best.weightKg && s.reps > best.reps)) {
        best = {
          exerciseName: lift.exercise.name,
          weightKg: s.weight_kg,
          reps: s.reps,
          startedAt: workout.started_at,
        }
      }
    }
    if (best) return best
  }
  return null
}

/**
 * The top set of the main barbell lift from the most recent session that
 * has one (the plate diagram only means something on a barbell). Reads full
 * workout detail, so every set is considered, not a truncated sample.
 *
 * `workouts` is the completed history, newest first; pass `ready` once it
 * has loaded so the card does not flash empty while it is still coming.
 */
export function useLatestTopSet(workouts: WorkoutSummary[], ready: boolean) {
  const { session } = useAuth()
  const token = session?.access_token

  const [topSet, setTopSet] = useState<TopSet | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  // Re-run only when the newest sessions actually change, not on every new array
  const ids = useMemo(() => workouts.slice(0, LOOKBACK).map((w) => w.id).join(','), [workouts])

  useEffect(() => {
    if (!ready) return
    if (!token || !ids) {
      setTopSet(null)
      setIsLoading(false)
      return
    }
    let cancelled = false

    async function load(authToken: string, workoutIds: string[]) {
      setIsLoading(true)
      try {
        let found: TopSet | null = null
        for (const id of workoutIds) {
          found = topSetOf(await getWorkout(authToken, id))
          if (found || cancelled) break
        }
        if (!cancelled) setTopSet(found)
      } catch (e) {
        // A missing highlight is not worth an error on the dashboard
        console.error('Failed to load the latest top set:', e)
        if (!cancelled) setTopSet(null)
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }

    load(token, ids.split(','))
    return () => {
      cancelled = true
    }
  }, [token, ids, ready])

  return { topSet, isLoading }
}
