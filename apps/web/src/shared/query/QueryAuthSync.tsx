import { useEffect, useRef } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../features/auth/hooks/useAuth'

/**
 * Drops the previous user's cached data when the signed-in user goes away or
 * changes (sign-out, leaving the demo, signing in as someone else). Keys are
 * per user, so nothing could be shown across users anyway; this frees the
 * data and keeps it from being visible to devtools. Only that user's subtree
 * is removed: clear() would also pull queries the new user's screens have
 * already mounted out from under their observers.
 */
export function QueryAuthSync() {
  const { user, loading } = useAuth()
  const client = useQueryClient()
  const previous = useRef<string | null>(null)

  useEffect(() => {
    if (loading) return
    const uid = user?.id ?? null
    if (previous.current !== null && previous.current !== uid) {
      client.removeQueries({ queryKey: ['user', previous.current] })
    }
    previous.current = uid
  }, [user?.id, loading, client])

  return null
}
