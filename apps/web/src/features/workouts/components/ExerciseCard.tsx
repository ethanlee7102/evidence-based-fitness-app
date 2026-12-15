import { useState, useCallback, useId, useRef } from 'react'
import { ArrowDown, ArrowUp, ChevronDown, Plus, Timer, Trash2 } from 'lucide-react'
import type { PreviousSetData, WorkoutExercise, WorkoutSet } from '../types'
import { SetRow, SET_ROW_COLUMNS } from './SetRow'
import { weightUnit } from '../utils/unitConversion'
import { useProfile } from '../../onboarding/hooks/useProfile'
import { Menu, useConfirm, type MenuItem } from '../../../shared/components'

const REST_PRESETS: { label: string; value: number | null }[] = [
  { label: '30s', value: 30 },
  { label: '1:00', value: 60 },
  { label: '1:30', value: 90 },
  { label: '2:00', value: 120 },
  { label: '3:00', value: 180 },
  { label: 'Off', value: null },
]

function formatRestTime(seconds: number): string {
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  if (m > 0) return `${m}:${String(s).padStart(2, '0')}`
  return `${s}s`
}

interface ExerciseCardProps {
  workoutExercise: WorkoutExercise
  previousSets: PreviousSetData[]
  onAddSet: (workoutExerciseId: string) => void
  onUpdateSet: (setId: string, updates: Partial<WorkoutSet>) => void
  onDeleteSet: (workoutExerciseId: string, setId: string) => void
  onRemoveExercise: (workoutExerciseId: string) => void
  onReorder: (workoutExerciseId: string, direction: 'up' | 'down') => void
  onUpdateExercise?: (workoutExerciseId: string, updates: { rest_timer_seconds?: number | null; notes?: string | null }) => void
  isFirst: boolean
  isLast: boolean
}

export function ExerciseCard({
  workoutExercise,
  previousSets,
  onAddSet,
  onUpdateSet,
  onDeleteSet,
  onRemoveExercise,
  onReorder,
  onUpdateExercise,
  isFirst,
  isLast,
}: ExerciseCardProps) {
  const { profile } = useProfile()
  const units = profile?.unitsPreference ?? 'metric'
  const [collapsed, setCollapsed] = useState(false)
  const { confirm, dialog: confirmDialog } = useConfirm()
  const setsId = useId()
  const addSetRef = useRef<HTMLButtonElement>(null)

  const exercise = workoutExercise.exercise
  const sets = workoutExercise.sets
  const restTimerSeconds = workoutExercise.rest_timer_seconds
  const isBarbell = exercise.equipment === 'barbell'
  const done = sets.filter((s) => s.completed).length

  const handleDelete = useCallback(
    (setId: string) => {
      onDeleteSet(workoutExercise.id, setId)
      // The deleted row took the focused menu button with it
      requestAnimationFrame(() => addSetRef.current?.focus())
    },
    [workoutExercise.id, onDeleteSet],
  )

  const muscles = exercise.muscles
    ?.filter((m) => m.activation_level === 'maximum' || m.activation_level === 'high')
    .map((m) => m.muscle_group_name)
    .slice(0, 3)

  const restItems: MenuItem[] = REST_PRESETS.map((preset) => ({
    label: preset.label,
    checked: restTimerSeconds === preset.value,
    onSelect: () => onUpdateExercise?.(workoutExercise.id, { rest_timer_seconds: preset.value }),
  }))

  const optionItems: MenuItem[] = [
    ...(!isFirst
      ? [{ label: 'Move up', icon: ArrowUp, onSelect: () => onReorder(workoutExercise.id, 'up') }]
      : []),
    ...(!isLast
      ? [{ label: 'Move down', icon: ArrowDown, onSelect: () => onReorder(workoutExercise.id, 'down') }]
      : []),
    {
      label: 'Remove exercise',
      icon: Trash2,
      destructive: true,
      onSelect: async () => {
        const ok = await confirm({
          title: `Remove ${exercise.name}?`,
          body: sets.length > 0 ? 'Its sets in this workout go with it.' : undefined,
          confirmLabel: 'Remove',
          destructive: true,
        })
        if (ok) onRemoveExercise(workoutExercise.id)
      },
    },
  ]

  return (
    <section className="rounded-xl border border-line bg-surface">
      {/* Header */}
      <div className="flex items-center gap-1 p-3 pb-2">
        <button
          type="button"
          onClick={() => setCollapsed(!collapsed)}
          aria-expanded={!collapsed}
          aria-controls={setsId}
          className="-m-1 flex min-w-0 flex-1 items-center gap-2 rounded-md p-1 text-left"
        >
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium">{exercise.name}</span>
            {muscles && muscles.length > 0 && (
              <span className="block truncate text-xs text-fg-3">{muscles.join(', ')}</span>
            )}
          </span>
          <span className="shrink-0 font-mono text-xs tabular-nums text-fg-3" aria-label={`${done} of ${sets.length} sets done`}>
            {done}/{sets.length}
          </span>
          <ChevronDown
            className={`h-4 w-4 shrink-0 text-fg-3 transition-transform ${collapsed ? '-rotate-90' : ''}`}
            strokeWidth={1.5}
            aria-hidden="true"
          />
        </button>

        {onUpdateExercise && (
          <Menu
            label={`Rest timer for ${exercise.name}: ${restTimerSeconds != null ? formatRestTime(restTimerSeconds) : 'off'}`}
            icon={Timer}
            items={restItems}
            triggerText={restTimerSeconds != null ? formatRestTime(restTimerSeconds) : undefined}
            triggerClassName={`p-2 hover:text-fg ${restTimerSeconds != null ? 'text-accent-text' : 'text-fg-3'}`}
          />
        )}
        <Menu label={`Options for ${exercise.name}`} items={optionItems} />
      </div>

      {/* Sets */}
      {!collapsed && (
        <div id={setsId} className="px-2 pb-3 sm:px-3">
          <div className={`${SET_ROW_COLUMNS} py-1 text-xs text-fg-3`} aria-hidden="true">
            <div className="text-center">Set</div>
            <div className="hidden text-center min-[360px]:block">Previous</div>
            <div className="text-center">{weightUnit(units)}</div>
            <div className="text-center">Reps</div>
            <div className="text-center">RPE</div>
            <div />
            <div />
          </div>

          {sets.map((set) => (
            <SetRow
              key={set.id}
              set={set}
              previous={previousSets.find((p) => p.set_number === set.set_number)}
              showPlates={isBarbell}
              onUpdate={onUpdateSet}
              onDelete={handleDelete}
            />
          ))}

          <button
            ref={addSetRef}
            type="button"
            onClick={() => onAddSet(workoutExercise.id)}
            className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-lg py-2 text-sm text-fg-2 transition-colors hover:bg-raised-2 hover:text-fg"
          >
            <Plus className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
            Add set
          </button>
        </div>
      )}
      {confirmDialog}
    </section>
  )
}
