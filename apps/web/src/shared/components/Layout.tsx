import { Outlet, Link } from 'react-router-dom'
import { useAuth } from '../../features/auth/hooks'

export function Layout() {
  const { user, signOut, loading } = useAuth()

  return (
    <div className="min-h-screen flex flex-col">
      <header className="border-b border-line bg-canvas/80 backdrop-blur-sm sticky top-0 z-50">
        <nav className="max-w-6xl mx-auto px-4 h-16 flex items-center justify-between gap-3">
          <Link to="/" className="flex items-center text-lg font-medium whitespace-nowrap">
            <span className="text-fg">Load Theory</span>
          </Link>

          <div className="flex items-center gap-1 sm:gap-4">
            {loading ? null : user ? (
              <>
                <Link
                  to="/dashboard"
                  className="px-3 sm:px-4 py-2 whitespace-nowrap bg-accent hover:bg-accent-hover rounded-lg font-medium transition-colors"
                >
                  Log Workout
                </Link>
                <button
                  onClick={() => signOut()}
                  // Hidden on phones to keep the header on one line; signing out
                  // is also in the app (Profile / sidebar).
                  className="hidden sm:block px-3 sm:px-4 py-2 whitespace-nowrap text-fg-2 hover:text-fg transition-colors"
                >
                  Sign Out
                </button>
              </>
            ) : (
              <>
                <Link to="/login" className="px-3 sm:px-4 py-2 whitespace-nowrap text-fg-2 hover:text-fg transition-colors">
                  Log In
                </Link>
                <Link
                  to="/signup"
                  className="px-3 sm:px-4 py-2 whitespace-nowrap bg-accent hover:bg-accent-hover rounded-lg font-medium transition-colors"
                >
                  Sign Up
                </Link>
              </>
            )}
          </div>
        </nav>
      </header>

      <main className="flex-1">
        <Outlet />
      </main>

      <footer className="border-t border-line py-6">
        <div className="max-w-6xl mx-auto px-4 text-center text-fg-3 text-sm">
          Load Theory - Log workouts, track progress, get AI insights
        </div>
      </footer>
    </div>
  )
}
