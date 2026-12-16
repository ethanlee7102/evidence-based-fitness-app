import { useId } from 'react'
import { Dumbbell, ClipboardList } from 'lucide-react'
import type { RoutineSummary } from '../types'
import { ModalDialog } from '../../../shared/components'

interface StartWorkoutChoiceModalProps {
  routines: RoutineSummary[]
  isStarting: boolean
  onStartEmpty: () => void
  onStartFromRoutine: (routineId: string) => void
  onClose: () => void
}

const OPTION =
  'flex w-full items-center gap-3 rounded-xl border border-line bg-raised p-3 text-left transition-colors hover:border-line-strong hover:bg-raised-2 disabled:opacity-50'

export function StartWorkoutChoiceModal({
  routines,
  isStarting,
  onStartEmpty,
  onStartFromRoutine,
  onClose,
}: StartWorkoutChoiceModalProps) {
  const titleId = useId()
  return (
    <ModalDialog labelledBy={titleId} onClose={onClose} dismissible={!isStarting}>
      <div className="border-b border-line p-4">
        <h2 id={titleId} className="text-center text-lg font-medium">
          Start workout
        </h2>
      </div>

      <div className="space-y-3 p-4" aria-busy={isStarting}>
        <button type="button" onClick={onStartEmpty} disabled={isStarting} className={OPTION} data-autofocus>
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-raised-2">
            <Dumbbell className="h-[18px] w-[18px] text-fg-2" strokeWidth={1.5} aria-hidden="true" />
          </span>
          <span>
            <span className="block font-medium">Empty workout</span>
            <span className="block text-xs text-fg-3">Add exercises as you go</span>
          </span>
        </button>

        <div className="flex items-center gap-3 text-xs text-fg-3">
          <div className="flex-1 border-t border-line" />
          <span>or start from a routine</span>
          <div className="flex-1 border-t border-line" />
        </div>

        <ul className="max-h-60 space-y-2 overflow-y-auto">
          {routines.map((r) => (
            <li key={r.id}>
              <button type="button" onClick={() => onStartFromRoutine(r.id)} disabled={isStarting} className={OPTION}>
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-raised-2">
                  <ClipboardList className="h-[18px] w-[18px] text-fg-2" strokeWidth={1.5} aria-hidden="true" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{r.name}</span>
                  <span className="block font-mono text-xs tabular-nums text-fg-3">
                    {r.exercise_count} exercises · {r.total_sets} sets
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>

      <div className="p-4 pt-0">
        <button
          type="button"
          onClick={onClose}
          disabled={isStarting}
          className="w-full rounded-lg py-2 text-sm text-fg-2 transition-colors hover:text-fg disabled:opacity-50"
        >
          {isStarting ? 'Starting…' : 'Cancel'}
        </button>
      </div>
    </ModalDialog>
  )
}
