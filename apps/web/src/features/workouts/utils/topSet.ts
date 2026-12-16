import type { WorkoutSet } from '../types'

/**
 * The heaviest completed working set (warm-ups skipped); more reps breaks a tie.
 * null if no completed set has both a weight and reps.
 */
export function topSetOf(sets: WorkoutSet[]): WorkoutSet | null {
  let best: WorkoutSet | null = null
  for (const s of sets) {
    if (!s.completed || s.set_type === 'warmup' || !s.weight_kg || !s.reps) continue
    if (!best || s.weight_kg > best.weight_kg! || (s.weight_kg === best.weight_kg && s.reps > best.reps!)) {
      best = s
    }
  }
  return best
}
