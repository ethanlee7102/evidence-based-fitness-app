import { useState, useCallback, useRef } from 'react'
import { Link } from 'react-router-dom'
import { BookOpen, ChevronRight, ClipboardList } from 'lucide-react'
import { Button, Loading, useConfirm } from '../../../shared/components'
import { useAuth } from '../../auth/hooks/useAuth'
import { useWorkoutHistory } from '../hooks/useWorkoutHistory'
import { WorkoutHistoryList } from '../components/WorkoutHistoryList'
import { ActiveWorkoutModal } from '../components/ActiveWorkoutModal'
import { WorkoutDetailModal } from '../components/WorkoutDetailModal'
import { StartWorkoutChoiceModal } from '../components/StartWorkoutChoiceModal'
import { useRoutines } from '../hooks/useRoutines'
import { startWorkoutFromRoutine } from '../services/workoutService'

const RECENT_LIMIT = 3

export function WorkoutsScreen() {
  const { session: authSession } = useAuth()
  const token = authSession?.access_token

  const {
    workouts,
    isLoading,
    error,
    deleteWorkout,
  } = useWorkoutHistory()

  const [showActiveWorkout, setShowActiveWorkout] = useState(false)
  const [resumeWorkoutId, setResumeWorkoutId] = useState<string | null>(null)
  const [viewWorkoutId, setViewWorkoutId] = useState<string | null>(null)
  const [showStartChoice, setShowStartChoice] = useState(false)
  const [isStartingFromRoutine, setIsStartingFromRoutine] = useState(false)

  // Routines for the start-workout choice (shared cache with the routines screen)
  const { routines } = useRoutines()

  const handleStartWorkout = useCallback(() => {
    if (routines.length > 0) {
      setShowStartChoice(true)
    } else {
      setResumeWorkoutId(null)
      setShowActiveWorkout(true)
    }
  }, [routines.length])

  const handleStartEmpty = useCallback(() => {
    setShowStartChoice(false)
    setResumeWorkoutId(null)
    setShowActiveWorkout(true)
  }, [])

  const handleStartFromRoutine = useCallback(async (routineId: string) => {
    if (!token) return
    try {
      setIsStartingFromRoutine(true)
      const workout = await startWorkoutFromRoutine(token, routineId)
      setShowStartChoice(false)
      setResumeWorkoutId(workout.id)
      setShowActiveWorkout(true)
    } catch (e) {
      console.error('Failed to start workout from routine:', e)
    } finally {
      setIsStartingFromRoutine(false)
    }
  }, [token])

  const handleResumeWorkout = useCallback((workoutId: string) => {
    setResumeWorkoutId(workoutId)
    setShowActiveWorkout(true)
  }, [])

  const handleWorkoutComplete = useCallback(() => {
    setShowActiveWorkout(false)
    setResumeWorkoutId(null)
    // The active workout refreshes history, stats and routines itself when it closes
  }, [])

  const handleCloseWorkout = useCallback(() => {
    setShowActiveWorkout(false)
    setResumeWorkoutId(null)
  }, [])

  const handleViewWorkout = useCallback((workoutId: string) => {
    setViewWorkoutId(workoutId)
  }, [])

  const { confirm, dialog: confirmDialog } = useConfirm()
  const headingRef = useRef<HTMLHeadingElement>(null)
  const handleDeleteWorkout = useCallback(
    async (workoutId: string) => {
      const ok = await confirm({
        title: 'Delete this workout?',
        body: 'Its sets leave your history and stats. This cannot be undone.',
        confirmLabel: 'Delete workout',
        destructive: true,
      })
      if (!ok) return
      deleteWorkout(workoutId)
      // The deleted card took the focused button with it: land on the page heading
      requestAnimationFrame(() => headingRef.current?.focus())
    },
    [confirm, deleteWorkout],
  )

  if (isLoading) {
    return (
      <div className="max-w-4xl mx-auto">
        <h1 className="text-3xl font-medium mb-1">Workouts</h1>
        <p className="text-fg-2 mb-6">Log and view your workout history</p>
        <Loading className="py-12" />
      </div>
    )
  }

  return (
    <div className="max-w-4xl mx-auto">
      <div className="flex items-center justify-between gap-4 mb-6">
        <div className="min-w-0">
          <h1 ref={headingRef} tabIndex={-1} className="text-3xl font-medium mb-1 focus:outline-none">Workouts</h1>
          <p className="text-fg-2">Log and view your workout history</p>
        </div>
        <Button size="lg" onClick={handleStartWorkout} className="flex-shrink-0 whitespace-nowrap">
          Start workout
        </Button>
      </div>

      {error && (
        <div className="bg-negative/10 border border-negative/40 rounded-lg p-3 mb-4 text-sm text-negative">
          {error}
        </div>
      )}

      {/* Empty state */}
      {workouts.length === 0 && (
        <div className="bg-surface border border-line rounded-xl p-8 text-center">
          <h2 className="text-xl font-medium mb-2">No workouts yet</h2>
          <p className="text-fg-2 mb-6">
            Log a session and your sets, volume and top lifts show up here.
          </p>
          <Button size="lg" onClick={handleStartWorkout}>
            Log your first workout
          </Button>
        </div>
      )}

      {/* Recent workouts (top 3) */}
      <WorkoutHistoryList
        workouts={workouts.slice(0, RECENT_LIMIT)}
        title="Recent workouts"
        isLoadingMore={false}
        hasMore={false}
        onLoadMore={() => {}}
        onView={handleViewWorkout}
        onResume={handleResumeWorkout}
        onDelete={handleDeleteWorkout}
      />

      {workouts.length > RECENT_LIMIT && (
        <div className="text-center pt-3">
          <Link
            to="/dashboard/workouts/history"
            className="text-sm text-accent-text hover:text-accent-text-hover font-medium"
          >
            See all history
          </Link>
        </div>
      )}

      {/* Library and routines */}
      <nav aria-label="Workout tools" className="mt-8 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <QuickLink
          to="/dashboard/workouts/exercises"
          icon={BookOpen}
          title="Exercise library"
          note="Browse exercises and your stats for each"
        />
        <QuickLink
          to="/dashboard/workouts/routines"
          icon={ClipboardList}
          title="Routines"
          note="Workout templates you can start from"
        />
      </nav>

      {/* Start workout choice modal */}
      {showStartChoice && (
        <StartWorkoutChoiceModal
          routines={routines}
          isStarting={isStartingFromRoutine}
          onStartEmpty={handleStartEmpty}
          onStartFromRoutine={handleStartFromRoutine}
          onClose={() => setShowStartChoice(false)}
        />
      )}

      {/* Active workout modal */}
      {showActiveWorkout && (
        <ActiveWorkoutModal
          resumeWorkoutId={resumeWorkoutId}
          onComplete={handleWorkoutComplete}
          onClose={handleCloseWorkout}
        />
      )}

      {/* Workout detail modal */}
      {viewWorkoutId && (
        <WorkoutDetailModal
          workoutId={viewWorkoutId}
          onClose={() => setViewWorkoutId(null)}
        />
      )}

      {confirmDialog}
    </div>
  )
}

interface QuickLinkProps {
  to: string
  icon: typeof BookOpen
  title: string
  note: string
}

function QuickLink({ to, icon: Icon, title, note }: QuickLinkProps) {
  return (
    <Link
      to={to}
      className="group flex items-center gap-3 rounded-xl border border-line bg-surface p-4 transition-colors hover:border-line-strong hover:bg-raised"
    >
      <Icon className="h-[18px] w-[18px] shrink-0 text-fg-2" strokeWidth={1.5} aria-hidden="true" />
      <span className="min-w-0 flex-1">
        <span className="block font-medium">{title}</span>
        <span className="block truncate text-sm text-fg-3">{note}</span>
      </span>
      <ChevronRight className="h-4 w-4 shrink-0 text-fg-3 transition-colors group-hover:text-fg-2" strokeWidth={1.5} aria-hidden="true" />
    </Link>
  )
}
