import { useCallback } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { UserProfile } from '@flame-fitness/shared'
import { currentToken, qk, useQueryScope } from '../../../shared/query'
import { getProfile } from '../services/profileService'

/**
 * The signed-in user's profile, from the shared query cache.
 *
 * Every caller subscribes to the cache itself rather than reading a context
 * value: a cache write (setProfile after onboarding) is then visible to every
 * component in the very next render, including the route guard that runs as
 * the app navigates to the dashboard. Through a context, that guard could see
 * the old "needs onboarding" value and send the user back to step one.
 */
export function useProfile() {
  const { uid, enabled, authLoading } = useQueryScope()
  const client = useQueryClient()

  const query = useQuery({
    queryKey: qk.profile(uid),
    queryFn: async () => getProfile(await currentToken(uid)),
    enabled,
  })

  const profile = query.data ?? null
  // Loading only until the first answer: background refetches (focus, token
  // refresh) must not flip this, or OnboardingRoute would swap the whole app
  // for its loading screen and unmount whatever was open.
  const loading = authLoading || (enabled && query.isPending)

  /** Replace the cached profile with one the server just returned */
  const setProfile = useCallback(
    (next: UserProfile) => {
      const key = qk.profile(uid)
      // A focus refetch started earlier would otherwise land afterwards and
      // put back the pre-onboarding profile
      void client.cancelQueries({ queryKey: key })
      client.setQueryData(key, next)
    },
    [client, uid],
  )

  const { refetch: refetchQuery } = query
  const refetch = useCallback(async () => {
    await refetchQuery()
  }, [refetchQuery])

  return {
    profile,
    loading,
    // Only when there is nothing to show; a failed background refresh keeps the profile
    error: query.error && !query.data ? query.error.message || 'Failed to load profile' : null,
    needsOnboarding: profile !== null && !profile.onboardingCompleted,
    setProfile,
    refetch,
  }
}
