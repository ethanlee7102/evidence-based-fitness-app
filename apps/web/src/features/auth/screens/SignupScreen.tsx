import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { GoogleSignIn, SignupForm, TryDemo } from '../components'

export function SignupScreen() {
  const [successEmail, setSuccessEmail] = useState<string | null>(null)
  const navigate = useNavigate()

  if (successEmail) {
    return (
      <div className="max-w-md mx-auto px-4 py-16 text-center">
        <div className="text-6xl mb-4">✉️</div>
        <h1 className="text-2xl font-medium mb-4">Check Your Email</h1>
        <p className="text-fg-2 mb-6">
          We've sent a confirmation link to <strong className="text-fg">{successEmail}</strong>.
          Click the link to activate your account.
        </p>
        <button
          onClick={() => navigate('/login')}
          className="px-6 py-2 bg-accent hover:bg-accent-hover rounded-lg font-medium transition-colors"
        >
          Go to Login
        </button>
      </div>
    )
  }

  return (
    <div className="max-w-md mx-auto px-4 py-16">
      <h1 className="text-3xl font-medium text-center mb-8">Create Account</h1>

      <GoogleSignIn />

      <SignupForm onSuccess={setSuccessEmail} />

      <TryDemo />

      <p className="text-center text-fg-2 mt-6">
        Already have an account?{' '}
        <Link to="/login" className="text-accent-text hover:text-accent-text-hover">
          Log in
        </Link>
      </p>
    </div>
  )
}
