import { useCallback, useEffect, useMemo, useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { currentToken, qk, useQueryScope } from '../../../shared/query'
import type { ExerciseSearchParams } from '../../../shared/query'
import { searchExercises, getRecentExercises } from '../services/workoutService'
import type { Exercise } from '../types'

const NONE: Exercise[] = []
const DEBOUNCE_MS = 300

/** Names starting with the query first, then alphabetical */
function rank(data: Exercise[], q: string | undefined): Exercise[] {
  if (!q) return data
  const needle = q.toLowerCase()
  return [...data].sort((a, b) => {
    const aStarts = a.name.toLowerCase().startsWith(needle)
    const bStarts = b.name.toLowerCase().startsWith(needle)
    if (aStarts && !bStarts) return -1
    if (!aStarts && bStarts) return 1
    return a.name.localeCompare(b.name)
  })
}

export function useExerciseSearch() {
  const { uid, enabled } = useQueryScope()

  const [query, setQuery] = useState('')
  const [equipment, setEquipment] = useState<string>('')
  const [muscleCategory, setMuscleCategory] = useState<string>('')

  const hasActiveFilters = !!(query || equipment || muscleCategory)

  // What is searched trails what is typed by DEBOUNCE_MS; the first search is immediate
  const params = useMemo<ExerciseSearchParams>(
    () => ({
      q: query || undefined,
      equipment: equipment || undefined,
      muscle_category: muscleCategory || undefined,
    }),
    [query, equipment, muscleCategory],
  )
  const [searched, setSearched] = useState(params)
  useEffect(() => {
    const t = setTimeout(() => setSearched(params), DEBOUNCE_MS)
    return () => clearTimeout(t)
  }, [params])

  const recent = useQuery({
    queryKey: qk.exercises.recent(uid, 10),
    queryFn: async () => getRecentExercises(await currentToken(uid), 10),
    enabled,
  })

  const searchedQ = searched.q
  const select = useCallback((data: Exercise[]) => rank(data, searchedQ), [searchedQ])
  const search = useQuery({
    queryKey: qk.exercises.search(uid, searched),
    queryFn: async () => searchExercises(await currentToken(uid), searched),
    select,
    // Keep showing the last results while the next search runs, instead of a spinner per keystroke
    placeholderData: keepPreviousData,
    enabled,
  })

  return {
    query,
    setQuery,
    equipment,
    setEquipment,
    muscleCategory,
    setMuscleCategory,
    results: search.data ?? NONE,
    recentExercises: recent.data ?? NONE,
    // Only the very first load shows a spinner
    isLoading: search.isPending,
    hasActiveFilters,
  }
}
