import { useCallback, useEffect, useRef } from 'react'
import { useExerciseSearch } from '../hooks/useExerciseSearch'
import { MUSCLE_CATEGORIES, EQUIPMENT_OPTIONS } from '../types'

interface ExerciseSearchModalProps {
  onSelect: (exercise: Exercise) => void
  onClose: () => void
  onCreateCustom: () => void
}

import type { Exercise } from '../types'

export function ExerciseSearchModal({
  onSelect,
  onClose,
  onCreateCustom,
}: ExerciseSearchModalProps) {
  const {
    query, setQuery,
    equipment, setEquipment,
    muscleCategory, setMuscleCategory,
    results,
    recentExercises,
    isLoading,
    hasActiveFilters,
  } = useExerciseSearch()

  const inputRef = useRef<HTMLInputElement>(null)

  // Focus search input on mount
  useEffect(() => {
    inputRef.current?.focus()
  }, [])

  const handleSelect = useCallback(
    (exercise: Exercise) => {
      onSelect(exercise)
      onClose()
    },
    [onSelect, onClose],
  )

  return (
    <div className="fixed inset-0 z-[60] bg-canvas/95 flex justify-center">
      <div className="flex flex-col w-full max-w-2xl">
      {/* Header */}
      <div className="flex items-center justify-between p-4 border-b border-line">
        <h2 className="text-lg font-semibold">Add Exercise</h2>
        <button
          type="button"
          onClick={onClose}
          className="text-fg-2 hover:text-fg p-1"
        >
          <svg xmlns="http://www.w3.org/2000/svg" className="h-6 w-6" viewBox="0 0 20 20" fill="currentColor">
            <path fillRule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clipRule="evenodd" />
          </svg>
        </button>
      </div>

      {/* Search bar */}
      <div className="p-4 space-y-3">
        <input
          ref={inputRef}
          type="text"
          placeholder="Search exercises..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          className="w-full bg-raised border border-line rounded-lg px-4 py-2.5 text-sm
            placeholder-fg-3 focus:outline-none focus:border-accent"
        />

        {/* Filters */}
        <div className="flex gap-2">
          <select
            value={muscleCategory}
            onChange={(e) => setMuscleCategory(e.target.value)}
            className="flex-1 bg-raised border border-line rounded-lg px-3 py-1.5 text-sm text-fg-2"
          >
            <option value="">All Muscles</option>
            {MUSCLE_CATEGORIES.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <select
            value={equipment}
            onChange={(e) => setEquipment(e.target.value)}
            className="flex-1 bg-raised border border-line rounded-lg px-3 py-1.5 text-sm text-fg-2"
          >
            <option value="">All Equipment</option>
            {EQUIPMENT_OPTIONS.map((eq) => (
              <option key={eq} value={eq}>
                {eq.charAt(0).toUpperCase() + eq.slice(1)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Results */}
      <div className="flex-1 overflow-y-auto px-4 pb-4 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-track]:bg-transparent [&::-webkit-scrollbar-thumb]:bg-raised-2 [&::-webkit-scrollbar-thumb]:rounded-full">
        {/* Recent exercises — shown when no search/filters active */}
        {!hasActiveFilters && recentExercises.length > 0 && !isLoading && (
          <div className="mb-4">
            <h3 className="text-xs font-medium text-fg-3 mb-2">Recent</h3>
            <div className="space-y-1">
              {recentExercises.map((exercise) => {
                const primaryMuscles = exercise.muscles
                  ?.filter(
                    (m) =>
                      m.activation_level === 'maximum' ||
                      m.activation_level === 'high',
                  )
                  .map((m) => m.muscle_group_name)
                  .slice(0, 3)

                return (
                  <button
                    key={`recent-${exercise.id}`}
                    type="button"
                    onClick={() => handleSelect(exercise)}
                    className="w-full text-left p-3 rounded-lg hover:bg-raised transition-colors"
                  >
                    <div className="flex items-center justify-between">
                      <div>
                        <p className="font-medium text-sm">{exercise.name}</p>
                        <div className="flex items-center gap-2 text-xs text-fg-3">
                          {exercise.equipment && (
                            <span className="capitalize">{exercise.equipment}</span>
                          )}
                          {primaryMuscles && primaryMuscles.length > 0 && (
                            <span>{primaryMuscles.join(', ')}</span>
                          )}
                        </div>
                      </div>
                      <svg
                        xmlns="http://www.w3.org/2000/svg"
                        className="h-5 w-5 text-fg-3"
                        viewBox="0 0 20 20"
                        fill="currentColor"
                      >
                        <path
                          fillRule="evenodd"
                          d="M10 3a1 1 0 011 1v5h5a1 1 0 110 2h-5v5a1 1 0 11-2 0v-5H4a1 1 0 110-2h5V4a1 1 0 011-1z"
                          clipRule="evenodd"
                        />
                      </svg>
                    </div>
                  </button>
                )
              })}
            </div>
            <div className="border-b border-line mt-3" />
          </div>
        )}

        {isLoading ? (
          <div className="flex items-center justify-center py-8">
            <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-accent" />
          </div>
        ) : results.length === 0 ? (
          <div className="text-center py-8">
            <p className="text-fg-3 mb-4">No exercises found</p>
            <button
              type="button"
              onClick={onCreateCustom}
              className="text-accent-text hover:text-accent-text-hover text-sm font-medium"
            >
              Create Custom Exercise
            </button>
          </div>
        ) : (
          <div className="space-y-1">
            {results.map((exercise) => {
              const primaryMuscles = exercise.muscles
                ?.filter(
                  (m) =>
                    m.activation_level === 'maximum' ||
                    m.activation_level === 'high',
                )
                .map((m) => m.muscle_group_name)
                .slice(0, 3)

              return (
                <button
                  key={exercise.id}
                  type="button"
                  onClick={() => handleSelect(exercise)}
                  className="w-full text-left p-3 rounded-lg hover:bg-raised transition-colors"
                >
                  <div className="flex items-center justify-between">
                    <div>
                      <p className="font-medium text-sm">{exercise.name}</p>
                      <div className="flex items-center gap-2 text-xs text-fg-3">
                        {exercise.equipment && (
                          <span className="capitalize">{exercise.equipment}</span>
                        )}
                        {primaryMuscles && primaryMuscles.length > 0 && (
                          <span>{primaryMuscles.join(', ')}</span>
                        )}
                      </div>
                    </div>
                    <svg
                      xmlns="http://www.w3.org/2000/svg"
                      className="h-5 w-5 text-fg-3"
                      viewBox="0 0 20 20"
                      fill="currentColor"
                    >
                      <path
                        fillRule="evenodd"
                        d="M10 3a1 1 0 011 1v5h5a1 1 0 110 2h-5v5a1 1 0 11-2 0v-5H4a1 1 0 110-2h5V4a1 1 0 011-1z"
                        clipRule="evenodd"
                      />
                    </svg>
                  </div>
                </button>
              )
            })}

            {/* Create custom at bottom */}
            <button
              type="button"
              onClick={onCreateCustom}
              className="w-full text-left p-3 rounded-lg hover:bg-raised transition-colors border border-dashed border-line"
            >
              <p className="text-sm text-accent-text font-medium">
                + Create Custom Exercise
              </p>
            </button>
          </div>
        )}
      </div>
      </div>
    </div>
  )
}
