import type { Location } from 'react-router-dom'

/** Where to send someone after signing in: the page a guard bounced them from. */
export function getRedirectFrom(location: Location): string | undefined {
  return (location.state as { from?: { pathname: string } } | null)?.from?.pathname
}
