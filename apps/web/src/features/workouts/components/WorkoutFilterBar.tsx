import { useState } from 'react'
import { SlidersHorizontal, Star, X } from 'lucide-react'
import type { WorkoutFilters, DatePreset, Exercise } from '../types'
import { ExerciseSearchModal } from './ExerciseSearchModal'

interface WorkoutFilterBarProps {
  filters: WorkoutFilters
  onFiltersChange: (filters: WorkoutFilters) => void
  activeFilterCount: number
}

const DATE_PRESETS: { value: DatePreset | 'custom'; label: string }[] = [
  { value: 'week', label: 'This week' },
  { value: 'month', label: 'This month' },
  { value: '3months', label: 'Last 3 months' },
  { value: 'all', label: 'All time' },
]

const chip = (on: boolean) =>
  `rounded-lg border px-3 py-1.5 text-xs transition-colors ${
    on ? 'border-accent/60 bg-accent/15 text-fg' : 'border-line-strong bg-raised text-fg-2 hover:border-fg-3'
  }`

export function WorkoutFilterBar({
  filters,
  onFiltersChange,
  activeFilterCount,
}: WorkoutFilterBarProps) {
  const [isOpen, setIsOpen] = useState(false)
  const [showExerciseSearch, setShowExerciseSearch] = useState(false)
  const [showCustomRange, setShowCustomRange] = useState(
    filters.datePreset === 'all' && (filters.dateFrom !== null || filters.dateTo !== null),
  )

  const handlePresetClick = (preset: DatePreset) => {
    setShowCustomRange(false)
    onFiltersChange({
      ...filters,
      datePreset: preset,
      dateFrom: null,
      dateTo: null,
    })
  }

  const handleCustomClick = () => {
    setShowCustomRange(true)
    onFiltersChange({
      ...filters,
      datePreset: 'all',
      dateFrom: filters.dateFrom,
      dateTo: filters.dateTo,
    })
  }

  const handleCustomDate = (field: 'dateFrom' | 'dateTo', value: string) => {
    onFiltersChange({
      ...filters,
      datePreset: 'all',
      [field]: value || null,
    })
  }

  const handleStarClick = (rating: number) => {
    onFiltersChange({
      ...filters,
      minRating: filters.minRating === rating ? null : rating,
    })
  }

  const handleExerciseSelect = (exercise: Exercise) => {
    onFiltersChange({
      ...filters,
      exerciseId: exercise.id,
      exerciseName: exercise.name,
    })
    setShowExerciseSearch(false)
  }

  const handleClearExercise = () => {
    onFiltersChange({
      ...filters,
      exerciseId: null,
      exerciseName: null,
    })
  }

  const handleClearAll = () => {
    setShowCustomRange(false)
    onFiltersChange({
      datePreset: 'all',
      dateFrom: null,
      dateTo: null,
      minRating: null,
      exerciseId: null,
      exerciseName: null,
    })
  }

  return (
    <div className="mb-4">
      {/* Toggle row */}
      <div className="flex items-center justify-between">
        <button
          type="button"
          onClick={() => setIsOpen(!isOpen)}
          aria-expanded={isOpen}
          className="inline-flex items-center gap-2 rounded-md py-1 text-sm text-fg-2 transition-colors hover:text-fg"
        >
          <SlidersHorizontal className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
          <span>Filters</span>
          {activeFilterCount > 0 && (
            <span className="font-mono text-xs tabular-nums text-fg-3">· {activeFilterCount} on</span>
          )}
        </button>
        {activeFilterCount > 0 && (
          <button
            type="button"
            onClick={handleClearAll}
            className="rounded-md py-1 text-xs text-fg-3 transition-colors hover:text-fg"
          >
            Clear all
          </button>
        )}
      </div>

      {/* Filter panel */}
      {isOpen && (
        <div className="mt-3 space-y-4 bg-surface border border-line rounded-lg p-4">
          {/* Date range */}
          <div>
            <p className="text-xs text-fg-2 mb-2">Date range</p>
            <div className="flex flex-wrap gap-2">
              {DATE_PRESETS.map(({ value, label }) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => handlePresetClick(value as DatePreset)}
                  aria-pressed={filters.datePreset === value && !showCustomRange}
                  className={chip(filters.datePreset === value && !showCustomRange)}
                >
                  {label}
                </button>
              ))}
              <button
                type="button"
                onClick={handleCustomClick}
                aria-pressed={showCustomRange}
                className={chip(showCustomRange)}
              >
                Custom
              </button>
            </div>
            {showCustomRange && (
              <div className="flex items-center gap-2 mt-2">
                <input
                  type="date"
                  aria-label="From"
                  value={filters.dateFrom || ''}
                  onChange={(e) => handleCustomDate('dateFrom', e.target.value)}
                  className="bg-raised border border-line-strong rounded-lg px-3 py-1.5 text-xs text-fg focus:border-accent focus:outline-none"
                />
                <span className="text-xs text-fg-3">to</span>
                <input
                  type="date"
                  aria-label="To"
                  value={filters.dateTo || ''}
                  onChange={(e) => handleCustomDate('dateTo', e.target.value)}
                  className="bg-raised border border-line-strong rounded-lg px-3 py-1.5 text-xs text-fg focus:border-accent focus:outline-none"
                />
              </div>
            )}
          </div>

          {/* Star rating */}
          <div>
            <p className="text-xs text-fg-2 mb-2">Minimum rating</p>
            <div className="flex gap-1">
              {[1, 2, 3, 4, 5].map((star) => (
                <button
                  key={star}
                  type="button"
                  onClick={() => handleStarClick(star)}
                  aria-label={`${star} star${star > 1 ? 's' : ''} or more`}
                  aria-pressed={filters.minRating === star}
                  className="rounded-md p-1 transition-colors"
                >
                  <Star
                    strokeWidth={1.5}
                    aria-hidden="true"
                    className={`h-5 w-5 ${
                      filters.minRating && star <= filters.minRating
                        ? 'fill-current text-fg'
                        : 'text-fg-3 hover:text-fg'
                    }`}
                  />
                </button>
              ))}
              {filters.minRating && (
                <span className="text-xs text-fg-3 ml-2 self-center">
                  {filters.minRating}+ stars
                </span>
              )}
            </div>
          </div>

          {/* Exercise filter */}
          <div>
            <p className="text-xs text-fg-2 mb-2">Exercise</p>
            {filters.exerciseName ? (
              <div className="inline-flex items-center gap-2 bg-raised border border-line-strong rounded-lg px-3 py-1.5">
                <span className="text-sm text-fg">{filters.exerciseName}</span>
                <button
                  type="button"
                  onClick={handleClearExercise}
                  aria-label={`Clear ${filters.exerciseName}`}
                  className="rounded-md text-fg-3 transition-colors hover:text-fg"
                >
                  <X className="h-4 w-4" strokeWidth={1.5} aria-hidden="true" />
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setShowExerciseSearch(true)}
                className="text-sm text-fg-2 hover:text-fg bg-raised border border-line-strong rounded-lg px-3 py-1.5 transition-colors"
              >
                Any exercise
              </button>
            )}
          </div>
        </div>
      )}

      {/* Exercise search modal */}
      {showExerciseSearch && (
        <ExerciseSearchModal
          onSelect={handleExerciseSelect}
          onClose={() => setShowExerciseSearch(false)}
          title="Filter by exercise"
          actionLabel="Show workouts with"
        />
      )}
    </div>
  )
}
