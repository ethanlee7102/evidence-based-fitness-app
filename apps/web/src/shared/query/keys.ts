/**
 * Query keys. Everything a user owns sits under ['user', uid, area, ...], so
 * one prefix invalidates a whole area (lists and details together) and no key
 * can ever serve one user's data to another. Tokens are never part of a key.
 */

type Uid = string | null | undefined

const user = (uid: Uid) => ['user', uid ?? 'anon'] as const

export interface HistoryParams {
  date_from?: string
  date_to?: string
  min_rating?: number
  exercise_id?: string
}

export interface ExerciseSearchParams {
  q?: string
  equipment?: string
  muscle_category?: string
}

export const qk = {
  workouts: {
    all: (uid: Uid) => [...user(uid), 'workouts'] as const,
    recent: (uid: Uid) => [...user(uid), 'workouts', 'recent'] as const,
    history: (uid: Uid, params: HistoryParams) => [...user(uid), 'workouts', 'history', params] as const,
    detail: (uid: Uid, id: string) => [...user(uid), 'workouts', 'detail', id] as const,
    topSet: (uid: Uid, ids: string) => [...user(uid), 'workouts', 'top-set', ids] as const,
  },
  routines: {
    all: (uid: Uid) => [...user(uid), 'routines'] as const,
    list: (uid: Uid) => [...user(uid), 'routines', 'list'] as const,
    detail: (uid: Uid, id: string) => [...user(uid), 'routines', 'detail', id] as const,
  },
  exercises: {
    all: (uid: Uid) => [...user(uid), 'exercises'] as const,
    recent: (uid: Uid, limit: number) => [...user(uid), 'exercises', 'recent', limit] as const,
    search: (uid: Uid, params: ExerciseSearchParams) => [...user(uid), 'exercises', 'search', params] as const,
    detail: (uid: Uid, id: string) => [...user(uid), 'exercises', 'detail', id] as const,
    stats: (uid: Uid, id: string) => [...user(uid), 'exercises', 'stats', id] as const,
  },
  chat: {
    all: (uid: Uid) => [...user(uid), 'chat'] as const,
    sessions: (uid: Uid) => [...user(uid), 'chat', 'sessions'] as const,
    messages: (uid: Uid, sessionId: string) => [...user(uid), 'chat', 'messages', sessionId] as const,
    usage: (uid: Uid) => [...user(uid), 'chat', 'usage'] as const,
  },
  /** Global reference data, the same for everyone */
  muscleGroups: () => ['muscle-groups'] as const,
  profile: (uid: Uid) => [...user(uid), 'profile'] as const,
}
