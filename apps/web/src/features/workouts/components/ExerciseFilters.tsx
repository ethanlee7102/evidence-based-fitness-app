import { MUSCLE_CATEGORIES, EQUIPMENT_OPTIONS } from '../types'

interface ExerciseFiltersProps {
  query: string
  onQueryChange: (q: string) => void
  muscleCategory: string
  onMuscleCategoryChange: (c: string) => void
  equipment: string
  onEquipmentChange: (e: string) => void
  /** focus the search box when the enclosing dialog opens */
  autoFocusSearch?: boolean
}

const SELECT = 'min-w-0 flex-1 rounded-lg border border-line bg-raised px-3 py-2 text-base text-fg-2 sm:text-sm'

/** Search box plus muscle and equipment filters, for the exercise library and picker */
export function ExerciseFilters({
  query,
  onQueryChange,
  muscleCategory,
  onMuscleCategoryChange,
  equipment,
  onEquipmentChange,
  autoFocusSearch = false,
}: ExerciseFiltersProps) {
  return (
    <div className="space-y-3">
      <input
        data-autofocus={autoFocusSearch || undefined}
        type="search"
        placeholder="Search exercises"
        aria-label="Search exercises"
        value={query}
        onChange={(e) => onQueryChange(e.target.value)}
        className="w-full rounded-lg border border-line bg-raised px-4 py-2.5 text-base placeholder-fg-3 focus:border-accent focus:outline-none sm:text-sm"
      />
      <div className="flex gap-2">
        <select
          value={muscleCategory}
          onChange={(e) => onMuscleCategoryChange(e.target.value)}
          aria-label="Muscle group"
          className={SELECT}
        >
          <option value="">All muscles</option>
          {MUSCLE_CATEGORIES.map((cat) => (
            <option key={cat} value={cat}>
              {cat}
            </option>
          ))}
        </select>
        <select
          value={equipment}
          onChange={(e) => onEquipmentChange(e.target.value)}
          aria-label="Equipment"
          className={SELECT}
        >
          <option value="">All equipment</option>
          {EQUIPMENT_OPTIONS.map((eq) => (
            <option key={eq} value={eq}>
              {eq.charAt(0).toUpperCase() + eq.slice(1)}
            </option>
          ))}
        </select>
      </div>
    </div>
  )
}
