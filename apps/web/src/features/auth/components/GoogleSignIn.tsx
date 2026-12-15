import { useState } from 'react'
import { useAuth } from '../hooks'
import { GoogleButton } from './GoogleButton'

/**
 * Google sign-in (or sign-up: Supabase creates the account on first use) for the
 * login and signup screens, followed by an "or" divider before the email form.
 * On success the browser leaves for Google, so the pending state stays on.
 */
export function GoogleSignIn({ redirectPath }: { redirectPath?: string }) {
  const { signInWithGoogle } = useAuth()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const start = async () => {
    setError(null)
    setPending(true)
    try {
      await signInWithGoogle(redirectPath)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Google sign-in failed')
      setPending(false)
    }
  }

  return (
    <div className="mb-6">
      {error && (
        <div role="alert" className="mb-4 p-3 bg-negative/20 border border-negative/50 rounded-lg text-negative text-sm">
          {error}
        </div>
      )}
      <GoogleButton onClick={start} pending={pending} />
      <div className="mt-6 flex items-center">
        <div className="flex-grow border-t border-line" />
        <span className="mx-3 text-xs text-fg-3">or use email</span>
        <div className="flex-grow border-t border-line" />
      </div>
    </div>
  )
}
