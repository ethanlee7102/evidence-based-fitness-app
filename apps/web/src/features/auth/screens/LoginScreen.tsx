import { useState } from 'react'
import { Link, useNavigate, useLocation } from 'react-router-dom'
import { LoginForm } from '../components'
import { useAuth } from '../hooks'

export function LoginScreen() {
  const navigate = useNavigate()
  const location = useLocation()
  const { signInAsGuest } = useAuth()
  const [guestLoading, setGuestLoading] = useState(false)
  const [guestError, setGuestError] = useState<string | null>(null)

  const from = (location.state as { from?: { pathname: string } })?.from?.pathname || '/dashboard'

  const handleSuccess = () => {
    navigate(from, { replace: true })
  }

  // Anonymous sign-in has no redirect-on-auth wired into /login, so navigate
  // explicitly once the guest session is established.
  const handleGuest = async () => {
    setGuestError(null)
    setGuestLoading(true)
    try {
      await signInAsGuest()
      navigate('/dashboard', { replace: true })
    } catch (err) {
      setGuestError(err instanceof Error ? err.message : 'Failed to start demo')
      setGuestLoading(false)
    }
  }

  return (
    <div className="max-w-md mx-auto px-4 py-16">
      <h1 className="text-3xl font-medium text-center mb-8">Welcome Back</h1>

      <LoginForm onSuccess={handleSuccess} />

      <div className="mt-6">
        <div className="relative flex items-center">
          <div className="flex-grow border-t border-line"></div>
          <span className="mx-3 text-xs text-fg-3">or</span>
          <div className="flex-grow border-t border-line"></div>
        </div>

        {guestError && (
          <div className="mt-4 p-3 bg-negative/20 border border-negative/50 rounded-lg text-negative text-sm">
            {guestError}
          </div>
        )}

        <button
          onClick={handleGuest}
          disabled={guestLoading}
          className="mt-4 w-full py-2.5 rounded-lg border border-accent/60 text-accent-text font-medium hover:bg-accent/10 disabled:opacity-60 transition-colors"
        >
          {guestLoading ? 'Starting demo...' : 'Try the live demo (no sign-up)'}
        </button>
        <p className="mt-2 text-center text-xs text-fg-3">
          Explore the app with sample training data. No account needed.
        </p>
      </div>

      <p className="text-center text-fg-2 mt-6">
        Don't have an account?{' '}
        <Link to="/signup" className="text-accent-text hover:text-accent-text-hover">
          Sign up
        </Link>
      </p>
    </div>
  )
}
