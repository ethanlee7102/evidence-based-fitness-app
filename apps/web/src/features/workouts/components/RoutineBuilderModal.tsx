import { useState, useReducer, useCallback, useId } from 'react'
import { Plus } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../auth/hooks/useAuth'
import { qk, useQueryScope } from '../../../shared/query'
import { createRoutine, updateRoutine } from '../services/workoutService'
import { ExerciseSearchModal } from './ExerciseSearchModal'
import { CreateExerciseForm } from './CreateExerciseForm'
import { RoutineExerciseRow } from './RoutineExerciseRow'
import { Button, ModalDialog, useConfirm } from '../../../shared/components'
import type { Routine, RoutineExerciseInput, RoutineSetInput, Exercise } from '../types'

interface RoutineBuilderModalProps {
  routine?: Routine | null
  onSave: () => void
  onClose: () => void
}

// --- State ---

interface BuilderState {
  name: string
  exercises: RoutineExerciseInput[]
  isSaving: boolean
  error: string | null
}

type BuilderAction =
  | { type: 'SET_NAME'; name: string }
  | { type: 'ADD_EXERCISE'; exercise: Exercise }
  | { type: 'REMOVE_EXERCISE'; index: number }
  | { type: 'MOVE_EXERCISE'; index: number; direction: 'up' | 'down' }
  | { type: 'UPDATE_EXERCISE'; index: number; updates: Partial<RoutineExerciseInput> }
  | { type: 'ADD_SET'; exerciseIndex: number }
  | { type: 'REMOVE_SET'; exerciseIndex: number; setIndex: number }
  | { type: 'UPDATE_SET'; exerciseIndex: number; setIndex: number; updates: Partial<RoutineSetInput> }
  | { type: 'SET_SAVING'; isSaving: boolean }
  | { type: 'SET_ERROR'; error: string | null }

function reindex(exercises: RoutineExerciseInput[]): RoutineExerciseInput[] {
  return exercises.map((ex, i) => ({
    ...ex,
    sort_order: i,
    sets: ex.sets.map((s, j) => ({ ...s, set_number: j + 1 })),
  }))
}

function builderReducer(state: BuilderState, action: BuilderAction): BuilderState {
  switch (action.type) {
    case 'SET_NAME':
      return { ...state, name: action.name }

    case 'ADD_EXERCISE': {
      const newExercise: RoutineExerciseInput = {
        exercise_id: action.exercise.id,
        exercise: action.exercise,
        sort_order: state.exercises.length,
        rest_timer_seconds: null,
        notes: null,
        sets: [{ set_number: 1, target_reps: null, set_type: 'normal' }],
      }
      return { ...state, exercises: [...state.exercises, newExercise] }
    }

    case 'REMOVE_EXERCISE': {
      const updated = [...state.exercises]
      updated.splice(action.index, 1)
      return { ...state, exercises: reindex(updated) }
    }

    case 'MOVE_EXERCISE': {
      const arr = [...state.exercises]
      const from = action.index
      const to = action.direction === 'up' ? from - 1 : from + 1
      if (to < 0 || to >= arr.length) return state
      ;[arr[from], arr[to]] = [arr[to], arr[from]]
      return { ...state, exercises: reindex(arr) }
    }

    case 'UPDATE_EXERCISE': {
      const exercises = [...state.exercises]
      exercises[action.index] = { ...exercises[action.index], ...action.updates }
      return { ...state, exercises }
    }

    case 'ADD_SET': {
      const exercises = [...state.exercises]
      const ex = { ...exercises[action.exerciseIndex] }
      ex.sets = [
        ...ex.sets,
        {
          set_number: ex.sets.length + 1,
          target_reps: ex.sets.length > 0 ? ex.sets[ex.sets.length - 1].target_reps : null,
          set_type: 'normal' as const,
        },
      ]
      exercises[action.exerciseIndex] = ex
      return { ...state, exercises }
    }

    case 'REMOVE_SET': {
      const exercises = [...state.exercises]
      const ex = { ...exercises[action.exerciseIndex] }
      const sets = [...ex.sets]
      sets.splice(action.setIndex, 1)
      ex.sets = sets.map((s, i) => ({ ...s, set_number: i + 1 }))
      exercises[action.exerciseIndex] = ex
      return { ...state, exercises }
    }

    case 'UPDATE_SET': {
      const exercises = [...state.exercises]
      const ex = { ...exercises[action.exerciseIndex] }
      const sets = [...ex.sets]
      sets[action.setIndex] = { ...sets[action.setIndex], ...action.updates }
      ex.sets = sets
      exercises[action.exerciseIndex] = ex
      return { ...state, exercises }
    }

    case 'SET_SAVING':
      return { ...state, isSaving: action.isSaving }

    case 'SET_ERROR':
      return { ...state, error: action.error }

    default:
      return state
  }
}

function buildInitialState(routine?: Routine | null): BuilderState {
  if (routine) {
    return {
      name: routine.name,
      exercises: routine.exercises.map((re) => ({
        exercise_id: re.exercise_id,
        exercise: re.exercise,
        sort_order: re.sort_order,
        rest_timer_seconds: re.rest_timer_seconds,
        notes: re.notes,
        sets: re.sets.map((s) => ({
          set_number: s.set_number,
          target_reps: s.target_reps,
          set_type: s.set_type,
        })),
      })),
      isSaving: false,
      error: null,
    }
  }

  return { name: '', exercises: [], isSaving: false, error: null }
}

/** What a save would send: compared to tell real edits from undone ones */
function snapshot(state: BuilderState): string {
  return JSON.stringify({
    name: state.name.trim(),
    exercises: state.exercises.map(({ exercise_id, rest_timer_seconds, notes, sets }) => ({
      exercise_id,
      rest_timer_seconds,
      notes,
      sets,
    })),
  })
}

export function RoutineBuilderModal({ routine, onSave, onClose }: RoutineBuilderModalProps) {
  const { session: authSession } = useAuth()
  const token = authSession?.access_token
  const client = useQueryClient()
  const { uid } = useQueryScope()

  const [state, dispatch] = useReducer(builderReducer, routine, buildInitialState)
  const [showExerciseSearch, setShowExerciseSearch] = useState(false)
  const [showCreateExercise, setShowCreateExercise] = useState(false)

  const isEditing = !!routine
  const titleId = useId()
  const { confirm, dialog: confirmDialog } = useConfirm()
  // Compared by content, so adding then removing an exercise is not a change
  const [initial] = useState(() => snapshot(state))
  const isDirty = snapshot(state) !== initial

  // Cancel, Escape and the close button all come here: only ask when there is something to lose
  const handleClose = useCallback(async () => {
    if (state.isSaving) return
    if (isDirty) {
      const ok = await confirm({
        title: 'Discard changes?',
        body: isEditing ? 'Your edits to this routine are not saved.' : 'This routine is not saved yet.',
        confirmLabel: 'Discard',
        destructive: true,
      })
      if (!ok) return
    }
    onClose()
  }, [confirm, isDirty, isEditing, onClose, state.isSaving])

  const handleSave = useCallback(async () => {
    if (!token) return
    if (!state.name.trim()) {
      dispatch({ type: 'SET_ERROR', error: 'Routine name is required' })
      return
    }
    if (state.exercises.length === 0) {
      dispatch({ type: 'SET_ERROR', error: 'Add at least one exercise' })
      return
    }

    dispatch({ type: 'SET_SAVING', isSaving: true })
    dispatch({ type: 'SET_ERROR', error: null })

    try {
      const payload = {
        name: state.name.trim(),
        exercises: state.exercises.map((ex) => ({
          exercise_id: ex.exercise_id,
          sort_order: ex.sort_order,
          rest_timer_seconds: ex.rest_timer_seconds,
          notes: ex.notes,
          sets: ex.sets,
        })),
      }

      if (isEditing && routine) {
        await updateRoutine(token, routine.id, payload)
      } else {
        await createRoutine(token, payload)
      }
      void client.invalidateQueries({ queryKey: qk.routines.all(uid) })

      onSave()
    } catch (e) {
      dispatch({
        type: 'SET_ERROR',
        error: e instanceof Error ? e.message : 'Failed to save routine',
      })
    } finally {
      dispatch({ type: 'SET_SAVING', isSaving: false })
    }
  }, [token, state.name, state.exercises, isEditing, routine, onSave, client, uid])

  const handleAddExercise = useCallback((exercise: Exercise) => {
    dispatch({ type: 'ADD_EXERCISE', exercise })
  }, [])

  return (
    <ModalDialog labelledBy={titleId} onClose={handleClose} variant="fullscreen" dismissible={!state.isSaving}>
      <div className="flex h-full flex-col">
        {/* Header */}
        <div className="border-b border-line">
          <div className="mx-auto flex w-full max-w-2xl items-center justify-between gap-3 px-4 py-3">
            <Button variant="ghost" onClick={handleClose} disabled={state.isSaving} size="sm" className="-ml-3 h-9">
              Cancel
            </Button>
            <h2 id={titleId} className="font-medium">
              {isEditing ? 'Edit routine' : 'New routine'}
            </h2>
            <Button size="sm" onClick={handleSave} disabled={state.isSaving} className="h-9">
              {state.isSaving ? 'Saving…' : 'Save'}
            </Button>
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-2xl p-4">
            {state.error && (
              <p role="alert" className="mb-4 rounded-lg border border-negative/40 bg-negative/10 p-3 text-sm text-negative">
                {state.error}
              </p>
            )}

            <label htmlFor={`${titleId}-name`} className="sr-only">
              Routine name
            </label>
            <input
              id={`${titleId}-name`}
              type="text"
              value={state.name}
              onChange={(e) => dispatch({ type: 'SET_NAME', name: e.target.value })}
              placeholder="Routine name, e.g. Push day"
              maxLength={100}
              data-autofocus={!isEditing || undefined}
              className="mb-4 w-full rounded-lg border border-line bg-raised px-4 py-3 text-lg font-medium placeholder-fg-3 focus:border-accent focus:outline-none"
            />

            <div className="mb-4 space-y-3">
              {state.exercises.map((ex, i) => (
                <RoutineExerciseRow
                  key={`${ex.exercise_id}-${i}`}
                  exercise={ex}
                  index={i}
                  total={state.exercises.length}
                  onRemove={() => dispatch({ type: 'REMOVE_EXERCISE', index: i })}
                  onMoveUp={() => dispatch({ type: 'MOVE_EXERCISE', index: i, direction: 'up' })}
                  onMoveDown={() => dispatch({ type: 'MOVE_EXERCISE', index: i, direction: 'down' })}
                  onUpdateExercise={(updates) => dispatch({ type: 'UPDATE_EXERCISE', index: i, updates })}
                  onAddSet={() => dispatch({ type: 'ADD_SET', exerciseIndex: i })}
                  onRemoveSet={(setIndex) => dispatch({ type: 'REMOVE_SET', exerciseIndex: i, setIndex })}
                  onUpdateSet={(setIndex, updates) =>
                    dispatch({ type: 'UPDATE_SET', exerciseIndex: i, setIndex, updates })
                  }
                />
              ))}
            </div>

            <button
              type="button"
              onClick={() => setShowExerciseSearch(true)}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-line-strong py-3 text-sm font-medium text-fg-2 transition-colors hover:border-accent hover:text-accent-text-hover"
            >
              <Plus className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
              Add exercise
            </button>
          </div>
        </div>
      </div>

      {showExerciseSearch && (
        <ExerciseSearchModal
          onSelect={handleAddExercise}
          onClose={() => setShowExerciseSearch(false)}
          onCreateCustom={() => {
            setShowExerciseSearch(false)
            setShowCreateExercise(true)
          }}
        />
      )}

      {showCreateExercise && (
        <CreateExerciseForm
          onCreated={(exercise) => {
            handleAddExercise(exercise)
            setShowCreateExercise(false)
          }}
          onClose={() => setShowCreateExercise(false)}
        />
      )}

      {confirmDialog}
    </ModalDialog>
  )
}
