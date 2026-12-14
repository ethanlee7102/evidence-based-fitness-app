import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../features/auth/hooks'
import { getRedirectFrom } from './routeUtils'
import { RouteLoading } from './RouteLoading'

interface SignedOutRouteProps {
  children: React.ReactNode
}

/**
 * For /login and /signup: anyone already signed in (including a demo guest)
 * goes to the app instead. Otherwise a guest who typed the URL could start a
 * second anonymous session or create an unrelated account by accident.
 * Honours the `from` location ProtectedRoute stores, so a fresh login still
 * lands where the visitor was heading.
 */
export function SignedOutRoute({ children }: SignedOutRouteProps) {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) {
    return <RouteLoading />
  }

  if (user) {
    return <Navigate to={getRedirectFrom(location) || '/dashboard'} replace />
  }

  return <>{children}</>
}
