import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { UserProfile } from '@flame-fitness/shared'
import { currentToken, qk, useQueryScope } from '../../../shared/query'
import { updateUnits } from '../../onboarding/services/profileService'

type Units = UserProfile['unitsPreference']

/**
 * Switch kg / lb. The cached profile changes at once, so every weight on every
 * screen follows (weights are stored in kg and converted only for display);
 * a failed save puts the old setting back.
 */
export function useUnitsSetting() {
  const { uid } = useQueryScope()
  const client = useQueryClient()
  const key = qk.profile(uid)

  return useMutation({
    mutationFn: async (units: Units) => updateUnits(await currentToken(uid), units),
    onMutate: async (units: Units) => {
      // A refetch landing after this would put the old value back
      await client.cancelQueries({ queryKey: key })
      const previous = client.getQueryData<UserProfile>(key)
      if (previous) client.setQueryData<UserProfile>(key, { ...previous, unitsPreference: units })
      return { previous }
    },
    onError: (_error, _units, context) => {
      if (context?.previous) client.setQueryData(key, context.previous)
    },
    onSuccess: (profile) => {
      client.setQueryData(key, profile)
    },
  })
}
