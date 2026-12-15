import type { LucideIcon } from 'lucide-react'
import type { Exercise } from '../types'

interface ExerciseListItemProps {
  exercise: Exercise
  /** what choosing it does, drawn at the row's end (add, open) */
  icon: LucideIcon
  /** read before the name by screen readers, e.g. "Add" */
  actionLabel: string
  onClick: () => void
}

/** One exercise in a pickable list: name, equipment and main muscles */
export function ExerciseListItem({ exercise, icon: Icon, actionLabel, onClick }: ExerciseListItemProps) {
  const primaryMuscles = exercise.muscles
    ?.filter((m) => m.activation_level === 'maximum' || m.activation_level === 'high')
    .map((m) => m.muscle_group_name)
    .slice(0, 3)
  const meta = [exercise.equipment, primaryMuscles?.join(', ')].filter(Boolean).join(' · ')

  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-center justify-between gap-3 rounded-lg p-3 text-left transition-colors hover:bg-raised"
    >
      <span className="min-w-0">
        <span className="block truncate text-sm font-medium">
          <span className="sr-only">{actionLabel} </span>
          {exercise.name}
        </span>
        {meta && <span className="block truncate text-xs text-fg-3 first-letter:uppercase">{meta}</span>}
      </span>
      <Icon className="h-4 w-4 shrink-0 text-fg-3" strokeWidth={1.5} aria-hidden="true" />
    </button>
  )
}
