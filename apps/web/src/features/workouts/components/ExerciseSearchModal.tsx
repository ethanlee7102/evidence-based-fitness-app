import { useCallback, useId } from 'react'
import { Plus, X } from 'lucide-react'
import { useExerciseSearch } from '../hooks/useExerciseSearch'
import type { Exercise } from '../types'
import { Loading, ModalDialog } from '../../../shared/components'
import { ExerciseFilters } from './ExerciseFilters'
import { ExerciseListItem } from './ExerciseListItem'

interface ExerciseSearchModalProps {
  onSelect: (exercise: Exercise) => void
  onClose: () => void
  /** leave out where a new exercise has nowhere to go (e.g. a filter) */
  onCreateCustom?: () => void
  /** what picking does here: adding to a workout by default */
  title?: string
  actionLabel?: string
}

export function ExerciseSearchModal({
  onSelect,
  onClose,
  onCreateCustom,
  title = 'Add exercise',
  actionLabel = 'Add',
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
  const titleId = useId()

  const handleSelect = useCallback(
    (exercise: Exercise) => {
      onSelect(exercise)
      onClose()
    },
    [onSelect, onClose],
  )

  return (
    <ModalDialog labelledBy={titleId} onClose={onClose} variant="fullscreen">
      <div className="mx-auto flex h-full w-full max-w-2xl flex-col">
        <div className="flex items-center justify-between border-b border-line p-4">
          <h2 id={titleId} className="text-lg font-medium">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-m-2 rounded-md p-2 text-fg-2 transition-colors hover:text-fg"
          >
            <X className="h-5 w-5" strokeWidth={1.5} aria-hidden="true" />
          </button>
        </div>

        <div className="p-4">
          <ExerciseFilters
            autoFocusSearch
            query={query}
            onQueryChange={setQuery}
            muscleCategory={muscleCategory}
            onMuscleCategoryChange={setMuscleCategory}
            equipment={equipment}
            onEquipmentChange={setEquipment}
          />
        </div>

        <div className="flex-1 overflow-y-auto px-4 pb-4">
          {!hasActiveFilters && recentExercises.length > 0 && !isLoading && (
            <section className="mb-4 border-b border-line pb-3">
              <h3 className="mb-2 text-xs font-medium text-fg-3">Recent</h3>
              <ul className="space-y-1">
                {recentExercises.map((exercise) => (
                  <li key={`recent-${exercise.id}`}>
                    <ExerciseListItem exercise={exercise} icon={Plus} actionLabel={actionLabel} onClick={() => handleSelect(exercise)} />
                  </li>
                ))}
              </ul>
            </section>
          )}

          {isLoading ? (
            <Loading size="sm" className="py-8" />
          ) : results.length === 0 ? (
            <div className="py-8 text-center">
              <p className="mb-4 text-fg-3">No exercises found</p>
              {onCreateCustom && (
                <button
                  type="button"
                  onClick={onCreateCustom}
                  className="text-sm font-medium text-accent-text transition-colors hover:text-accent-text-hover"
                >
                  Create a custom exercise
                </button>
              )}
            </div>
          ) : (
            <ul className="space-y-1">
              {results.map((exercise) => (
                <li key={exercise.id}>
                  <ExerciseListItem exercise={exercise} icon={Plus} actionLabel={actionLabel} onClick={() => handleSelect(exercise)} />
                </li>
              ))}
              {onCreateCustom && (
                <li>
                  <button
                    type="button"
                    onClick={onCreateCustom}
                    className="flex w-full items-center gap-2 rounded-lg border border-dashed border-line-strong p-3 text-left text-sm font-medium text-accent-text transition-colors hover:bg-raised"
                  >
                    <Plus className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                    Create a custom exercise
                  </button>
                </li>
              )}
            </ul>
          )}
        </div>
      </div>
    </ModalDialog>
  )
}
