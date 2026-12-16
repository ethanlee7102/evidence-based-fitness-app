import { ChevronUp, ChevronDown, Trash2, Plus, X } from 'lucide-react'
import type { RoutineExerciseInput, RoutineSetInput, SetType } from '../types'

interface RoutineExerciseRowProps {
  exercise: RoutineExerciseInput
  index: number
  total: number
  onRemove: () => void
  onMoveUp: () => void
  onMoveDown: () => void
  onUpdateExercise: (updates: Partial<RoutineExerciseInput>) => void
  onAddSet: () => void
  onRemoveSet: (setIndex: number) => void
  onUpdateSet: (setIndex: number, updates: Partial<RoutineSetInput>) => void
}

const REST_PRESETS = [30, 60, 90, 120, 180, 300]

function formatRest(seconds: number): string {
  if (seconds < 60) return `${seconds}s`
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  return secs > 0 ? `${mins}m${secs}s` : `${mins}m`
}

export function RoutineExerciseRow({
  exercise,
  index,
  total,
  onRemove,
  onMoveUp,
  onMoveDown,
  onUpdateExercise,
  onAddSet,
  onRemoveSet,
  onUpdateSet,
}: RoutineExerciseRowProps) {
  const muscles = exercise.exercise.muscles
    ?.filter((m) => m.activation_level === 'maximum' || m.activation_level === 'high')
    .map((m) => m.muscle_group_name)
    .slice(0, 3)

  return (
    <div className="bg-surface border border-line rounded-xl">
      {/* Exercise header */}
      <div className="flex items-center justify-between p-3">
        <div className="flex-1 min-w-0">
          <h3 className="font-medium truncate">{exercise.exercise.name}</h3>
          {muscles && muscles.length > 0 && (
            <p className="text-xs text-fg-3">{muscles.join(', ')}</p>
          )}
        </div>

        <div className="flex items-center gap-0.5 ml-2">
          <button
            type="button"
            onClick={onMoveUp}
            disabled={index === 0}
            aria-label={`Move ${exercise.exercise.name} up`}
            className="rounded-md p-2 text-fg-3 transition-colors hover:text-fg disabled:cursor-default disabled:opacity-30"
          >
            <ChevronUp className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={onMoveDown}
            disabled={index === total - 1}
            aria-label={`Move ${exercise.exercise.name} down`}
            className="rounded-md p-2 text-fg-3 transition-colors hover:text-fg disabled:cursor-default disabled:opacity-30"
          >
            <ChevronDown className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={onRemove}
            aria-label={`Remove ${exercise.exercise.name}`}
            className="rounded-md p-2 text-fg-3 transition-colors hover:text-negative"
          >
            <Trash2 className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Rest timer */}
      <div className="px-3 pb-2">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-xs text-fg-3">Rest</span>
          {REST_PRESETS.map((sec) => (
            <button
              key={sec}
              type="button"
              onClick={() =>
                onUpdateExercise({
                  rest_timer_seconds: exercise.rest_timer_seconds === sec ? null : sec,
                })
              }
              aria-pressed={exercise.rest_timer_seconds === sec}
              className={`rounded-md border px-2 py-0.5 font-mono text-xs tabular-nums transition-colors ${
                exercise.rest_timer_seconds === sec
                  ? 'border-accent/60 bg-accent/15 text-fg'
                  : 'border-transparent bg-raised text-fg-2 hover:bg-raised-2'
              }`}
            >
              {formatRest(sec)}
            </button>
          ))}
        </div>
      </div>

      {/* Sets table */}
      <div className="px-3 pb-3">
        {/* Header */}
        <div className="flex items-center gap-3 py-1 text-xs text-fg-3" aria-hidden="true">
          <div className="w-8 text-center">Set</div>
          <div className="flex-1 text-center">Target reps</div>
          <div className="w-20 text-center">Type</div>
          <div className="w-8" />
        </div>

        {/* Set rows */}
        {exercise.sets.map((set, setIdx) => (
          <div key={setIdx} className="flex items-center gap-3 py-1.5">
            <div className="w-8 text-center font-mono text-xs tabular-nums text-fg-3">
              {set.set_type !== 'normal' ? set.set_type.charAt(0).toUpperCase() : set.set_number}
            </div>
            <div className="flex-1 flex justify-center">
              <input
                type="number"
                inputMode="numeric"
                value={set.target_reps ?? ''}
                onChange={(e) => {
                  const val = e.target.value
                  onUpdateSet(setIdx, { target_reps: val === '' ? null : parseInt(val, 10) })
                }}
                placeholder="-"
                aria-label={`Set ${set.set_number} target reps`}
                className="w-16 rounded-md border border-line-strong bg-raised px-2 py-1 text-center font-mono text-base tabular-nums focus:border-accent focus:outline-none sm:text-sm"
              />
            </div>
            <div className="w-20">
              <select
                value={set.set_type}
                onChange={(e) => onUpdateSet(setIdx, { set_type: e.target.value as SetType })}
                aria-label={`Set ${set.set_number} type`}
                className="w-full text-xs bg-raised border border-line-strong rounded-md px-1.5 py-1 text-fg-2 focus:outline-none focus:border-accent"
              >
                <option value="normal">Normal</option>
                <option value="warmup">Warm-up</option>
                <option value="dropset">Drop set</option>
                <option value="failure">Failure</option>
              </select>
            </div>
            <button
              type="button"
              onClick={() => onRemoveSet(setIdx)}
              aria-label={`Remove set ${set.set_number}`}
              className="flex h-8 w-8 items-center justify-center rounded-md text-fg-3 transition-colors hover:text-negative"
            >
              <X className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
            </button>
          </div>
        ))}

        {/* Add set button */}
        <button
          type="button"
          onClick={onAddSet}
          className="mt-1 flex items-center gap-1.5 rounded-md px-1 py-1.5 text-sm text-accent-text transition-colors hover:text-accent-text-hover"
        >
          <Plus className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
          Add set
        </button>
      </div>
    </div>
  )
}
