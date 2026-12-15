import { useEffect, useRef } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../features/auth/hooks/useAuth'
import { tokenIsGuest } from '../../lib/authClaims'

/**
 * Keeps the query cache in step with who is signed in.
 *
 * - The user goes away or changes (sign-out, leaving the demo, someone else
 *   signs in): drop the previous user's data. Keys are per user, so nothing
 *   could be shown across users anyway; this frees it. Only that user's subtree
 *   is removed: clear() would also pull queries the new user's screens have
 *   already mounted out from under their observers.
 * - A guest saves their progress (same user id, no longer anonymous): the
 *   server resets their profile so onboarding runs (migrations 032/033) and the
 *   demo data stops applying, so refetch everything they have cached. This
 *   watches the access token's claim, not user.is_anonymous: with email, the
 *   user object stops being anonymous after the email step, before the
 *   password is set, and refreshing then would send them to onboarding mid-save.
 *   The token flips only on the refresh that completes the save.
 */
export function QueryAuthSync() {
  const { user, session, loading } = useAuth()
  const client = useQueryClient()
  const previous = useRef<{ uid: string | null; guest: boolean | null }>({ uid: null, guest: null })

  const uid = user?.id ?? null
  const guest = tokenIsGuest(session?.access_token)

  useEffect(() => {
    if (loading) return
    const prev = previous.current
    if (prev.uid !== null && prev.uid !== uid) {
      client.removeQueries({ queryKey: ['user', prev.uid] })
    } else if (uid !== null && prev.uid === uid && prev.guest === true && guest === false) {
      void client.invalidateQueries({ queryKey: ['user', uid] })
    }
    previous.current = { uid, guest }
  }, [uid, guest, loading, client])

  return null
}
