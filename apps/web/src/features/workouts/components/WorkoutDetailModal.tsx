import { useId, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Check, ClipboardList, Star, X } from 'lucide-react'
import { useQueryScope } from '../../../shared/query'
import { Loading, ModalDialog, Stat, StatPanel } from '../../../shared/components'
import { workoutDetailQuery } from '../queries'
import type { Workout, WorkoutExercise } from '../types'
import { formatDuration, formatVolume, displayWeight, weightUnit } from '../utils/unitConversion'
import { describePlates, describeRounding, loadout } from '../utils/plates'
import { topSetOf } from '../utils/topSet'
import { useProfile } from '../../onboarding/hooks/useProfile'
import { SaveAsRoutineModal } from './SaveAsRoutineModal'
import { PlateDiagram } from './PlateDiagram'

type Units = 'metric' | 'imperial'

interface WorkoutDetailModalProps {
  workoutId: string
  onClose: () => void
}

export function WorkoutDetailModal({ workoutId, onClose }: WorkoutDetailModalProps) {
  const { uid, enabled } = useQueryScope()
  const { profile } = useProfile()
  const units = profile?.unitsPreference ?? 'metric'
  const titleId = useId()

  const query = useQuery({ ...workoutDetailQuery(uid, workoutId), enabled })
  const workout = query.data ?? null
  const error = query.error ? query.error.message || 'Failed to load workout' : null
  const [showSaveAsRoutine, setShowSaveAsRoutine] = useState(false)
  const [savedAsRoutine, setSavedAsRoutine] = useState(false)

  const date = workout ? new Date(workout.started_at) : null
  const dateStr = date?.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' })
  const timeStr = date?.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })

  return (
    // One dialog through loading, error and loaded, so focus handling runs once
    <ModalDialog labelledBy={titleId} onClose={onClose} variant="fullscreen">
      <div className="flex h-full flex-col">
        {/* Header */}
        <div className="border-b border-line">
          <div className="mx-auto flex w-full max-w-2xl items-center justify-between gap-3 p-4">
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="-m-2 rounded-md p-2 text-fg-2 transition-colors hover:text-fg"
            >
              <X className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />
            </button>
            <div className="min-w-0 text-center">
              <h2 id={titleId} className="truncate font-medium">
                {dateStr ?? 'Workout'}
              </h2>
              {timeStr && <p className="text-sm text-fg-2">{timeStr}</p>}
            </div>
            {workout?.completed_at ? (
              <button
                type="button"
                onClick={() => setShowSaveAsRoutine(true)}
                disabled={savedAsRoutine}
                aria-label={savedAsRoutine ? 'Saved as routine' : 'Save as routine'}
                className="flex items-center gap-1.5 rounded-md text-sm text-accent-text transition-colors hover:text-accent-text-hover disabled:text-fg-2"
              >
                {savedAsRoutine ? (
                  <Check className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                ) : (
                  <ClipboardList className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                )}
                <span className="hidden sm:inline">{savedAsRoutine ? 'Saved' : 'Save as routine'}</span>
              </button>
            ) : (
              <div className="w-5" />
            )}
          </div>
        </div>

        {/* Data first: a failed background refresh keeps showing the workout already loaded */}
        {workout ? (
          <WorkoutBody workout={workout} units={units} />
        ) : query.isPending ? (
          <Loading className="flex-1" />
        ) : (
          <div className="flex flex-1 items-center justify-center p-4 text-center">
            <p role="alert" className="text-negative">
              {error || 'Workout not found'}
            </p>
          </div>
        )}
      </div>

      {showSaveAsRoutine && (
        <SaveAsRoutineModal
          workoutId={workoutId}
          onSaved={() => {
            setShowSaveAsRoutine(false)
            setSavedAsRoutine(true)
          }}
          onClose={() => setShowSaveAsRoutine(false)}
        />
      )}
    </ModalDialog>
  )
}

function WorkoutBody({ workout, units }: { workout: Workout; units: Units }) {
  let completedSets = 0
  let totalVolume = 0
  for (const we of workout.exercises) {
    for (const s of we.sets) {
      if (s.completed) {
        completedSets++
        totalVolume += (s.weight_kg ?? 0) * (s.reps ?? 0)
      }
    }
  }

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-2xl space-y-4 p-4">
        <StatPanel columns="grid-cols-2 sm:grid-cols-4">
          <Stat
            label="Duration"
            value={workout.duration_seconds != null ? formatDuration(workout.duration_seconds) : null}
          />
          <Stat label="Exercises" value={String(workout.exercises.length)} />
          <Stat label="Sets" value={String(completedSets)} />
          <Stat label="Volume" value={formatVolume(totalVolume, units)} />
        </StatPanel>

        {(workout.rating != null || workout.body_weight_kg != null || workout.notes) && (
          <div className="space-y-2 text-sm text-fg-2">
            {workout.rating != null && (
              <div className="flex items-center gap-2">
                <span>Rating</span>
                <span className="flex gap-0.5" role="img" aria-label={`${workout.rating} of 5`}>
                  {[1, 2, 3, 4, 5].map((star) => (
                    <Star
                      key={star}
                      className={`h-4 w-4 ${star <= workout.rating! ? 'fill-current text-fg' : 'text-fg-3'}`}
                      strokeWidth={1.5}
                      aria-hidden="true"
                    />
                  ))}
                </span>
              </div>
            )}
            {workout.body_weight_kg != null && (
              <p>
                Body weight{' '}
                <span className="font-mono tabular-nums text-fg">
                  {displayWeight(workout.body_weight_kg, units)} {weightUnit(units)}
                </span>
              </p>
            )}
            {workout.notes && <p className="whitespace-pre-line text-fg">{workout.notes}</p>}
          </div>
        )}

        {workout.exercises.map((we) => (
          <ExerciseSets key={we.id} we={we} units={units} />
        ))}
      </div>
    </div>
  )
}

function ExerciseSets({ we, units }: { we: WorkoutExercise; units: Units }) {
  const muscles = we.exercise.muscles
    ?.filter((m) => m.activation_level === 'maximum' || m.activation_level === 'high')
    .map((m) => m.muscle_group_name)
    .slice(0, 3)
  const hasRpe = we.sets.some((s) => s.rpe != null)
  const hasTypes = we.sets.some((s) => s.set_type !== 'normal')

  // The signature detail: a barbell lift's top set, with its plates
  const top = we.exercise.equipment === 'barbell' ? topSetOf(we.sets) : null
  const load = top ? loadout(top.weight_kg!, units) : null
  const rounding = load ? describeRounding(load) : null

  return (
    <section className="rounded-xl border border-line bg-surface">
      <div className="flex items-start justify-between gap-4 p-4 pb-2">
        <div className="min-w-0">
          <h3 className="font-medium">{we.exercise.name}</h3>
          {muscles && muscles.length > 0 && <p className="text-xs text-fg-3">{muscles.join(', ')}</p>}
        </div>
        {top && (
          <div className="flex shrink-0 items-center gap-3">
            {load && <PlateDiagram load={load} size="sm" />}
            <div className="text-right">
              <p className="font-mono text-sm tabular-nums text-fg">
                {displayWeight(top.weight_kg!, units)} × {top.reps}
              </p>
              <p className="text-xs text-fg-3">Top set</p>
            </div>
          </div>
        )}
      </div>
      {load && (
        <p className="px-4 font-mono text-xs tabular-nums text-fg-3">
          {describePlates(load)}
          {rounding && ` · ${rounding}`}
        </p>
      )}

      <table className="mt-2 w-full table-fixed text-sm">
        <thead>
          <tr className="text-xs text-fg-3">
            <th scope="col" className="w-14 py-1 pl-4 text-center font-normal">Set</th>
            <th scope="col" className="py-1 text-center font-normal">{weightUnit(units)}</th>
            <th scope="col" className="py-1 text-center font-normal">Reps</th>
            {hasRpe && <th scope="col" className="w-14 py-1 text-center font-normal">RPE</th>}
            {hasTypes && <th scope="col" className="w-20 py-1 pr-4 text-center font-normal">Type</th>}
          </tr>
        </thead>
        <tbody className="font-mono tabular-nums">
          {we.sets.map((s) => (
            <tr key={s.id} className={s.completed ? 'text-fg' : 'text-fg-3'}>
              <td className="py-1.5 pl-4 text-center text-fg-3">
                {s.set_type !== 'normal' ? s.set_type.charAt(0).toUpperCase() : s.set_number}
              </td>
              <td className="py-1.5 text-center">{s.weight_kg != null ? displayWeight(s.weight_kg, units) : '-'}</td>
              <td className="py-1.5 text-center">{s.reps ?? '-'}</td>
              {hasRpe && <td className="py-1.5 text-center">{s.rpe ?? '-'}</td>}
              {hasTypes && (
                <td className="py-1.5 pr-4 text-center font-sans">
                  {s.set_type !== 'normal' && (
                    <span className="rounded-md bg-raised-2 px-1.5 py-0.5 text-xs capitalize text-fg-2">
                      {s.set_type}
                    </span>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="h-2" />
    </section>
  )
}
