import { useState, useCallback, useId } from 'react'
import { Star } from 'lucide-react'
import type { Workout, FinishWorkoutRequest } from '../types'
import { formatDuration, formatVolume, displayWeight, weightUnit } from '../utils/unitConversion'
import { useProfile } from '../../onboarding/hooks/useProfile'
import { Button, ModalDialog, Stat, StatPanel } from '../../../shared/components'
import { topSetOf } from '../utils/topSet'

interface WorkoutSummaryModalProps {
  workout: Workout
  elapsed: number
  onFinish: (data: FinishWorkoutRequest) => Promise<void>
  onCancel: () => void
  isSaving: boolean
  /** a failed finish: shown here, since the workout's own banner sits behind this dialog */
  error?: string | null
}

export function WorkoutSummaryModal({
  workout,
  elapsed,
  onFinish,
  onCancel,
  isSaving,
  error,
}: WorkoutSummaryModalProps) {
  const { profile } = useProfile()
  const units = profile?.unitsPreference ?? 'metric'

  const [rating, setRating] = useState<number>(0)
  const [bodyWeight, setBodyWeight] = useState('')
  const [notes, setNotes] = useState('')

  // Calculate stats
  const completedSets = workout.exercises.flatMap((we) =>
    we.sets.filter((s) => s.completed),
  )
  const totalVolume = completedSets.reduce(
    (sum, s) => sum + (s.weight_kg || 0) * (s.reps || 0),
    0,
  )
  const exerciseCount = workout.exercises.length
  const setCount = completedSets.length

  const uncheckedSets = workout.exercises.flatMap((we) =>
    we.sets.filter((s) => !s.completed),
  )

  const handleFinish = useCallback(async () => {
    const data: FinishWorkoutRequest = {}
    if (rating > 0) data.rating = rating
    if (bodyWeight) {
      const bw = parseFloat(bodyWeight)
      if (!isNaN(bw)) {
        data.body_weight_kg = units === 'imperial' ? bw * 0.453592 : bw
      }
    }
    if (notes.trim()) data.notes = notes.trim()

    await onFinish(data)
  }, [rating, bodyWeight, notes, units, onFinish])

  const titleId = useId()

  return (
    <ModalDialog labelledBy={titleId} onClose={onCancel} dismissible={!isSaving}>
      <div className="max-h-[85dvh] overflow-y-auto p-6">
        <h2 id={titleId} className="mb-4 text-xl font-medium">
          Finish workout
        </h2>

        {error && (
          <p role="alert" className="mb-4 rounded-lg border border-negative/40 bg-negative/10 p-3 text-sm text-negative">
            {error}
          </p>
        )}

        {uncheckedSets.length > 0 && (
          <p className="mb-4 rounded-lg border border-warning/50 bg-warning/10 p-3 text-sm text-warning">
            {uncheckedSets.length} unchecked set{uncheckedSets.length !== 1 ? 's' : ''} won't be counted.
          </p>
        )}

        <StatPanel columns="grid-cols-2">
          <Stat label="Duration" value={formatDuration(elapsed)} />
          <Stat label="Volume" value={formatVolume(totalVolume, units)} />
          <Stat label="Exercises" value={String(exerciseCount)} />
          <Stat label="Sets" value={String(setCount)} />
        </StatPanel>

        {/* Each exercise's heaviest set */}
        <ul className="my-6 space-y-2 text-sm">
          {workout.exercises.map((we) => {
            const done = we.sets.filter((s) => s.completed).length
            const top = topSetOf(we.sets)
            return (
              <li key={we.id} className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 truncate text-fg-2">{we.exercise.name}</span>
                <span className="shrink-0 font-mono text-xs tabular-nums text-fg-3">
                  {done} set{done !== 1 ? 's' : ''}
                  {top && (
                    <>
                      {' · '}
                      {displayWeight(top.weight_kg!, units)} {weightUnit(units)} × {top.reps}
                    </>
                  )}
                </span>
              </li>
            )
          })}
        </ul>

        <fieldset className="mb-4">
          <legend className="mb-2 text-sm text-fg-2">How was this workout?</legend>
          <div className="flex justify-center gap-1">
            {[1, 2, 3, 4, 5].map((star) => (
              <button
                key={star}
                type="button"
                onClick={() => setRating(rating === star ? 0 : star)}
                aria-label={`${star} of 5`}
                aria-pressed={rating === star}
                className={`rounded-md p-1.5 transition-colors ${star <= rating ? 'text-fg' : 'text-fg-3 hover:text-fg-2'}`}
              >
                <Star className={`h-7 w-7 ${star <= rating ? 'fill-current' : ''}`} strokeWidth={1.5} aria-hidden="true" />
              </button>
            ))}
          </div>
        </fieldset>

        <div className="mb-4">
          <label htmlFor={`${titleId}-bw`} className="mb-1 block text-sm text-fg-2">
            Body weight ({weightUnit(units)}, optional)
          </label>
          <input
            id={`${titleId}-bw`}
            type="number"
            inputMode="decimal"
            value={bodyWeight}
            onChange={(e) => setBodyWeight(e.target.value)}
            placeholder={`e.g. ${units === 'imperial' ? '180' : '82'}`}
            className="w-full rounded-lg border border-line-strong bg-raised-2 px-3 py-2 font-mono text-base tabular-nums focus:border-accent focus:outline-none sm:text-sm
              [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
          />
        </div>

        <div className="mb-6">
          <label htmlFor={`${titleId}-notes`} className="mb-1 block text-sm text-fg-2">
            Notes (optional)
          </label>
          <textarea
            id={`${titleId}-notes`}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="How did it feel?"
            rows={2}
            className="w-full resize-none rounded-lg border border-line-strong bg-raised-2 px-3 py-2 text-base focus:border-accent focus:outline-none sm:text-sm"
          />
        </div>

        <div className="flex gap-3">
          <Button variant="secondary" className="flex-1" onClick={onCancel} disabled={isSaving}>
            Keep logging
          </Button>
          <Button className="flex-1" onClick={handleFinish} disabled={isSaving}>
            {isSaving ? 'Saving…' : 'Finish workout'}
          </Button>
        </div>
      </div>
    </ModalDialog>
  )
}
