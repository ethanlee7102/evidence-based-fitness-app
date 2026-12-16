import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useExerciseSearch } from '../hooks/useExerciseSearch'
import { ExerciseDetailModal } from '../components/ExerciseDetailModal'
import { ExerciseFilters } from '../components/ExerciseFilters'
import { ExerciseListItem } from '../components/ExerciseListItem'
import { Loading } from '../../../shared/components'

export function ExerciseLibraryScreen() {
  const {
    query, setQuery,
    equipment, setEquipment,
    muscleCategory, setMuscleCategory,
    results,
    recentExercises,
    isLoading,
    hasActiveFilters,
  } = useExerciseSearch()

  const [selectedExerciseId, setSelectedExerciseId] = useState<string | null>(null)
  const showRecent = !hasActiveFilters && recentExercises.length > 0 && !isLoading

  return (
    <div className="max-w-4xl mx-auto">
      <Link
        to="/dashboard/workouts"
        className="inline-flex items-center text-sm text-fg-2 hover:text-fg mb-4"
      >
        <ChevronLeft className="w-4 h-4 mr-1" strokeWidth={1.5} aria-hidden="true" />
        Back to workouts
      </Link>

      <h1 className="text-3xl font-medium mb-6">Exercise library</h1>

      <div className="mb-6">
        <ExerciseFilters
          query={query}
          onQueryChange={setQuery}
          muscleCategory={muscleCategory}
          onMuscleCategoryChange={setMuscleCategory}
          equipment={equipment}
          onEquipmentChange={setEquipment}
        />
      </div>

      {showRecent && (
        <section className="mb-4 border-b border-line pb-3">
          <h2 className="mb-2 text-xs font-medium text-fg-3">Recent</h2>
          <ul className="space-y-1">
            {recentExercises.slice(0, 5).map((exercise) => (
              <li key={`recent-${exercise.id}`}>
                <ExerciseListItem
                  exercise={exercise}
                  icon={ChevronRight}
                  actionLabel="Open"
                  onClick={() => setSelectedExerciseId(exercise.id)}
                />
              </li>
            ))}
          </ul>
        </section>
      )}

      {showRecent && <h2 className="mb-2 text-xs font-medium text-fg-3">All exercises</h2>}

      {isLoading ? (
        <Loading size="sm" className="py-12" />
      ) : results.length === 0 ? (
        <p className="py-12 text-center text-fg-3">No exercises found</p>
      ) : (
        <ul className="space-y-1">
          {results.map((exercise) => (
            <li key={exercise.id}>
              <ExerciseListItem
                exercise={exercise}
                icon={ChevronRight}
                actionLabel="Open"
                onClick={() => setSelectedExerciseId(exercise.id)}
              />
            </li>
          ))}
        </ul>
      )}

      {selectedExerciseId && (
        <ExerciseDetailModal
          exerciseId={selectedExerciseId}
          onClose={() => setSelectedExerciseId(null)}
        />
      )}
    </div>
  )
}
