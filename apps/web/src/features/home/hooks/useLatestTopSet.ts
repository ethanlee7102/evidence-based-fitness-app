import { useMemo } from 'react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { qk, useQueryScope } from '../../../shared/query'
import { workoutDetailQuery } from '../../workouts/queries'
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
 * workout detail through the shared detail cache, so every set is considered
 * and opening that session afterwards is instant.
 *
 * `workouts` is the completed history, newest first; pass `ready` once it
 * has loaded so the card does not flash empty while it is still coming.
 */
export function useLatestTopSet(workouts: WorkoutSummary[], ready: boolean) {
  const { uid, enabled } = useQueryScope()
  const client = useQueryClient()

  // The newest sessions decide the answer, so they are the key
  const ids = useMemo(() => workouts.slice(0, LOOKBACK).map((w) => w.id).join(','), [workouts])
  const active = enabled && ready && ids !== ''

  const query = useQuery({
    queryKey: qk.workouts.topSet(uid, ids),
    queryFn: async () => {
      for (const id of ids.split(',')) {
        const found = topSetOf(await client.fetchQuery(workoutDetailQuery(uid, id)))
        if (found) return found
      }
      return null
    },
    enabled: active,
    // A finished or deleted workout changes the key; keep the old card up
    // until the new answer is in, instead of flashing the loading state
    placeholderData: keepPreviousData,
    // The inner detail fetches already retry; don't multiply attempts
    retry: false,
  })

  return {
    // A missing highlight is not worth an error on the dashboard; on failure the card is just absent
    topSet: active ? (query.data ?? null) : null,
    isLoading: !ready || (active && query.isPending),
  }
}
