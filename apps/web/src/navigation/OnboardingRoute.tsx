import { Navigate, useLocation } from 'react-router-dom'
import { useAuth, useGuestSaveState } from '../features/auth/hooks'
import { useProfile } from '../features/onboarding/hooks'
import { RouteLoading } from './RouteLoading'

interface OnboardingRouteProps {
  children: React.ReactNode
}

/**
 * Route guard that ensures user has completed onboarding.
 * Must be used inside ProtectedRoute (requires authenticated user).
 */
export function OnboardingRoute({ children }: OnboardingRouteProps) {
  const { user, loading: authLoading } = useAuth()
  const { profile, loading: profileLoading, needsOnboarding, error, refetch } = useProfile()
  const location = useLocation()
  const guestSave = useGuestSaveState()

  // Still checking auth or profile
  if (authLoading || profileLoading) {
    return <RouteLoading />
  }

  // Not authenticated - let ProtectedRoute handle this
  if (!user) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  // A guest part-way through saving with email: the server reset their profile for
  // onboarding at the email step, but the save isn't finished (no password yet, or the
  // token not yet refreshed). Keep the dashboard, and the save dialog over it, until it
  // is; redirecting now would strand the visitor mid-save.
  if (needsOnboarding && guestSave !== 'none') {
    return <>{children}</>
  }

  // Profile not loaded yet or needs onboarding
  if (needsOnboarding) {
    return <Navigate to="/onboarding" replace />
  }

  // Profile loaded and onboarding completed
  if (profile?.onboardingCompleted) {
    return <>{children}</>
  }

  // Profile failed to load (not merely missing), so surface it with a retry rather
  // than spinning forever.
  if (error) {
    return (
      <div className="min-h-[60vh] flex flex-col items-center justify-center gap-4 text-center px-4">
        <p className="text-fg-2">We couldn't load your profile.</p>
        <button
          onClick={() => refetch()}
          className="px-4 py-2 rounded-lg bg-accent hover:bg-accent-hover font-medium transition-colors"
        >
          Retry
        </button>
      </div>
    )
  }

  // Default: show loading while we figure things out
  return <RouteLoading />
}
