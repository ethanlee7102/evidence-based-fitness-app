import { useState, useCallback, useId, useRef } from 'react'
import { Plus, X } from 'lucide-react'
import { useActiveWorkout } from '../hooks/useActiveWorkout'
import { WorkoutTimer } from './WorkoutTimer'
import { ExerciseCard } from './ExerciseCard'
import { SET_ROW_COLUMNS } from './SetRow'
import { ExerciseSearchModal } from './ExerciseSearchModal'
import { WorkoutSummaryModal } from './WorkoutSummaryModal'
import { CreateExerciseForm } from './CreateExerciseForm'
import { RestTimerBar } from './RestTimerBar'
import { Button, Loading, ModalDialog } from '../../../shared/components'
import type { WorkoutSet } from '../types'

/** Seconds already logged on a paused workout, so its timer carries on where it stopped */
const ELAPSED_KEY_PREFIX = 'lt_workout_elapsed_'
/** The key before the rebrand: still read, so workouts paused then keep their time */
const OLD_ELAPSED_KEY_PREFIX = 'flame_workout_elapsed_'

function readElapsed(workoutId: string): number {
  const saved =
    localStorage.getItem(`${ELAPSED_KEY_PREFIX}${workoutId}`) ??
    localStorage.getItem(`${OLD_ELAPSED_KEY_PREFIX}${workoutId}`)
  const n = saved ? parseInt(saved, 10) : 0
  return Number.isFinite(n) && n > 0 ? n : 0
}

function clearElapsed(workoutId: string) {
  localStorage.removeItem(`${ELAPSED_KEY_PREFIX}${workoutId}`)
  localStorage.removeItem(`${OLD_ELAPSED_KEY_PREFIX}${workoutId}`)
}

interface ActiveWorkoutModalProps {
  resumeWorkoutId: string | null
  onComplete: () => void
  onClose: () => void
}

export function ActiveWorkoutModal({
  resumeWorkoutId,
  onComplete,
  onClose,
}: ActiveWorkoutModalProps) {
  const {
    workout,
    previousSets,
    isLoading,
    isSaving,
    error,
    addExercise,
    removeExercise,
    reorderExercises,
    addSetToExercise,
    updateSetLocal,
    deleteSet,
    finishWorkout,
    updateExercise,
    clearError,
  } = useActiveWorkout(resumeWorkoutId)

  // Restore saved elapsed time for resumed workouts (pauses timer across close/resume)
  const [initialElapsed] = useState(() => (resumeWorkoutId ? readElapsed(resumeWorkoutId) : 0))
  const titleId = useId()
  const elapsedRef = useRef(initialElapsed)

  const [showExerciseSearch, setShowExerciseSearch] = useState(false)
  const [showSummary, setShowSummary] = useState(false)
  const [showCreateExercise, setShowCreateExercise] = useState(false)
  // `id` changes with every completed set, so two sets of one exercise in a row restart the timer
  const [restTimer, setRestTimer] = useState<{ id: number; exerciseName: string; durationSeconds: number } | null>(null)
  const addExerciseRef = useRef<HTMLButtonElement>(null)

  // The removed card took the focused menu button with it: keep keyboard users in place
  const handleRemoveExercise = useCallback(
    (workoutExerciseId: string) => {
      removeExercise(workoutExerciseId)
      requestAnimationFrame(() => addExerciseRef.current?.focus())
    },
    [removeExercise],
  )

  // Only a failed finish shows on the finish screen; other errors stay in the workout's banner
  const [finishError, setFinishError] = useState<string | null>(null)

  const handleFinish = useCallback(async () => {
    setFinishError(null)
    setShowSummary(true)
  }, [])

  const handleConfirmFinish = useCallback(
    async (data: Parameters<typeof finishWorkout>[0]) => {
      setFinishError(null)
      const result = await finishWorkout({
        ...data,
        duration_seconds: elapsedRef.current,
      })
      if (result) {
        clearElapsed(result.id)
        onComplete()
      } else {
        setFinishError("Couldn't finish the workout. Check your connection and try again.")
      }
    },
    [finishWorkout, onComplete],
  )

  // No confirm: closing loses nothing. The workout stays in progress, resumable from
  // the history list, and its timer picks up from here.
  const handleClose = useCallback(() => {
    // A weight or reps typed but not yet saved saves on blur: blur first, or Escape drops it
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
    if (workout) {
      localStorage.setItem(`${ELAPSED_KEY_PREFIX}${workout.id}`, String(elapsedRef.current))
      localStorage.removeItem(`${OLD_ELAPSED_KEY_PREFIX}${workout.id}`)
    }
    onClose()
  }, [onClose, workout])

  // Wrapper that auto-starts rest timer on set completion
  const handleUpdateSet = useCallback(
    (setId: string, updates: Partial<WorkoutSet>) => {
      updateSetLocal(setId, updates)

      if (updates.completed && workout) {
        for (const we of workout.exercises) {
          if (we.sets.some((s) => s.id === setId) && we.rest_timer_seconds) {
            setRestTimer({
              id: Date.now(),
              exerciseName: we.exercise.name,
              durationSeconds: we.rest_timer_seconds,
            })
            break
          }
        }
      }
    },
    [updateSetLocal, workout],
  )

  return (
    // One dialog through loading, error and logging. Escape closes it (nothing is lost);
    // the pop-ups below are dialogs of their own and stack on top of it.
    // Not while a new workout is being created: closing then would leave an empty
    // "in progress" workout behind that the lifter never saw. Resuming creates nothing.
    <ModalDialog
      labelledBy={titleId}
      onClose={handleClose}
      variant="fullscreen"
      dismissible={!(isLoading && !resumeWorkoutId)}
    >
      <h2 id={titleId} className="sr-only">
        Workout in progress
      </h2>
      {isLoading ? (
        <Loading className="h-full" />
      ) : !workout ? (
        <div className="flex h-full flex-col items-center justify-center gap-4 p-4 text-center">
          <p role="alert" className="text-negative">
            {error || 'Failed to start workout'}
          </p>
          <Button onClick={onClose}>Go back</Button>
        </div>
      ) : (
        <div className="flex h-full flex-col">
          {/* Top bar */}
          <div className="border-b border-line">
            <div className="mx-auto flex w-full max-w-2xl items-center justify-between gap-3 px-4 py-3">
              <Button variant="ghost" size="sm" onClick={handleClose} className="-ml-3 h-9">
                Close
              </Button>

              <WorkoutTimer
                startedAt={workout.started_at}
                initialElapsed={initialElapsed}
                elapsedRef={elapsedRef}
              />

              <Button size="sm" onClick={handleFinish} className="h-9">
                Finish
              </Button>
            </div>
          </div>

          {/* Error banner */}
          {error && (
            <div
              role="alert"
              className="mx-4 mt-2 flex items-center justify-between gap-2 rounded-lg border border-negative/40 bg-negative/10 p-2 text-sm text-negative"
            >
              <span>{error}</span>
              <button
                type="button"
                onClick={clearError}
                aria-label="Dismiss error"
                className="rounded-md p-1 text-negative transition-colors hover:text-fg"
              >
                <X className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
              </button>
            </div>
          )}

          {/* Exercise list */}
          <div className="flex-1 overflow-y-auto">
            <div className={`mx-auto w-full max-w-2xl space-y-3 p-4 ${restTimer ? 'pb-28' : ''}`}>
              {workout.exercises.length === 0 ? (
                <p className="py-12 text-center text-fg-3">No exercises yet. Add one to start logging sets.</p>
              ) : (
                workout.exercises.map((we, idx) =>
                  we.id.startsWith('pending-') ? (
                    // Placeholder while the exercise is being added: the real card's shape
                    <div
                      key={we.id}
                      aria-hidden="true"
                      className="animate-pulse rounded-xl border border-line bg-surface p-3"
                    >
                      <div className="h-5 w-40 rounded-md bg-raised-2" />
                      <div className="mt-1 h-4 w-24 rounded-md bg-raised" />
                      <div className={`${SET_ROW_COLUMNS} mt-4 py-1.5`}>
                        <div className="h-7 rounded-md bg-raised" />
                        <div className="hidden h-7 rounded-md bg-raised min-[360px]:block" />
                        <div className="h-7 rounded-md bg-raised" />
                        <div className="h-7 rounded-md bg-raised" />
                        <div className="h-7 rounded-md bg-raised" />
                        <div className="h-8 rounded-md bg-raised" />
                        <div />
                      </div>
                      <div className="mt-2 h-9 rounded-lg bg-raised" />
                    </div>
                  ) : (
                    <ExerciseCard
                      key={we.id}
                      workoutExercise={we}
                      previousSets={previousSets[we.exercise_id] || []}
                      onAddSet={addSetToExercise}
                      onUpdateSet={handleUpdateSet}
                      onDeleteSet={deleteSet}
                      onRemoveExercise={handleRemoveExercise}
                      onReorder={reorderExercises}
                      onUpdateExercise={updateExercise}
                      isFirst={idx === 0}
                      isLast={idx === workout.exercises.length - 1}
                    />
                  ),
                )
              )}

              {/* Add exercise button */}
              <button
                type="button"
                ref={addExerciseRef}
                onClick={() => setShowExerciseSearch(true)}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-line-strong py-3 text-sm font-medium text-fg-2 transition-colors hover:border-accent hover:text-accent-text-hover"
              >
                <Plus className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                Add exercise
              </button>
            </div>
          </div>

          {/* Inside the dialog: anything outside it is inert while it is open */}
          {restTimer && (
            <RestTimerBar
              key={restTimer.id}
              exerciseName={restTimer.exerciseName}
              durationSeconds={restTimer.durationSeconds}
              onSkip={() => setRestTimer(null)}
              onComplete={() => setRestTimer(null)}
            />
          )}
        </div>
      )}

      {/* Exercise search modal */}
      {showExerciseSearch && (
        <ExerciseSearchModal
          onSelect={addExercise}
          onClose={() => setShowExerciseSearch(false)}
          onCreateCustom={() => {
            setShowExerciseSearch(false)
            setShowCreateExercise(true)
          }}
        />
      )}

      {/* Create custom exercise */}
      {showCreateExercise && (
        <CreateExerciseForm
          onCreated={(exercise) => {
            addExercise(exercise)
            setShowCreateExercise(false)
          }}
          onClose={() => setShowCreateExercise(false)}
        />
      )}

      {/* Summary/finish modal */}
      {showSummary && workout && (
        <WorkoutSummaryModal
          workout={workout}
          elapsed={elapsedRef.current}
          onFinish={handleConfirmFinish}
          onCancel={() => setShowSummary(false)}
          isSaving={isSaving}
          error={finishError}
        />
      )}
    </ModalDialog>
  )
}
