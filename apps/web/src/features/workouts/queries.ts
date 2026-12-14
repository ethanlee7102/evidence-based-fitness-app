/**
 * Query definitions shared by more than one screen, so they read and fill
 * the same cache entries (e.g. the dashboard's top set warms the workout
 * detail that opens when a session is clicked).
 */

import { queryOptions } from '@tanstack/react-query'
import { currentToken, qk } from '../../shared/query'
import { getExercise, getExerciseStats, getRoutine, getWorkout, listRoutines } from './services/workoutService'

type Uid = string | null

export const workoutDetailQuery = (uid: Uid, id: string) =>
  queryOptions({
    queryKey: qk.workouts.detail(uid, id),
    queryFn: async () => getWorkout(await currentToken(uid), id),
  })

export const routinesQuery = (uid: Uid) =>
  queryOptions({
    queryKey: qk.routines.list(uid),
    queryFn: async () => listRoutines(await currentToken(uid)),
  })

export const routineDetailQuery = (uid: Uid, id: string) =>
  queryOptions({
    queryKey: qk.routines.detail(uid, id),
    queryFn: async () => getRoutine(await currentToken(uid), id),
  })

export const exerciseDetailQuery = (uid: Uid, id: string) =>
  queryOptions({
    queryKey: qk.exercises.detail(uid, id),
    queryFn: async () => getExercise(await currentToken(uid), id),
  })

export const exerciseStatsQuery = (uid: Uid, id: string) =>
  queryOptions({
    queryKey: qk.exercises.stats(uid, id),
    queryFn: async () => getExerciseStats(await currentToken(uid), id),
  })
