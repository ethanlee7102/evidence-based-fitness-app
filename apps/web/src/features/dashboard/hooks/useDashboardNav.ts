import { useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { NAV_ITEMS } from '../types'
import { useAuth, useGuestSaveState, useIsGuest, useSaveProgress } from '../../auth/hooks'

/**
 * Shared by the desktop sidebar, the mobile tab bar and the profile screen so
 * the nav items and the sign-out / exit-demo action stay identical everywhere.
 */
export function useDashboardNav() {
  const { signOut } = useAuth()
  const isGuest = useIsGuest()
  const { openSaveProgress } = useSaveProgress()
  const saveState = useGuestSaveState()
  // A guest, or an unfinished save (which may no longer look like a guest once the
  // token refreshes, but still has a password to set).
  const canSaveProgress = isGuest || saveState !== 'none'
  const navigate = useNavigate()

  // Analysis is a v2 (workout-data) surface with no content yet - hide it for
  // guests so the demo has no visible dead ends.
  const navItems = isGuest
    ? NAV_ITEMS.filter((item) => item.path !== '/dashboard/analysis')
    : NAV_ITEMS

  const signOutAndLeave = useCallback(async () => {
    await signOut()
    navigate('/')
  }, [signOut, navigate])

  return {
    navItems,
    isGuest,
    canSaveProgress,
    openSaveProgress,
    signOutAndLeave,
    signOutLabel: isGuest ? 'Exit Demo' : 'Sign Out',
  }
}
