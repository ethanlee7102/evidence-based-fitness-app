import { describe, expect, it } from 'vitest'
import type { WorkoutSet } from '../types'
import { topSetOf } from './topSet'

let nextId = 0
function set(fields: Partial<WorkoutSet>): WorkoutSet {
  nextId += 1
  return {
    id: `set-${nextId}`,
    workout_exercise_id: 'we-1',
    set_number: nextId,
    weight_kg: null,
    reps: null,
    rpe: null,
    set_type: 'normal',
    duration_seconds: null,
    rest_seconds: null,
    is_to_failure: false,
    completed: true,
    completed_at: null,
    created_at: '2026-12-01T00:00:00Z',
    ...fields,
  }
}

describe('topSetOf', () => {
  it('picks the heaviest completed set', () => {
    const top = set({ weight_kg: 140, reps: 3 })
    expect(topSetOf([set({ weight_kg: 120, reps: 5 }), top, set({ weight_kg: 130, reps: 4 })])).toBe(top)
  })

  it('breaks a weight tie with more reps', () => {
    const top = set({ weight_kg: 100, reps: 6 })
    expect(topSetOf([set({ weight_kg: 100, reps: 5 }), top, set({ weight_kg: 100, reps: 4 })])).toBe(top)
  })

  it('is the heaviest set, not the most volume', () => {
    // 100 x 10 is more volume than 120 x 3, but 120 is the top set
    const top = set({ weight_kg: 120, reps: 3 })
    expect(topSetOf([set({ weight_kg: 100, reps: 10 }), top])).toBe(top)
  })

  it('skips warm-ups, unfinished sets and sets missing a weight or reps', () => {
    const top = set({ weight_kg: 80, reps: 5 })
    expect(
      topSetOf([
        set({ weight_kg: 200, reps: 1, set_type: 'warmup' }),
        set({ weight_kg: 180, reps: 2, completed: false }),
        set({ weight_kg: 160, reps: null }),
        set({ weight_kg: null, reps: 10 }),
        top,
      ]),
    ).toBe(top)
  })

  it('returns null when no set counts', () => {
    expect(topSetOf([])).toBeNull()
    expect(topSetOf([set({ weight_kg: 60, reps: 5, completed: false })])).toBeNull()
  })
})
