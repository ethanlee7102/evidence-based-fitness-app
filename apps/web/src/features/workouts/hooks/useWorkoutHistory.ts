import { useCallback, useMemo, useState } from 'react'
import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import type { InfiniteData } from '@tanstack/react-query'
import { currentToken, invalidateTraining, qk, useQueryScope } from '../../../shared/query'
import type { HistoryParams } from '../../../shared/query'
import { listWorkouts, deleteWorkout as deleteWorkoutApi } from '../services/workoutService'
import type { WorkoutSummary, WorkoutFilters } from '../types'

const PAGE_SIZE = 20
const NONE: WorkoutSummary[] = []

const DEFAULT_FILTERS: WorkoutFilters = {
  datePreset: 'all',
  dateFrom: null,
  dateTo: null,
  minRating: null,
  exerciseId: null,
  exerciseName: null,
}

/**
 * Local midnight of that day as an instant. The API compares date_from with
 * started_at (timestamptz), where a bare date would mean midnight UTC.
 */
function startOfLocalDay(d: Date): string {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).toISOString()
}

function computeDateRange(filters: WorkoutFilters): { date_from?: string; date_to?: string } {
  if (filters.datePreset === 'week' || filters.datePreset === 'month' || filters.datePreset === '3months') {
    const from = new Date()
    if (filters.datePreset === 'week') from.setDate(from.getDate() - 7)
    else if (filters.datePreset === 'month') from.setMonth(from.getMonth() - 1)
    else from.setMonth(from.getMonth() - 3)
    return { date_from: startOfLocalDay(from) }
  }

  // 'all' preset or custom range — check for explicit date bounds
  const result: { date_from?: string; date_to?: string } = {}
  if (filters.dateFrom) result.date_from = filters.dateFrom
  if (filters.dateTo) result.date_to = filters.dateTo
  return result
}

function toParams(filters: WorkoutFilters): HistoryParams {
  return {
    ...computeDateRange(filters),
    ...(filters.minRating ? { min_rating: filters.minRating } : {}),
    ...(filters.exerciseId ? { exercise_id: filters.exerciseId } : {}),
  }
}

type HistoryPages = InfiniteData<WorkoutSummary[], number>

export function useWorkoutHistory() {
  const { uid, enabled, authLoading } = useQueryScope()
  const client = useQueryClient()
  const [filters, setFilters] = useState<WorkoutFilters>(DEFAULT_FILTERS)

  const activeFilterCount = useMemo(() => {
    let count = 0
    if (filters.datePreset !== 'all' || filters.dateFrom || filters.dateTo) count++
    if (filters.minRating) count++
    if (filters.exerciseId) count++
    return count
  }, [filters])

  const params = useMemo(() => toParams(filters), [filters])

  const query = useInfiniteQuery({
    queryKey: qk.workouts.history(uid, params),
    queryFn: async ({ pageParam }) =>
      listWorkouts(await currentToken(uid), { limit: PAGE_SIZE, offset: pageParam, ...params }),
    initialPageParam: 0,
    // The next offset is the number of rows already loaded
    getNextPageParam: (last, pages) =>
      last.length >= PAGE_SIZE ? pages.reduce((n, p) => n + p.length, 0) : undefined,
    enabled,
    // Changing a filter keeps the current list up until the filtered one arrives
    placeholderData: keepPreviousData,
  })

  // Offset paging can repeat a row across pages if a workout is added between
  // page loads; show each workout once.
  const workouts = useMemo(() => {
    if (!query.data) return NONE
    const seen = new Set<string>()
    return query.data.pages.flat().filter((w) => (seen.has(w.id) ? false : (seen.add(w.id), true)))
  }, [query.data])

  const { fetchNextPage, hasNextPage, isFetchingNextPage } = query
  const loadMore = useCallback(() => {
    if (hasNextPage && !isFetchingNextPage) fetchNextPage()
  }, [fetchNextPage, hasNextPage, isFetchingNextPage])


  const deleteMutation = useMutation({
    mutationFn: async (workoutId: string) => deleteWorkoutApi(await currentToken(uid), workoutId),
    // Remove it everywhere it is listed at once; put everything back if the server refuses
    onMutate: async (workoutId) => {
      const lists = { queryKey: qk.workouts.all(uid) }
      await client.cancelQueries(lists)
      const snapshot = client.getQueriesData(lists)
      client.setQueriesData<HistoryPages>({ queryKey: [...qk.workouts.all(uid), 'history'] }, (old) =>
        old ? { ...old, pages: old.pages.map((p) => p.filter((w) => w.id !== workoutId)) } : old,
      )
      client.setQueryData<WorkoutSummary[]>(qk.workouts.recent(uid), (old) =>
        old?.filter((w) => w.id !== workoutId),
      )
      return { snapshot }
    },
    onError: (e, _id, context) => {
      console.error('Failed to delete workout:', e)
      context?.snapshot.forEach(([key, data]) => client.setQueryData(key, data))
    },
    onSettled: () => invalidateTraining(client, uid),
  })

  const { mutate: deleteMutate } = deleteMutation
  const deleteWorkout = useCallback((workoutId: string) => deleteMutate(workoutId), [deleteMutate])

  return {
    workouts,
    isLoading: authLoading || (enabled && query.isPending),
    isLoadingMore: isFetchingNextPage,
    hasMore: hasNextPage,
    /** A filter changed and the list on screen is still the previous filter's */
    isFiltering: query.isPlaceholderData,
    error: query.error && !query.data ? query.error.message || 'Failed to load workouts' : null,
    filters,
    setFilters,
    activeFilterCount,
    loadMore,
    deleteWorkout,
  }
}
