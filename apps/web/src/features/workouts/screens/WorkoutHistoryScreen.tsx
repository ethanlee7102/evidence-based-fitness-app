import { useState, useCallback } from 'react'
import { Link } from 'react-router-dom'
import { ChevronLeft } from 'lucide-react'
import { useWorkoutHistory } from '../hooks/useWorkoutHistory'
import { WorkoutHistoryList } from '../components/WorkoutHistoryList'
import { WorkoutFilterBar } from '../components/WorkoutFilterBar'
import { WorkoutDetailModal } from '../components/WorkoutDetailModal'
import { ActiveWorkoutModal } from '../components/ActiveWorkoutModal'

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

  const handleDeleteWorkout = useCallback(
    (workoutId: string) => {
      if (window.confirm('Delete this workout? This cannot be undone.')) {
        deleteWorkout(workoutId)
      }
    },
    [deleteWorkout],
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
        Back to Workouts
      </Link>

      <h1 className="text-3xl font-medium mb-6">Workout History</h1>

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
        <div className="flex items-center justify-center py-12">
          <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-accent" />
        </div>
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
    </div>
  )
}
