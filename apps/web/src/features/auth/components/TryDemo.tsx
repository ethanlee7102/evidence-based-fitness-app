import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../hooks'

/**
 * "Try the live demo" entry: signs in as an anonymous guest and opens the
 * dashboard. Shared by the login and signup screens so the demo is one
 * click away wherever a visitor arrives.
 */
export function TryDemo() {
  const navigate = useNavigate()
  const { signInAsGuest } = useAuth()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Anonymous sign-in has no redirect-on-auth wired into these pages, so
  // navigate explicitly once the guest session is established.
  const handleGuest = async () => {
    setError(null)
    setLoading(true)
    try {
      await signInAsGuest()
      navigate('/dashboard', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start demo')
      setLoading(false)
    }
  }

  return (
    <div className="mt-6">
      <div className="relative flex items-center">
        <div className="flex-grow border-t border-line"></div>
        <span className="mx-3 text-xs text-fg-3">or</span>
        <div className="flex-grow border-t border-line"></div>
      </div>

      {error && (
        <div className="mt-4 p-3 bg-negative/20 border border-negative/50 rounded-lg text-negative text-sm">
          {error}
        </div>
      )}

      <button
        onClick={handleGuest}
        disabled={loading}
        className="mt-4 w-full py-2.5 rounded-lg border border-accent/60 text-accent-text font-medium hover:bg-accent/10 disabled:opacity-60 transition-colors"
      >
        {loading ? 'Starting demo...' : 'Try the live demo (no sign-up)'}
      </button>
      <p className="mt-2 text-center text-xs text-fg-3">
        Explore the app with sample training data. No account needed.
      </p>
    </div>
  )
}
