import { useStartDemo } from '../hooks'

/**
 * "Try the live demo" entry: signs in as an anonymous guest and opens the
 * dashboard. Shared by the login and signup screens so the demo is one
 * click away wherever a visitor arrives.
 */
export function TryDemo() {
  const { startDemo, loading, error } = useStartDemo()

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
        onClick={startDemo}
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
