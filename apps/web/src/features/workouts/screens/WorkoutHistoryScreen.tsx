import { useState, useCallback, useRef } from 'react'
import { Link } from 'react-router-dom'
import { ChevronLeft } from 'lucide-react'
import { useWorkoutHistory } from '../hooks/useWorkoutHistory'
import { WorkoutHistoryList } from '../components/WorkoutHistoryList'
import { WorkoutFilterBar } from '../components/WorkoutFilterBar'
import { WorkoutDetailModal } from '../components/WorkoutDetailModal'
import { ActiveWorkoutModal } from '../components/ActiveWorkoutModal'
import { Loading, useConfirm } from '../../../shared/components'

export function WorkoutHistoryScreen() {
  const {
    workouts,
    isLoading,
    isLoadingMore,
    isFiltering,
    hasMore,
    error,
    filters,
    setFilters,
    activeFilterCount,
    loadMore,
    deleteWorkout,
  } = useWorkoutHistory()

  const [viewWorkoutId, setViewWorkoutId] = useState<string | null>(null)
  const [resumeWorkoutId, setResumeWorkoutId] = useState<string | null>(null)
  const [showActiveWorkout, setShowActiveWorkout] = useState(false)

  const handleViewWorkout = useCallback((workoutId: string) => {
    setViewWorkoutId(workoutId)
  }, [])

  const handleResumeWorkout = useCallback((workoutId: string) => {
    setResumeWorkoutId(workoutId)
    setShowActiveWorkout(true)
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

  // The active workout refreshes history, stats and routines itself when it closes
  const handleCloseWorkout = useCallback(() => {
    setShowActiveWorkout(false)
    setResumeWorkoutId(null)
  }, [])

  return (
    <div className="max-w-4xl mx-auto">
      <Link
        to="/dashboard/workouts"
        className="inline-flex items-center text-sm text-fg-2 hover:text-fg mb-4"
      >
        <ChevronLeft className="w-4 h-4 mr-1" />
        Back to workouts
      </Link>

      <h1 ref={headingRef} tabIndex={-1} className="text-3xl font-medium mb-6 focus:outline-none">Workout history</h1>

      <WorkoutFilterBar
        filters={filters}
        onFiltersChange={setFilters}
        activeFilterCount={activeFilterCount}
      />

      {error && (
        <div className="bg-negative/10 border border-negative/40 rounded-lg p-3 mb-4 text-sm text-negative">
          {error}
        </div>
      )}

      {isLoading ? (
        <Loading className="py-12" />
      ) : workouts.length === 0 ? (
        <p className="text-fg-2">
          {activeFilterCount > 0
            ? 'No workouts match your filters.'
            : 'No workouts logged yet.'}
        </p>
      ) : (
        <div className={`transition-opacity ${isFiltering ? 'opacity-50' : ''}`} aria-busy={isFiltering}>
          <WorkoutHistoryList
            workouts={workouts}
            isLoadingMore={isLoadingMore}
            hasMore={hasMore}
            onLoadMore={loadMore}
            onView={handleViewWorkout}
            onResume={handleResumeWorkout}
            onDelete={handleDeleteWorkout}
          />
        </div>
      )}

      {viewWorkoutId && (
        <WorkoutDetailModal
          workoutId={viewWorkoutId}
          onClose={() => setViewWorkoutId(null)}
        />
      )}

      {showActiveWorkout && (
        <ActiveWorkoutModal
          resumeWorkoutId={resumeWorkoutId}
          onComplete={handleCloseWorkout}
          onClose={handleCloseWorkout}
        />
      )}

      {confirmDialog}
    </div>
  )
}
