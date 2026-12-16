import { useState, useCallback, useId } from 'react'
import { X } from 'lucide-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../auth/hooks/useAuth'
import { currentToken, qk, useQueryScope } from '../../../shared/query'
import { createExercise, getMuscleGroups } from '../services/workoutService'
import type { Exercise, MuscleGroup, Equipment } from '../types'
import { EQUIPMENT_OPTIONS } from '../types'
import { Button, ModalDialog } from '../../../shared/components'

const NO_MUSCLES: MuscleGroup[] = []

interface CreateExerciseFormProps {
  onCreated: (exercise: Exercise) => void
  onClose: () => void
}

export function CreateExerciseForm({ onCreated, onClose }: CreateExerciseFormProps) {
  const { session: authSession } = useAuth()
  const token = authSession?.access_token
  const client = useQueryClient()
  const { uid, enabled } = useQueryScope()

  const [name, setName] = useState('')
  const [equipment, setEquipment] = useState<Equipment | ''>('')
  const [bodyRegion, setBodyRegion] = useState<'upper' | 'lower' | 'full' | ''>('')
  const [selectedMuscles, setSelectedMuscles] = useState<Set<string>>(new Set())
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Reference data, the same for everyone: fetched once per visit
  const { data: muscleGroups = NO_MUSCLES } = useQuery({
    queryKey: qk.muscleGroups(),
    queryFn: async () => getMuscleGroups(await currentToken(uid)),
    staleTime: Infinity,
    enabled,
  })

  const toggleMuscle = useCallback((id: string) => {
    setSelectedMuscles((prev) => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }, [])

  const handleSubmit = useCallback(async () => {
    if (!token || !name.trim()) return
    setIsSubmitting(true)
    setError(null)

    try {
      const exercise = await createExercise(token, {
        name: name.trim(),
        equipment: equipment || undefined,
        body_region: bodyRegion || undefined,
        muscle_group_ids: Array.from(selectedMuscles),
      })
      // New exercise shows up in search and the exercise library
      void client.invalidateQueries({ queryKey: qk.exercises.all(uid) })
      onCreated(exercise)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create exercise')
    } finally {
      setIsSubmitting(false)
    }
  }, [token, name, equipment, bodyRegion, selectedMuscles, onCreated, client, uid])

  // Group muscles by category
  const musclesByCategory = muscleGroups.reduce(
    (acc, mg) => {
      if (!acc[mg.category]) acc[mg.category] = []
      acc[mg.category].push(mg)
      return acc
    },
    {} as Record<string, MuscleGroup[]>,
  )

  const titleId = useId()
  const chip = (on: boolean) =>
    `rounded-lg border text-sm transition-colors ${
      on ? 'border-accent/60 bg-accent/15 text-fg' : 'border-transparent bg-raised text-fg-2 hover:bg-raised-2'
    }`

  return (
    <ModalDialog labelledBy={titleId} onClose={onClose} variant="fullscreen" dismissible={!isSubmitting}>
      <form
        className="mx-auto flex h-full w-full max-w-2xl flex-col"
        onSubmit={(e) => {
          e.preventDefault()
          void handleSubmit()
        }}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-line p-4">
          <h2 id={titleId} className="text-lg font-medium">
            Create exercise
          </h2>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="Close"
            className="-m-2 rounded-md p-2 text-fg-2 transition-colors hover:text-fg"
          >
            <X className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {error && (
            <p role="alert" className="rounded-lg border border-negative/40 bg-negative/10 p-3 text-sm text-negative">
              {error}
            </p>
          )}

          {/* Name */}
          <div>
            <label htmlFor={`${titleId}-name`} className="text-sm text-fg-2 mb-1 block">
              Name
            </label>
            <input
              id={`${titleId}-name`}
              required
              data-autofocus
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Reverse-grip pulldown"
              className="w-full rounded-lg border border-line bg-raised px-4 py-2.5 text-base placeholder-fg-3 focus:border-accent focus:outline-none sm:text-sm"
            />
          </div>

          {/* Equipment */}
          <div>
            <label htmlFor={`${titleId}-equipment`} className="text-sm text-fg-2 mb-1 block">
              Equipment
            </label>
            <select
              id={`${titleId}-equipment`}
              value={equipment}
              onChange={(e) => setEquipment(e.target.value as Equipment | '')}
              className="w-full rounded-lg border border-line bg-raised px-3 py-2 text-base text-fg-2 sm:text-sm"
            >
              <option value="">Choose equipment</option>
              {EQUIPMENT_OPTIONS.map((eq) => (
                <option key={eq} value={eq}>
                  {eq.charAt(0).toUpperCase() + eq.slice(1)}
                </option>
              ))}
            </select>
          </div>

          {/* Body region */}
          <fieldset>
            <legend className="text-sm text-fg-2 mb-1">Body region</legend>
            <div className="flex gap-2">
              {(['upper', 'lower', 'full'] as const).map((region) => (
                <button
                  key={region}
                  type="button"
                  onClick={() => setBodyRegion(bodyRegion === region ? '' : region)}
                  aria-pressed={bodyRegion === region}
                  className={`flex-1 py-2 ${chip(bodyRegion === region)}`}
                >
                  {region.charAt(0).toUpperCase() + region.slice(1)}
                </button>
              ))}
            </div>
          </fieldset>

          {/* Muscle groups */}
          <fieldset>
            <legend className="text-sm text-fg-2 mb-2">Target muscles (optional)</legend>
            <div className="space-y-3">
              {Object.entries(musclesByCategory).map(([category, muscles]) => (
                <div key={category}>
                  <p className="text-xs text-fg-3 font-medium mb-1">
                    {category}
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {muscles.map((mg) => (
                      <button
                        key={mg.id}
                        type="button"
                        onClick={() => toggleMuscle(mg.id)}
                        aria-pressed={selectedMuscles.has(mg.id)}
                        className={`px-2.5 py-1 text-xs ${chip(selectedMuscles.has(mg.id))}`}
                      >
                        {mg.name}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </fieldset>
        </div>

        {/* Submit */}
        <div className="p-4 border-t border-line">
          <Button type="submit" className="w-full" disabled={!name.trim() || isSubmitting}>
            {isSubmitting ? 'Creating…' : 'Create exercise'}
          </Button>
        </div>
      </form>
    </ModalDialog>
  )
}
