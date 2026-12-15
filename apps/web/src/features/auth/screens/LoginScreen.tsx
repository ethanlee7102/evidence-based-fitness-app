import { Link, useNavigate, useLocation } from 'react-router-dom'
import { GoogleSignIn, LoginForm, TryDemo } from '../components'
import { getRedirectFrom } from '../../../navigation/routeUtils'

export function LoginScreen() {
  const navigate = useNavigate()
  const location = useLocation()
  const from = getRedirectFrom(location) || '/dashboard'

  const handleSuccess = () => {
    navigate(from, { replace: true })
  }

  return (
    <div className="max-w-md mx-auto px-4 py-16">
      <h1 className="text-3xl font-medium text-center mb-8">Welcome Back</h1>

      <GoogleSignIn redirectPath={from} />

      <LoginForm onSuccess={handleSuccess} />

      <TryDemo />

      <p className="text-center text-fg-2 mt-6">
        Don't have an account?{' '}
        <Link to="/signup" className="text-accent-text hover:text-accent-text-hover">
          Sign up
        </Link>
      </p>
    </div>
  )
}
