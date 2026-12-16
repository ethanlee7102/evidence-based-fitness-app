import { useCallback, useState, useEffect } from 'react'
import { Check, Trash2 } from 'lucide-react'
import type { PreviousSetData, WorkoutSet } from '../types'
import { displayWeight, inputToKg, weightUnit } from '../utils/unitConversion'
import { closestLoadout, describePlatesShort, plateSystem } from '../utils/plates'
import { useProfile } from '../../onboarding/hooks/useProfile'
import { Menu } from '../../../shared/components'
import { PlateDiagram } from './PlateDiagram'

/**
 * Columns shared by the sets header and every set row, so they line up:
 * set, previous (from 360px), weight, reps, RPE, check, options.
 */
// On phones every column but weight and reps is as slim as it can be, so the
// two fields stay wide enough for "142.5" at the 16px that stops iOS zooming in.
export const SET_ROW_COLUMNS =
  'grid items-center gap-1 sm:gap-2 sm:px-2 ' +
  'grid-cols-[1.25rem_1fr_1fr_2.5rem_2rem_1.75rem] ' +
  'min-[360px]:grid-cols-[1.25rem_3.25rem_1fr_1fr_2.5rem_2rem_1.75rem] ' +
  'sm:grid-cols-[2rem_6rem_1fr_1fr_3.5rem_2rem_1.75rem]'

const INPUT =
  'w-full rounded-md border border-line-strong bg-raised px-1 py-1.5 text-center font-mono text-base tabular-nums sm:py-1 sm:text-sm ' +
  'focus:border-accent focus:outline-none ' +
  // A done set reads as plain figures, not as greyed-out fields
  'disabled:cursor-default disabled:border-transparent disabled:bg-transparent disabled:placeholder-transparent ' +
  '[appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none'

interface SetRowProps {
  set: WorkoutSet
  previous: PreviousSetData | undefined
  /** a barbell lift: draw the plates for the weight under its field */
  showPlates?: boolean
  onUpdate: (setId: string, updates: Partial<WorkoutSet>) => void
  onDelete: (setId: string) => void
}

export function SetRow({ set, previous, showPlates = false, onUpdate, onDelete }: SetRowProps) {
  const { profile } = useProfile()
  const units = profile?.unitsPreference ?? 'metric'

  // Local string state for weight input — avoids kg↔lbs round-trip on every keystroke
  const [localWeight, setLocalWeight] = useState(() =>
    set.weight_kg != null ? String(displayWeight(set.weight_kg, units)) : '',
  )
  const [localReps, setLocalReps] = useState(() =>
    set.reps != null ? String(set.reps) : '',
  )
  const [localRpe, setLocalRpe] = useState(() =>
    set.rpe != null ? String(set.rpe) : '',
  )

  // Sync from parent when set changes externally (e.g. undo checkmark)
  useEffect(() => {
    setLocalWeight(
      set.weight_kg != null ? String(displayWeight(set.weight_kg, units)) : '',
    )
  }, [set.weight_kg, units])

  useEffect(() => {
    setLocalReps(set.reps != null ? String(set.reps) : '')
  }, [set.reps])

  useEffect(() => {
    setLocalRpe(set.rpe != null ? String(set.rpe) : '')
  }, [set.rpe])

  const hasPrevious = !!previous && previous.weight_kg != null && previous.reps != null
  // No spaces: the column is narrow on phones
  const prevDisplay = hasPrevious ? `${displayWeight(previous.weight_kg!, units)}×${previous.reps}` : '-'
  const prevClickable = hasPrevious && !set.completed

  // Use local values so checkmark enables immediately after typing (before blur)
  const canComplete = localWeight !== '' && localReps !== ''

  // Plates for the weight as typed, before it is saved
  const load = showPlates && localWeight !== '' ? closestLoadout(parseFloat(localWeight), plateSystem(units)) : null

  const handlePrevTap = useCallback(() => {
    if (!previous || previous.weight_kg == null || previous.reps == null) return
    setLocalWeight(String(displayWeight(previous.weight_kg, units)))
    setLocalReps(String(previous.reps))
    onUpdate(set.id, { weight_kg: previous.weight_kg, reps: previous.reps })
  }, [previous, units, set.id, onUpdate])

  const handleWeightBlur = useCallback(() => {
    if (localWeight === '') {
      onUpdate(set.id, { weight_kg: null })
      return
    }
    const num = parseFloat(localWeight)
    if (!isNaN(num)) {
      onUpdate(set.id, { weight_kg: inputToKg(num, units) })
    }
  }, [localWeight, set.id, onUpdate, units])

  const handleRepsBlur = useCallback(() => {
    if (localReps === '') {
      onUpdate(set.id, { reps: null })
      return
    }
    const num = parseInt(localReps, 10)
    if (!isNaN(num)) {
      onUpdate(set.id, { reps: num })
    }
  }, [localReps, set.id, onUpdate])

  const handleRpeBlur = useCallback(() => {
    if (localRpe === '') {
      onUpdate(set.id, { rpe: null })
      return
    }
    const num = parseFloat(localRpe)
    if (!isNaN(num) && num >= 1 && num <= 10) {
      onUpdate(set.id, { rpe: num })
    }
  }, [localRpe, set.id, onUpdate])

  const handleToggleComplete = useCallback(() => {
    if (!canComplete && !set.completed) return
    // If completing, sync weight/reps/rpe from local state first
    if (!set.completed) {
      const weightNum = parseFloat(localWeight)
      const repsNum = parseInt(localReps, 10)
      if (!isNaN(weightNum) && !isNaN(repsNum)) {
        const updates: Partial<WorkoutSet> = {
          weight_kg: inputToKg(weightNum, units),
          reps: repsNum,
          completed: true,
        }
        if (localRpe !== '') {
          const rpeNum = parseFloat(localRpe)
          if (!isNaN(rpeNum) && rpeNum >= 1 && rpeNum <= 10) {
            updates.rpe = rpeNum
          }
        }
        onUpdate(set.id, updates)
        return
      }
    }
    onUpdate(set.id, { completed: !set.completed })
  }, [set.id, set.completed, canComplete, localWeight, localReps, localRpe, onUpdate, units])

  const setLabel = set.set_type !== 'normal' ? set.set_type.charAt(0).toUpperCase() : String(set.set_number)
  const name = `Set ${set.set_number}${set.set_type !== 'normal' ? ` (${set.set_type})` : ''}`

  return (
    <div
      className={`${SET_ROW_COLUMNS} rounded-lg py-1.5 text-sm transition-colors ${
        set.completed ? 'bg-positive/10' : ''
      }`}
    >
      <div className="text-center font-mono tabular-nums text-fg-3" title={name}>
        {setLabel}
      </div>

      {/* Previous: tap to copy it into this set */}
      {prevClickable ? (
        <button
          type="button"
          onClick={handlePrevTap}
          aria-label={`${name}: use last time's ${prevDisplay}`}
          className="hidden truncate rounded-md py-1 text-center font-mono text-xs tabular-nums text-fg-2 underline decoration-line-strong decoration-dotted underline-offset-4 transition-colors hover:bg-raised-2 hover:text-fg min-[360px]:block"
        >
          {prevDisplay}
        </button>
      ) : (
        <div className="hidden truncate text-center font-mono text-xs tabular-nums text-fg-3 min-[360px]:block">
          {prevDisplay}
        </div>
      )}

      <div className="min-w-0">
        <input
          type="number"
          inputMode="decimal"
          placeholder={weightUnit(units)}
          aria-label={`${name} weight (${weightUnit(units)})`}
          value={localWeight}
          onChange={(e) => setLocalWeight(e.target.value)}
          onBlur={handleWeightBlur}
          disabled={set.completed}
          className={INPUT}
        />
      </div>

      <div>
        <input
          type="number"
          inputMode="numeric"
          placeholder="Reps"
          aria-label={`${name} reps`}
          value={localReps}
          onChange={(e) => setLocalReps(e.target.value)}
          onBlur={handleRepsBlur}
          disabled={set.completed}
          className={INPUT}
        />
      </div>

      <div>
        <input
          type="number"
          inputMode="decimal"
          step={0.5}
          placeholder="RPE"
          aria-label={`${name} RPE`}
          value={localRpe}
          onChange={(e) => setLocalRpe(e.target.value)}
          onBlur={handleRpeBlur}
          disabled={set.completed}
          className={INPUT}
        />
      </div>

      <button
        type="button"
        aria-label={set.completed ? `${name}: mark not done` : `${name}: mark done`}
        aria-pressed={set.completed}
        onClick={handleToggleComplete}
        disabled={!canComplete && !set.completed}
        className={`flex h-8 w-8 items-center justify-center rounded-md transition-colors ${
          set.completed
            ? 'bg-positive text-canvas'
            : canComplete
              ? 'bg-raised-2 text-fg hover:bg-line-strong'
              : 'cursor-not-allowed bg-raised text-fg-3'
        }`}
      >
        <Check className="h-4 w-4" strokeWidth={2} aria-hidden="true" />
      </button>

      <div>
        <Menu
          label={`Options for ${name.toLowerCase()}`}
          items={[{ label: 'Delete set', icon: Trash2, destructive: true, onSelect: () => onDelete(set.id) }]}
          triggerClassName="p-1.5 text-fg-3 hover:text-fg"
        />
      </div>

      {/* A barbell lift's plates, always in view: a second line under weight, reps, RPE and ✓.
          Kept even when empty, so every barbell row has the same height. */}
      {showPlates && (
        <div
          className={`col-start-2 col-end-6 flex h-4 min-w-0 items-center gap-2 min-[360px]:col-start-3 min-[360px]:col-end-7 ${
            set.completed ? 'opacity-60' : ''
          }`}
        >
          <PlateDiagram load={load} size="xs" className="shrink-0" />
          {load && (
            // The diagram already names the plates for screen readers
            <span aria-hidden="true" className="truncate font-mono text-[11px] tabular-nums text-fg-3">
              {describePlatesShort(load)}
              {!load.exact && ` → ${load.total}`}
            </span>
          )}
        </div>
      )}
    </div>
  )
}
