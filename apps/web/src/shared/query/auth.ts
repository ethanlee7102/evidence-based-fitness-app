import type { QueryClient } from '@tanstack/react-query'
import { useAuth } from '../../features/auth/hooks/useAuth'
import { supabase } from '../../lib/supabase'
import { qk } from './keys'

/**
 * The signed-in user a query belongs to. `enabled` gates queries until auth
 * has settled and there is a session, so nothing fetches anonymously.
 * The token is deliberately not returned: query functions read it at fetch
 * time with currentToken(uid), so an hourly token refresh never changes a key
 * or re-runs a query.
 */
export function useQueryScope() {
  const { user, session, loading } = useAuth()
  const uid = user?.id ?? null
  return { uid, enabled: !loading && !!uid && !!session, authLoading: loading }
}

/**
 * The current access token (supabase refreshes it if it has expired), for
 * the user a query belongs to. Throws if the session now belongs to someone
 * else, so one user's response can never be stored under another's key, even
 * in the moment between a user switch and React catching up with it.
 */
export async function currentToken(uid: string | null): Promise<string> {
  const { data, error } = await supabase.auth.getSession()
  const session = data.session
  if (error || !session?.access_token) throw new Error('Not signed in')
  if (session.user.id !== uid) throw new Error('Signed-in user changed')
  return session.access_token
}

/**
 * Anything that changes training data (starting, editing, finishing or
 * deleting a workout) also changes exercise history (recent, stats, previous
 * sets) and routine usage, so the three areas are refreshed together.
 */
export function invalidateTraining(client: QueryClient, uid: string | null) {
  return Promise.all([
    client.invalidateQueries({ queryKey: qk.workouts.all(uid) }),
    client.invalidateQueries({ queryKey: qk.exercises.all(uid) }),
    client.invalidateQueries({ queryKey: qk.routines.all(uid) }),
  ])
}
