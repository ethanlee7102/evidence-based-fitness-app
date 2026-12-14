import { useCallback } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { currentToken, qk, useQueryScope } from '../../../shared/query'
import {
  deleteRoutine as deleteRoutineApi,
  duplicateRoutine as duplicateRoutineApi,
} from '../services/workoutService'
import { routinesQuery } from '../queries'
import type { RoutineSummary } from '../types'

const NONE: RoutineSummary[] = []

export function useRoutines() {
  const { uid, enabled, authLoading } = useQueryScope()
  const client = useQueryClient()
  const query = useQuery({ ...routinesQuery(uid), enabled })

  const { mutate: deleteMutate } = useMutation({
    mutationFn: async (routineId: string) => deleteRoutineApi(await currentToken(uid), routineId),
    onMutate: async (routineId) => {
      const key = qk.routines.list(uid)
      await client.cancelQueries({ queryKey: key })
      const previous = client.getQueryData<RoutineSummary[]>(key)
      client.setQueryData<RoutineSummary[]>(key, (old) => old?.filter((r) => r.id !== routineId))
      return { previous }
    },
    onError: (e, _id, context) => {
      console.error('Failed to delete routine:', e)
      if (context?.previous) client.setQueryData(qk.routines.list(uid), context.previous)
    },
    onSettled: () => client.invalidateQueries({ queryKey: qk.routines.all(uid) }),
  })

  const { mutate: duplicateMutate } = useMutation({
    mutationFn: async (routineId: string) => duplicateRoutineApi(await currentToken(uid), routineId),
    onError: (e) => console.error('Failed to duplicate routine:', e),
    onSuccess: () => client.invalidateQueries({ queryKey: qk.routines.all(uid) }),
  })

  const deleteRoutine = useCallback((routineId: string) => deleteMutate(routineId), [deleteMutate])
  const duplicateRoutine = useCallback((routineId: string) => duplicateMutate(routineId), [duplicateMutate])

  return {
    routines: query.data ?? NONE,
    isLoading: authLoading || (enabled && query.isPending),
    error: query.error && !query.data ? query.error.message || 'Failed to load routines' : null,
    deleteRoutine,
    duplicateRoutine,
  }
}
