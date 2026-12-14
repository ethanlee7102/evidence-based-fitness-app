import { useCallback, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from './useAuth'

// Shared across every demo button: a second click (or a second button) while
// a sign-in is pending reuses it instead of creating another anonymous user.
let pending: Promise<void> | null = null

/**
 * Starts the guest demo: anonymous sign-in, then the dashboard. Shared by every
 * "Try the live demo" button so they behave identically.
 */
export function useStartDemo() {
  const navigate = useNavigate()
  const { signInAsGuest } = useAuth()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Nothing redirects on auth by itself here, so navigate explicitly once the
  // guest session is established.
  const startDemo = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      pending ??= signInAsGuest().finally(() => {
        pending = null
      })
      await pending
      navigate('/dashboard', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start demo')
      setLoading(false)
    }
  }, [signInAsGuest, navigate])

  return { startDemo, loading, error }
}
