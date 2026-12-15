import { X } from 'lucide-react'
import { useAuth } from '../hooks'

/**
 * Shows why a Google sign-in (or save-progress link) that came back from Google
 * failed. Mounted once at app level: the redirect can land on the dashboard (a guest
 * linking Google) or bounce to /login (a signed-out visitor), so no single screen
 * owns it.
 */
export function RedirectErrorNotice() {
  const { redirectError, clearRedirectError } = useAuth()
  if (!redirectError) return null

  return (
    <div className="fixed inset-x-4 top-4 z-50 mx-auto flex max-w-md items-start gap-3 rounded-lg border border-negative/50 bg-surface py-2 pl-4 pr-2 text-sm shadow-overlay">
      <p role="alert" className="flex-1 py-1 text-negative">
        {redirectError}
      </p>
      <button
        type="button"
        onClick={clearRedirectError}
        aria-label="Dismiss"
        className="rounded-md p-1.5 text-fg-3 transition-colors hover:bg-raised hover:text-fg"
      >
        <X className="h-4 w-4" />
      </button>
    </div>
  )
}
